"""WP3 temporal pilot for ML Space. Usage: python wp3_temporal.zip [--check]."""
import argparse, csv, fcntl, hashlib, io, itertools, json, os, random, re, shutil
import subprocess, sys, zipfile
from pathlib import Path
import numpy as np
from PIL import Image

BASE = Path.cwd()
ROOT = BASE/'media'
MODEL = Path(os.environ.get('QWEN_MODEL','models/Qwen3-VL-8B-Instruct'))
PACK=Path(sys.argv[0]).resolve()
W,H=512,288
N=8
SEED=17
LABELS='ABCD'
MODES=('rank','alone','first')
ASK={'rank':'Put the four candidates in chronological order, earliest to latest, after the context. Return only the four letters in order, without explanation.',
     'alone':'Put the four candidates in chronological order, earliest to latest. Return only the four letters in order, without explanation.',
     'first':'Which candidate occurs earliest after the context? Return only one letter, without explanation.'}

def js(x):
    return json.dumps(x,ensure_ascii=False,sort_keys=True,allow_nan=False)
def sha(x):
    return hashlib.sha256(x).hexdigest()
def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(2**20),b''):
            h.update(chunk)
    return h.hexdigest()
def write(path,b):
    temp=path.with_suffix(path.suffix+'.tmp')
    temp.write_bytes(b)
    temp.replace(path)
def dump(path,x):
    write(path,(js(x)+'\n').encode())
