"""Run the 25 unique historical Qwen prompts without any media on mlspace."""
import os
import csv
import hashlib
import json
from pathlib import Path

HERE = Path('private/wp2/questions')
PROJECT = Path('runs/WP2')
REV = '0c351dd01ed87e9c1b53cbc748cba10e6187ff3b'
MODEL = Path(os.environ.get('QWEN_MODEL','models/Qwen3-VL-8B-Instruct'))
SYSTEM = ('Observe the supplied mathematics video. A question about a specific part of the '
          'observed video will follow. Answer using the supplied video. Keep the answer brief.')


def main():
    import torch
    from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

    questions = json.loads((HERE / 'questions_only.json').read_text())
    processor = AutoProcessor.from_pretrained(MODEL, local_files_only=True)
    model = Qwen3VLForConditionalGeneration.from_pretrained(
        MODEL, local_files_only=True, dtype=torch.bfloat16,
        device_map='cuda:0', attn_implementation='sdpa',
    ).eval()
    output_dir = PROJECT / 'questions'
    output_dir.mkdir(parents=True,exist_ok=True)
    answers = {}
    for key, question in questions.items():
        assert hashlib.sha256(question.encode()).hexdigest()[:16] == key
        dest = output_dir / (key + '.json')
        if dest.exists():
            saved = json.loads(dest.read_text())
            if saved['revision'] != REV or saved['question'] != question or saved['system'] != SYSTEM:
                raise ValueError(f'Incompatible saved response: {dest}')
            answers[key] = saved['answer']
            continue
        messages = [
            {'role': role, 'content': [{'type': 'text', 'text': value}]}
            for role, value in [('system', SYSTEM), ('user', question)]
        ]
        prompt = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = processor(text=prompt, return_tensors='pt', padding=True).to(model.device)
        torch.manual_seed(17)
        with torch.inference_mode():
            tokens = model.generate(**inputs, max_new_tokens=128, do_sample=False,
                                    temperature=None, top_p=None, top_k=None)
        new_tokens = tokens[:, inputs.input_ids.shape[1]:]
        answer = processor.batch_decode(new_tokens, skip_special_tokens=True,
                                        clean_up_tokenization_spaces=False)[0].strip()
        record = dict(revision=REV, system=SYSTEM, question=question, answer=answer)
        pending = dest.with_suffix('.tmp')
        pending.write_text(json.dumps(record, ensure_ascii=False))
        pending.replace(dest)
        answers[key] = answer
        print(f'{len(answers)}/{len(questions)}', flush=True)
    with (HERE / 'pairs32.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    # Keep manual review in a separate copy of the output. Reruns rebuild this join.
    with (output_dir / 'answers_by_pair.csv').open('w', encoding='utf-8-sig', newline='') as f:
        columns = ['prompt_id', 'event_key', 'mode', 'delay_seconds', 'wording',
                   'clean_expected', 'edited_expected', 'question_only_answer']
        writer = csv.DictWriter(f, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({**{k: row[k] for k in columns[:-1]},
                             'question_only_answer': answers[row['prompt_id']]})


if __name__ == '__main__':
    main()
