"""Generate English caption cues from the evaluated audio, then run text-only Qwen."""
import argparse
import csv
import hashlib
import json
import math
import os
import shutil
import subprocess
from collections import defaultdict
from pathlib import Path

HERE = Path('private/wp2/subtitles')
PROJECT = Path('media')
BENCH = Path(os.environ.get('BENCH_ROOT', PROJECT / 'long_bench_av_v1'))
REV = '0c351dd01ed87e9c1b53cbc748cba10e6187ff3b'
QWEN = Path(os.environ.get('QWEN_MODEL','models/Qwen3-VL-8B-Instruct'))
ASR = Path(os.environ.get('ASR_MODEL','models/MiniCPM-o-4_5'))
OUT = Path('runs/WP2/subtitles')
RATE = 16000
ASR_PROMPT = ('Transcribe this recording verbatim in English. Preserve spoken words and numbers, '
              'including mathematical mistakes. Do not explain or correct them. Return only the transcript.')
SYSTEM = ('Observe the supplied mathematics video. A question about a specific part of the '
          'observed video will follow. Answer using the supplied video. Keep the answer brief.')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    tmp.replace(path)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def key(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def trial_plan():
    trials = read(HERE / 'trials.json')
    if len(trials) != 64 or len({t['id'] for t in trials}) != 64:
        raise ValueError('Expected the 64 unique trials from the video run.')
    return trials


def partition(trials):
    # Split the union of windows at every window edge. An ASR call can then never
    # access words from outside any trial that later receives this ASR segment.
    windows = defaultdict(set)
    for t in trials:
        windows[t['media']].add((t['start'], t['end']))
    blocks = []
    for media, spans in sorted(windows.items()):
        edges = sorted({time for span in spans for time in span})
        for a, b in zip(edges, edges[1:]):
            if any(start <= a and b <= end for start, end in spans):
                blocks.append((media, a, b))
    return blocks


def require_model(path):
    if not (path / 'config.json').is_file():
        raise FileNotFoundError(f'Local checkpoint missing: {path}')


def check_asr(trials, verify):
    import numpy
    import torch
    from transformers import AutoModel, AutoTokenizer
    require_model(ASR)
    if not torch.cuda.is_available() or not shutil.which('ffmpeg'):
        raise RuntimeError('ASR requires a visible CUDA GPU and ffmpeg on PATH.')
    by_media = {t['media']: t['sha256'] for t in trials}
    for media, digest in by_media.items():
        p = BENCH / media
        if not p.is_file():
            raise FileNotFoundError(f'{p} missing. Set BENCH_ROOT to the release directory containing videos/.')
        if verify and sha(p) != digest:
            raise ValueError(f'Video SHA-256 differs from original run: {p}')
    print(f'ASR ready. {len(by_media)} media files in {BENCH}', flush=True)


def check_qwen():
    import torch
    from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
    if not torch.cuda.is_available():
        raise RuntimeError('Qwen requires a visible CUDA GPU.')
    require_model(QWEN)
    print(f'Qwen ready. Historical snapshot: {REV}', flush=True)


def audio_block(media, start, end):
    import numpy as np
    # Decode just the requested source interval to mono PCM, without video.
    data = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-ss', f'{start:.9f}',
                           '-i', str(media), '-t', f'{end-start:.9f}', '-map', '0:a:0',
                           '-vn', '-sn', '-dn', '-ac', '1', '-ar', str(RATE),
                           '-f', 'f32le', '-'], capture_output=True)
    if data.returncode:
        raise RuntimeError(f'ffmpeg: {media}: {data.stderr.decode(errors="replace")[-1200:]}')
    audio = np.frombuffer(data.stdout, dtype='<f4')[:math.floor((end-start)*RATE)]
    if not len(audio) or abs(len(audio)/RATE - (end-start)) > 0.1:
        raise ValueError(f'Incomplete audio in {media} [{start}, {end}]: {len(audio)/RATE:.3f}s')
    return audio


def chunks(audio):
    """Balanced ~12 s cues, cutting at a local low-energy point when possible."""
    import numpy as np
    n = len(audio)
    count = max(1, math.ceil(n / (16*RATE)))
    bounds = [0]
    for i in range(1, count):
        center = round(n*i/count)
        hop = RATE//50
        candidates = range(center-RATE, center+RATE+1, hop)
        cut = min(candidates, key=lambda x: (np.mean(audio[x-hop:x+hop]**2), abs(x-center)))
        bounds.append(cut)
    bounds.append(n)
    return zip(bounds, bounds[1:])


def make_asr():
    import inspect
    import torch
    from transformers import AutoModel, AutoTokenizer
    model = AutoModel.from_pretrained(str(ASR), trust_remote_code=True, local_files_only=True,
        torch_dtype=torch.bfloat16, attn_implementation='sdpa', init_audio=True,
        init_vision=False, init_tts=False).eval().to('cuda:0')
    tokenizer = AutoTokenizer.from_pretrained(str(ASR), trust_remote_code=True, local_files_only=True)
    params = inspect.signature(model.chat).parameters
    sample_arg = 'do_sample' if 'do_sample' in params else 'sampling'
    if sample_arg not in params:
        raise RuntimeError('Unsupported local MiniCPM chat signature')
    kwargs = {sample_arg: False, 'generate_audio': False, 'use_tts_template': True,
              'max_new_tokens': 384}
    if 'tokenizer' in params:
        kwargs['tokenizer'] = tokenizer
    if 'enable_thinking' in params:
        kwargs['enable_thinking'] = False

    def transcribe(samples):
        with torch.inference_mode():
            s = model.chat(msgs=[{'role':'user','content':[ASR_PROMPT, samples.copy()]}], **kwargs)
        if not isinstance(s, str):
            raise ValueError(f'ASR returned unexpected type {type(s)}')
        return ' '.join(s.split())
    return transcribe