def csvout(path,rows):
    s=io.StringIO()
    w=csv.DictWriter(s,fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
    write(path,s.getvalue().encode('utf-8-sig'))
def read_index():
    with zipfile.ZipFile(PACK) as z:
        return list(csv.DictReader(io.StringIO(z.read('videos.csv').decode('utf-8-sig'))))

def decode(ff,path,start):
    # All times in seconds relative to the selected stream. Do not retain metadata.
    cmd=[ff,'-v','error','-nostdin','-threads','2','-ss',str(start),'-i',str(path),
         '-map','0:v:0','-an','-sn','-dn','-vf',
         f'fps=2,scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2',
         '-frames:v','20','-threads','1','-pix_fmt','rgb24','-f','rawvideo','-']
    b=subprocess.run(cmd,capture_output=True,timeout=90,check=True)
    return np.frombuffer(b.stdout,np.uint8).reshape((-1,H,W,3))

def thumb(a):
    return a.astype(np.float32).reshape(len(a),36,8,64,8,3).mean((2,4))
def mae(x,y):
    return float(np.mean(np.abs(x-y)))
def perms(vid):
    # Two independently relabelled balanced blocks. Each rank occupies each slot twice.
    rng=random.Random(f'{SEED}-{vid}-perms')
    seq=[]
    for _ in range(2):
        a=list(LABELS)
        rng.shuffle(a)
        b=list(range(4))
        rng.shuffle(b)
        seq.extend(''.join(a[(i+j)%4] for i in b) for j in range(4))
    rng.shuffle(seq)
    return seq
def visual(a):
    x=thumb(a)
    D={(i,j):mae(x[i],x[j]) for i in range(2,7) for j in range(i+1,7)}
    def distance(i,j):
        return D[tuple(sorted((i,j)))]
    def cost(p):
        return sum(distance(i,j) for i,j in zip((2,)+p,p))
    best=min(itertools.permutations(range(3,7)),key=cost)
    return ''.join(LABELS[i-3] for i in best),LABELS[min(range(3,7),key=lambda j:distance(2,j))-3]

def extract(ff,path,row,out):
    vid=row['youtube_id']
    cache=out/'frames'/vid
    cache.mkdir(exist_ok=True,parents=True)
    log=cache/'index.json'
    if log.exists():
        data=json.loads(log.read_text())
        if all((cache/q['file']).exists() for q in data['accepted']):
            return data
    duration=float(row['local_duration_s'])
    width=duration*.90/N
    accepted=[]; rejected=[]
    for k,gold in enumerate(perms(vid)):
        rng=random.Random(f'{SEED}-{vid}-{k}')
        for attempt in range(10):
            start=round(.05*duration+k*width+rng.uniform(0,width-10),3)
            # 3 context frames followed by 4 candidates with jittered spacing.
            idx=[0,1,2]
            for _ in range(4):
                idx.append(idx[-1]+rng.randint(2,4))
            f=decode(ff,path,start)
            detail=dict(bin=k,attempt=attempt,start=start,indices=idx)
            if len(f)<=idx[-1]:
                rejected.append(dict(**detail,reason='short'))
                continue
            frames=f[idx]
            t=thumb(frames)
            delta=min(mae(t[i],t[j]) for i,j in itertools.combinations(range(2,7),2))
            if delta<0.7 or any(np.std(im)<3 for im in t):
                rejected.append(dict(**detail,reason='static_or_blank',min_mae=delta))
                continue
            shown=frames[[0,1,2]+[3+gold.index(letter) for letter in LABELS]]
            pixel,nearest=visual(shown)
            file=f'{k}.npz'
            temp=io.BytesIO()
            np.savez_compressed(temp,frames=shown)
            write(cache/file,temp.getvalue())
            accepted.append(dict(**detail,video=vid,key=f'{vid}_{k}',file=file,
              rgb_sha256=sha(shown.tobytes()),gold=gold,pixel=pixel,nearest=nearest,
              min_mae=delta,times=[round(start+i/2,3) for i in idx]))
            break
    data=dict(accepted=accepted,rejected=rejected)
    dump(log,data)
    return data

def parse(raw,mode):
    s=re.sub(r'^\s*(?:###\s*)?ANSWER\s*[:=]\s*','',raw.upper()).strip()
    s=re.sub(r"""[\s\[\](){},.:"'\x60*>→\-]""",'',s)
    if mode=='first':
        return s if len(s)==1 and s in LABELS else ''
    return s if sorted(s)==list(LABELS) else ''
def pair(pred,gold):
    return sum(pred.index(i)<pred.index(j) for i,j in itertools.combinations(gold,2))/6 if pred else 0.
def score(q,pred):
    gold=q['gold']
    a,b,c=(pred[m] for m in MODES)
    r=pair(a,gold);base=pair(b,gold)
    return dict(rank=r,alone=base,delta=r-base,pixel=pair(q['pixel'],gold),
        exact=int(a==gold),first=int(c==gold[0]),nearest=int(q['nearest']==gold[0]),
        first_weighted=[1,.5,.25,0][gold.index(c)] if c else 0.,
        valid_rank=int(bool(a)),valid_alone=int(bool(b)),valid_first=int(bool(c)),
        gain_over_pixel=r-pair(q['pixel'],gold))

def encode(proc,a,mode):
    content=[]; ims=[]
    def text(t):
        content.append(dict(type='text',text=t))
    def frame(im):
        content.append(dict(type='image'))
        ims.append(Image.fromarray(im))
    if mode!='alone':
        text('Context frames in chronological order.\n')
        for im in a[:3]:
            frame(im)
    text('\nFour shuffled candidate frames.\n')
    for ch,im in zip(LABELS,a[3:]):
        text('\nCandidate '+ch+'\n')
        frame(im)
    text('\n'+ASK[mode])
    prompt=proc.apply_chat_template([dict(role='user',content=content)],tokenize=False,add_generation_prompt=True)
    x=proc(text=[prompt],images=ims,return_tensors='pt')
    if len(x['image_grid_thw'])!=len(ims):
        raise RuntimeError('Image count mismatch')
    return x,sha(prompt.encode())

def infer(torch,model,proc,a,mode):
    x,h=encode(proc,a,mode)
    x=x.to('cuda:0')
    n=x['input_ids'].shape[1]
    with torch.inference_mode():
        ids=model.generate(**x,do_sample=False,num_beams=1,max_new_tokens=24,use_cache=True)
    gen=ids[0,n:].tolist()
    raw=proc.tokenizer.decode(gen,skip_special_tokens=True)
    return dict(raw=raw,answer=parse(raw,mode),prompt_hash=h,input_tokens=n,output_tokens=len(gen),ids=gen)

def mean(values):
    return float(np.mean(values))
def report(out,rows,qs,results,extraction):
    by={}; trials=[]; videos=[]
    for q in qs:
        pred={m:results[q['key'],m]['answer'] for m in MODES}
        s=score(q,pred)
        by.setdefault(q['video'],[]).append(s)
        trials.append(dict(key=q['key'],video=q['video'],gold=q['gold'],
          rank_answer=pred['rank'],alone_answer=pred['alone'],first_answer=pred['first'],
          pixel_answer=q['pixel'],nearest_answer=q['nearest'],**s))
    for row in rows:
        scores=by.get(row['youtube_id'],[])
        videos.append({**row,'n':len(scores),'rejected_draws':len(extraction[row['youtube_id']]['rejected']),
          **{k:mean([u[k] for u in scores]) if scores else None for k in s}})
    csvout(out/'trials.csv',trials)
    csvout(out/'per_video.csv',videos)
    metrics=list(s)
    summary={}
    for name in ['benchmark','all','complete_benchmark']:
        group=[v for v in videos if v['n'] and (name=='all' or v['scope']=='benchmark')
               and (name!='complete_benchmark' or v['n']==N)]
        def summarize(vs):
            if not vs:
                return {'videos':0}
            return dict(videos=len(vs),windows=sum(x['n'] for x in vs),
                        **{k:mean([x[k] for x in vs]) for k in metrics})
        summary[name]={'total':summarize(group)}
        if len(group)>=2:
            vv=np.array([v['delta'] for v in group])
            boot_delta=np.random.default_rng(SEED).choice(vv,(10000,len(vv))).mean(axis=1)
            summary[name]['delta_ci95']=np.percentile(boot_delta,[2.5,97.5]).tolist()
        for g in ('earlier','later','boundary'):
            summary[name][g]=summarize([v for v in group if v['group']==g])
        left=[v for v in group if v['group']=='earlier']
        right=[v for v in group if v['group']=='later']
        if min(len(left),len(right))>=2:
            rng=np.random.default_rng(SEED)
            def boot(vs):
                a=np.array([[v[k] for k in metrics] for v in vs])
                return a[rng.integers(len(vs),size=(10000,len(vs)))].mean(axis=1)
            lo,hi=np.percentile(boot(left)-boot(right),[2.5,97.5],axis=0)
            summary[name]['earlier_minus_later']={k:dict(diff=summary[name]['earlier'][k]-summary[name]['later'][k],
                exploratory_ci95=[float(lo[i]),float(hi[i])]) for i,k in enumerate(metrics)}
    dump(out/'metrics.json',summary)
    invalid=sum(not r['answer'] for r in results.values())
    pct=lambda x:f'{100*x:.1f}%'
    lines=['# WP3. Восстановление порядка кадров','',
      f'Обработано {len(by)} из {len(rows)} видео, {len(qs)} из {len(rows)*N} окон. Ответов вне формата {invalid} из {len(results)}. В основном подсчёте они получают 0.',
      '', 'Главная метрика — изменение доли правильно упорядоченных пар при добавлении трёх кадров контекста. Каждое видео имеет одинаковый вес.','',
      '| Выборка | Видео | Окна | С контекстом | Без контекста | Прирост, п. п. | По пикселям | Первый кадр |',
      '|---|---:|---:|---:|---:|---:|---:|---:|']
    for name,title in [('benchmark','С заданиями'),('all','Все'),('complete_benchmark','С заданиями, 8 окон')]:
        for g,lab in [('total','вместе'),('earlier','ранние'),('later','поздние'),('boundary','пограничные')]:
            v=summary[name][g]
            if v['videos']:
                lines.append(f"| {title}, {lab} | {v['videos']} | {v['windows']} | {pct(v['rank'])} | {pct(v['alone'])} | {100*v['delta']:+.1f} | {pct(v['pixel'])} | {pct(v['first'])} |")
    lines+=['','Случайная перестановка в среднем даёт 50% верных пар. Случайный выбор первого кадра даёт 25%.']
    main=summary['benchmark']
    if 'delta_ci95' in main:
        low,high=main['delta_ci95']
        eff=main['total']['delta']
        lines+=['',f"На видео с заданиями среднее изменение при добавлении контекста составило {100*eff:+.1f} п. п. 95% бутстреп-интервал по видео [{100*low:+.1f}, {100*high:+.1f}] п. п."]
        if invalid==0 and main['total']['videos']==sum(r['scope']=='benchmark' for r in rows):
            lines+=['Контекст повысил точность восстановления порядка на этой выборке.' if low>0 else
                    'С контекстом точность на этой выборке снизилась.' if high<0 else
                    'Интервал включает ноль. Устойчивого изменения точности при добавлении контекста не выявлено.']
    if 'earlier_minus_later' in main:
        d=main['earlier_minus_later']['delta']
        l,h=d['exploratory_ci95']
        lines+=['',f"Разность приростов контекста между ранними и поздними видео с заданиями составляет {100*d['diff']:+.1f} п. п. Описательный 95% бутстреп-интервал по видео [{100*l:+.1f}, {100*h:+.1f}] п. п.",
          f"В поздней группе всего {main['later']['videos']} видео. Оценка интервала при таком размере группы нестабильна."]
    if invalid or len(qs)!=N*len(rows):
        lines+=['','Перед интерпретацией проверьте пропуски в selection.json и ответы вне формата в generations.jsonl.']
    lines+=['','Дата загрузки задаёт группы сравнения. Различия могут объясняться стилем, темой, повторным использованием сцен и скоростью анимации. Этот опыт измеряет использование контекста. Он не устанавливает участие конкретного видео в обучении, формат QA или Captioning и не исключает утечку.']
    write(out/'report.md',('\n'.join(lines)+'\n').encode())
    path=out/'wp3_results.zip'
    with zipfile.ZipFile(out/'results.tmp','w',zipfile.ZIP_DEFLATED) as z:
        for f in ('report.md','metrics.json','per_video.csv','trials.csv','generations.jsonl','selection.json','run.json'):
            if f == 'generations.jsonl':
                z.writestr(f, ''.join(js(item)+'\n' for item in results.values()).encode())
            else:
                z.write(out/f,f)
        with zipfile.ZipFile(PACK) as pack:
            for name in ('__main__.py','videos.csv','README.md'):
                z.writestr('protocol/'+name,pack.read(name))
    (out/'results.tmp').replace(path)
    print('\n'.join(lines[:13]),'\n',path.resolve())

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--model',type=Path,default=MODEL)
    parser.add_argument('--out',type=Path,default=Path('wp3_temporal_results'))
    opts=parser.add_mutually_exclusive_group()
    opts.add_argument('--check',action='store_true',help='check CUDA, files, processor and one decoded frame sequence')
    opts.add_argument('--prepare',action='store_true',help='extract frame trials, no GPU required')
    opts.add_argument('--report',action='store_true',help='regenerate metrics for completed run')
    args=parser.parse_args()
    rows=read_index()
    out=args.out
    out.mkdir(exist_ok=True,parents=True)
    lock=(out/'.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    pack_hash=digest(PACK)
    if args.report:
        if json.loads((out/'run.json').read_text())['package_sha256']!=pack_hash:
            raise RuntimeError('Use the original executable zip.')
        selection=json.loads((out/'selection.json').read_text())
    else:
        ff=shutil.which('ffmpeg')
        if not ff:
            import imageio_ffmpeg
            ff=imageio_ffmpeg.get_ffmpeg_exe()
        ffversion=subprocess.check_output([ff,'-version'],text=True).splitlines()[0]
        bad=[]
        for r in rows:
            path=args.root/r['relative_path']
            if not path.is_file() or path.stat().st_size!=int(r['bytes']):
                bad.append(str(path))
        if bad:
            raise RuntimeError('Files missing or size changed since audit. Check --root and input version.\n'+'\n'.join(bad))
        print(len(rows),'video paths and sizes OK.',ffversion,flush=True)
        if not args.prepare:
            os.environ['HF_HUB_OFFLINE']='1'
            import torch, transformers
            from transformers import AutoProcessor,Qwen3VLForConditionalGeneration
            if not torch.cuda.is_available() or not torch.cuda.is_bf16_supported():
                raise RuntimeError('Use an ML Space GPU session with BF16 support.')
            if not (args.model/'config.json').is_file():
                raise FileNotFoundError(f'Check --model {args.model}')
            index=args.model/'model.safetensors.index.json'
            weights=set(json.loads(index.read_text())['weight_map'].values()) if index.exists() else {'model.safetensors'}
            if not all((args.model/w).is_file() for w in weights):
                raise FileNotFoundError('Incomplete model shards in '+str(args.model))
            torch.manual_seed(SEED)
            proc=AutoProcessor.from_pretrained(str(args.model),local_files_only=True)
            test=decode(ff,args.root/rows[0]['relative_path'],30)[:7]
            if len(test)!=7:
                raise RuntimeError('FFmpeg decode error')
            print('Processor check:',[int(encode(proc,test,m)[0]['input_ids'].shape[1]) for m in MODES],
                  'tokens.',torch.cuda.get_device_name(0),transformers.__version__,flush=True)
            if args.check:
                print('CHECK OK. Model weights have not been loaded.')
                return
        meta=dict(package_sha256=pack_hash,ffmpeg=ffversion,numpy=np.__version__,video_hashes={r['youtube_id']:digest(args.root/r['relative_path']) for r in rows})
        def guard(file,info):
            if file.exists() and json.loads(file.read_text())!=info:
                raise RuntimeError('Incompatible resume. Set --out to a fresh directory. See '+str(file))
            dump(file,info)
        guard(out/'inputs.json',meta)
        selection={}
        for i,row in enumerate(rows):
            vid=row['youtube_id']
            selection[vid]=extract(ff,args.root/row['relative_path'],row,out)
            print(f"Frames {i+1}/{len(rows)} {vid}: {len(selection[vid]['accepted'])}/{N}",flush=True)
        dump(out/'selection.json',selection)
        if args.prepare:
            return
        meta.update(model=str(args.model.resolve()),config_sha256=digest(args.model/'config.json'),
          shards={w:(args.model/w).stat().st_size for w in weights},torch=str(torch.__version__),
          transformers=transformers.__version__,seed=SEED)
        guard(out/'run.json',meta)
    qs=[q for row in rows for q in selection[row['youtube_id']]['accepted']]
    if not qs:
        raise RuntimeError('No valid windows')
    results={}
    log=out/'generations.jsonl'
    if log.exists():
        blob=log.read_bytes()
        if blob and not blob.endswith(b'\n'):
            write(out/'interrupted_line.bin',blob.split(b'\n')[-1])
            write(log,blob[:blob.rfind(b'\n')+1])
        for line in log.read_text().splitlines():
            item=json.loads(line)
            key=(item['key'],item['mode'])
            if key in results:
                if results[key] == item:
                    continue
                raise RuntimeError(f'Conflicting cached answers for {key}. Use a fresh output directory.')
            results[key]=item
    expected={(q['key'],m):q['rgb_sha256'] for q in qs for m in MODES}
    if any(expected.get(k)!=v['rgb_sha256'] or parse(v['raw'],k[1])!=v['answer'] for k,v in results.items()):
        raise RuntimeError('Invalid cache. Check experiment directory.')
    print('Cached',len(results),'of',len(expected),flush=True)
    if len(results)<len(expected):
        if args.report:
            raise RuntimeError('Incomplete. Resume with the default command.')
        model=Qwen3VLForConditionalGeneration.from_pretrained(str(args.model),local_files_only=True,
            dtype=torch.bfloat16,device_map='cuda:0',attn_implementation='sdpa').eval()
        with log.open('a',encoding='utf-8') as stream:
            for q in qs:
                missing=[m for m in MODES if (q['key'],m) not in results]
                if not missing:
                    continue
                with np.load(out/'frames'/q['video']/q['file'],allow_pickle=False) as data:
                    a=data['frames']
                if sha(a.tobytes())!=q['rgb_sha256']:
                    raise ValueError('Frame checksum mismatch')
                for m in missing:
                    item=dict(key=q['key'],mode=m,gpu=torch.cuda.get_device_name(0),rgb_sha256=q['rgb_sha256'],**infer(torch,model,proc,a,m))
                    results[q['key'],m]=item
                    stream.write(js(item)+'\n')
                    stream.flush()
                    if len(results)<=3 or len(results)%24==0 or len(results)==len(expected):
                        print(f"{len(results)}/{len(expected)} {m} {item['raw']!r}",flush=True)
                if len(results)==12 and sum(not v['answer'] for v in results.values())>=6:
                    raise RuntimeError('At least half of first 12 responses invalid. Inspect generations.jsonl before continuing.')
    report(out,rows,qs,results,selection)

if __name__=='__main__':
    main()