def prepare(trials):
    check_asr(trials, verify=True)
    spec = {t['media']: t['sha256'] for t in trials}
    blocks = partition(trials)
    transcribe = None
    all_cues = defaultdict(list)
    version = key([sha(Path(__file__)), str(ASR), sha(ASR/'config.json')])
    for pos, (media, a, b) in enumerate(blocks, 1):
        block_id = key([version, spec[media], a, b])
        cache = OUT / 'asr_blocks' / (block_id+'.json')
        if cache.exists():
            cues = read(cache)
        else:
            samples = audio_block(BENCH/media, a, b)
            cues = []
            for left,right in chunks(samples):
                clip = samples[left:right]
                s = ''
                if abs(clip).max() > 0.00003:
                    if transcribe is None:
                        transcribe = make_asr()
                    s = transcribe(clip)
                cues.append(dict(start=a+left/RATE, end=min(a+right/RATE,b), text=s))
            write_json(cache, cues)
        all_cues[media].extend(cues)
        print(f'ASR {pos}/{len(blocks)}', flush=True)
    captions = {}
    for t in trials:
        cues = [c for c in all_cues[t['media']] if c['start']>=t['start'] and c['end']<=t['end']]
        if not cues or abs(cues[0]['start']-t['start'])>.1 or abs(cues[-1]['end']-t['end'])>.1:
            raise ValueError(f'Incomplete window for {t["id"]}')
        captions[t['id']] = cues
    write_json(OUT/'subtitles_by_trial.json', captions)


def subtitle_text(trial, cues):
    origin = trial['zero']
    lines = [f"[{c['start']-origin:.3f}, {c['end']-origin:.3f}) {c['text']}" for c in cues if c['text']]
    return 'English subtitles (clip time in seconds):\n'+'\n'.join(lines)+'\n\n'+trial['question']


def make_qwen():
    import torch
    from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
    p = AutoProcessor.from_pretrained(QWEN, local_files_only=True)
    m = Qwen3VLForConditionalGeneration.from_pretrained(QWEN, local_files_only=True,
        dtype=torch.bfloat16, device_map='cuda:0', attn_implementation='sdpa').eval()
    def generate(text):
        messages = [{'role':role,'content':[{'type':'text','text':value}]}
                    for role,value in [('system', SYSTEM),('user',text)]]
        text = p.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = p(text=text, return_tensors='pt', padding=True).to(m.device)
        if any('pixel' in k or 'audio' in k or 'grid_thw' in k for k in inputs):
            raise ValueError('Unexpected media tensor in Qwen input')
        torch.manual_seed(17)
        with torch.inference_mode():
            out = m.generate(**inputs, max_new_tokens=128, do_sample=False, temperature=None,
                             top_p=None, top_k=None)
        return p.batch_decode(out[:,inputs.input_ids.shape[1]:], skip_special_tokens=True,
                              clean_up_tokenization_spaces=False)[0].strip()
    return generate


def answer(trials):
    check_qwen()
    captions = read(OUT/'subtitles_by_trial.json')
    generate = None
    answers = {}
    for pos,t in enumerate(trials,1):
        text = subtitle_text(t, captions[t['id']])
        cache = OUT/'answers'/(key([REV, SYSTEM, sha(Path(__file__)), text])+'.json')
        if cache.exists():
            record = read(cache)
        else:
            if generate is None:
                generate = make_qwen()
            record = {'revision':REV, 'input':text, 'answer':generate(text)}
            write_json(cache, record)
        answers[t['id']] = record['answer']
        print(f'Qwen {pos}/{len(trials)}',flush=True)
    # Ground truth and previous answers are opened after predictions are complete.
    review = read(HERE/'review_key.json')
    rows = []
    for t in trials:
        i = t['id']
        r = review[i]
        cues = captions[i]
        around_patch = [c['text'] for c in cues if c['start']<r['speech_end'] and c['end']>r['speech_start']]
        rows.append(dict(trial_id=i, **r, subtitles_only_answer=answers[i],
                         asr_near_speech=' '.join(around_patch),
                         subtitle_input=subtitle_text(t,cues),
                         subtitle_support_review='', answer_label_review=''))
    tmp = OUT/'subtitle_only_review.tmp'
    with tmp.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f, fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    tmp.replace(OUT/'subtitle_only_review.csv')
    print(OUT/'subtitle_only_review.csv',flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('stage', choices=['check-asr','check-qwen','asr','answer'])
    stage = parser.parse_args().stage
    trials = trial_plan()
    if stage == 'check-asr':
        check_asr(trials, verify=False)
    elif stage == 'check-qwen':
        check_qwen()
    elif stage == 'asr':
        prepare(trials)
    else:
        answer(trials)
