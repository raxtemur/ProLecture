"""ProLecture WP2–WP5 for Qwen3.5-9B. Run from the repository root.
Usage: python qwen35_probe.py audit
       python qwen35_probe.py smoke --download
       python qwen35_probe.py video [--post-only]
       python qwen35_probe.py text
       python qwen35_probe.py wp5
The old code, media, grades and outputs are read only. New data stay in runs/qwen35/.
"""
import argparse, csv, datetime as dt, fcntl, hashlib, importlib.util, io, json, os
from collections import Counter
from pathlib import Path
from statistics import mean
import sys, zipfile

MODEL = 'Qwen/Qwen3.5-9B'
REV = 'c202236235762e1c871ad0ccb60c8ee5ba337b9a'
WEIGHTS = ['db6f444b43d318c92f360a13a25561a6a65b10c0631b8ed305a426dbaa6c380e',
           '31c7d7e2dd5d207840b31cc59083c8f4c4718959149e0358c0364052bb9a0330',
           '7ec36ba3a4176a44c3c0876ad80c56a2f70c84bf008d82e9501df642f17dadec',
           'b62b0c4cd7e44edee103ee8f4fe225f246d5e768e07bfd5f25b63a8aa1fdd0c6']
RELEASE = dt.date(2026,3,2)
UPLOAD = dt.date(2026,2,27)
LABELS = 'ABCD'


def require(value, message):
    if not value:
        raise SystemExit(message)


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def table(b):
    return list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))


def save(file, value):
    file.parent.mkdir(parents=True,exist_ok=True)
    tmp=file.with_suffix('.tmp')
    with tmp.open('w',encoding='utf-8',newline='') as stream:
        if file.suffix=='.csv':
            writer=csv.DictWriter(stream,fieldnames=list(value[0]))
            writer.writeheader()
            writer.writerows(value)
        else:
            json.dump(value,stream,ensure_ascii=False,indent=2,allow_nan=False)
    tmp.replace(file)


def group(day):
    delta=(day-RELEASE).days
    return 'boundary' if abs(delta)<=7 else ('later' if delta>0 else 'earlier')


def inventory(root):
    private=root/'private/results'
    with zipfile.ZipFile(private/'wp36_results.zip') as archive:
        with zipfile.ZipFile(io.BytesIO(archive.read('wp3_results.zip'))) as z:
            roster=table(z.read('protocol/videos.csv'))
            selection=json.loads(z.read('selection.json'))
            hashes=json.loads(z.read('run.json'))['video_hashes']
            old={x['key']:x for x in table(z.read('trials.csv'))}
        conf={x['key']:x for x in table(archive.read('wp4_windows.csv'))}
    require(len(roster)==len(hashes)==38,'Expected 38 study videos')
    with zipfile.ZipFile(private/'wp2_prolecture_results.zip') as z:
        reviews=table(z.read('review.csv'))
    data={}
    for v in roster:
        vid=v['youtube_id']
        d=dt.date.fromisoformat(v['publication_date'])
        tasks=[x for x in reviews if x['youtube_id']==vid and x['subset']=='primary']
        windows=selection[vid]['accepted']
        data[vid]=dict(video=vid,publication=d.isoformat(),group=group(d),scope=v['scope'],
                       after_weight_upload=int(d>UPLOAD),after_public_release=int(d>RELEASE),
                       primary=len({x['task_id'] for x in tasks}),response_windows=len(tasks),
                       temporal_windows=len(windows),title=v['title'],sha256=hashes[vid])
        for q in windows:
            k=q['key']
            require(q['video']==vid and q['gold']==old[k]['gold'] and q['rgb_sha256']==conf[k]['sha'],k)
    windows=[q for batch in selection.values() for q in batch['accepted']]
    require(len(windows)==len(old)==len(conf)==237 and sum(x['primary'] for x in data.values())==243,
            'Incomplete or different benchmark version')
    return data,windows,old,conf,reviews


def prompts(root,reviews):
    sources=root/'private/results'
    texts={}
    with zipfile.ZipFile(sources/'wp2_prolecture_results.zip') as z:
        for x in map(json.loads,z.read('generations.jsonl').splitlines()):
            texts[x['prompt_id']]=(x['system'],x['user'])
    with zipfile.ZipFile(sources/'wp2_all_results.zip') as z:
        for x in map(json.loads,z.read('generations.jsonl').splitlines()):
            if x['mode']=='prolecture':
                texts[x['id']]=(x['system'],x['user'])
    ids={r[k] for r in reviews for k in ('question_id','subtitle_id','task_id')}
    require(set(texts)==ids and len(ids)==887,'Incomplete Q/T/S prompt set')
    return texts


def framepath(root,q):
    return root/'media/frames/wp3'/q['video']/q['file']


def frames(root,q):
    import numpy as np
    with np.load(framepath(root,q),allow_pickle=False) as z:
        a=z['frames']
    require(a.dtype==np.uint8 and a.shape==(7,288,512,3)
            and hashlib.sha256(a.tobytes()).hexdigest()==q['rgb_sha256'],f"RGB mismatch {q['key']}")
    return a


def compare_old(root,rerun):
    frozen=root/'private/results'
    runs=rerun.resolve()/'runs'
    def results(path):
        with zipfile.ZipFile(path) as z:
            return json.loads(z.read('summary.json'))['all_merged']
    previous=results(frozen/'manim_play_audit.zip')
    fresh=results(runs/'WP1/manim_play_audit.zip')
    for key in ('sources','tasks','validated','subsets','source_ids_with_public_match','primary_on_matched_sources'):
        require(fresh[key]==previous[key],f'WP1 mismatch: {key}')
    print('WP1 counts and overlap OK',fresh['source_ids_with_public_match'],fresh['primary_on_matched_sources'])
    def index(path,field,mode):
        with zipfile.ZipFile(path) as z:
            rows=[r for r in map(json.loads,z.read('generations.jsonl').splitlines())
                  if mode is None or r['mode']==mode]
        keyed={r[field]:r for r in rows}
        require(len(keyed)==len(rows),'Duplicate prompts in '+str(path))
        return keyed
    for old,new,field,mode,n in [
        ('wp2_prolecture_results.zip','text/wp2_prolecture_results.zip','prompt_id',None,598),
        ('wp2_all_results.zip','title/wp2_prolecture_results.zip','id','prolecture',289)]:
        a=index(frozen/old,field,mode)
        b=index(runs/'WP2'/new,field,mode)
        require(len(a)==n and set(a)==set(b),'WP2 prompt ID mismatch')
        for k in ('system','user','rendered_sha256','answer','limit_reached'):
            require(all(a[i][k]==b[i][k] for i in a),'WP2 mismatch: '+k)
        print('WP2 prompts and generations matched',new,n,'capped',sum(v['limit_reached'] for v in b.values()))
    print('Original 256-token Q/S pass checked. Extended generations and grading are separate.')


def audit(root,out,data,windows,reviews):
    rows=[]
    for v in sorted(data.values(),key=lambda x:x['publication']):
        vid=v['video']
        path=root/'media/videos'/vid/(vid+'.mp4')
        state='missing' if not path.is_file() else 'OK' if sha(path)==v['sha256'] else 'changed'
        rows.append(dict(**v,mp4=state))
        if v['group']!='earlier' or state!='OK':
            print(state,v['publication'],v['group'],vid,v['primary'],'questions',v['title'])
    save(out/'videos.csv',rows)
    print('MP4:',dict(Counter(x['mp4'] for x in rows)))
    for scope in ['benchmark','extra']:
        print(scope,dict(Counter(x['group'] for x in rows if x['scope']==scope)))
    source=root/'private/local.json'
    roots=[root/'media/videos']
    if source.is_file() and read(source).get('manim'):
        roots.append(Path(read(source)['manim'])/'data/videos')
    extras=[]
    for folder in roots:
        if not folder.is_dir():
            print('Source directory unavailable',folder)
            continue
        for file in sorted(folder.rglob('*.mp4')):
            if file.stem in data:
                continue
            info=file.with_suffix('.info.json')
            try:
                date=dt.datetime.strptime(str(read(info)['upload_date']),'%Y%m%d').date()
            except (OSError,ValueError,TypeError,KeyError):
                date=None
            extras.append(dict(file=str(file),upload_date=str(date or 'unknown'),
                               after_release=(date>RELEASE if date else None)))
    save(out/'unlisted.json',extras)
    for x in extras:
        if x['after_release'] is not False:
            print('Outside study roster, verify metadata',x)
    errors=[]
    for q in windows:
        try:
            frames(root,q)
        except (Exception,SystemExit) as exc:
            errors.append([q['key'],str(exc)])
    save(out/'frame_issues.json',errors)
    print('RGB verified',len(windows)-len(errors),'/',len(windows))
    print('Original WP2 inputs',len(prompts(root,reviews)))
    require(not errors and all(x['mp4']=='OK' for x in rows),'See videos.csv and frame_issues.json')
    print('MEDIA AUDIT OK')


def protocol(root):
    path=root/'code/WP3/temporal.py'
    spec=importlib.util.spec_from_file_location('temporal',path)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Direct:
    """Preserve the visual prompt and disable thinking for this checkpoint."""
    @property
    def tokenizer(self):
        return self.p.tokenizer

    def __init__(self,processor):
        self.p=processor

    def apply_chat_template(self,*args,**kwargs):
        rendered=self.p.apply_chat_template(*args,enable_thinking=False,**kwargs)
        require(isinstance(rendered,str) and '</think>' in rendered[-50:],
                'Unexpected chat template. Check the pinned Qwen3.5 checkpoint.')
        return rendered

    def __call__(self,**kwargs):
        return self.p(**kwargs)


def backend(args,root,out):
    import torch, transformers
    from transformers import AutoProcessor,Qwen3_5ForConditionalGeneration
    require(torch.cuda.is_available() and torch.cuda.is_bf16_supported(),'A BF16 CUDA GPU is required')
    if args.model:
        path=args.model.expanduser().resolve()
    else:
        from huggingface_hub import snapshot_download
        path=Path(snapshot_download(MODEL,revision=REV,local_files_only=not args.download,
                     allow_patterns=['*.json','*.safetensors','*.txt','*.jinja','*.model']))
    require(read(path/'config.json')['model_type']=='qwen3_5','Expected the dense Qwen3.5 model')
    print('Checking the four original weight shards...')
    for i,expected in enumerate(WEIGHTS,1):
        p=path/f'model.safetensors-{i:05d}-of-00004.safetensors'
        require(p.is_file() and sha(p)==expected,f'Unexpected weight file {p}')
    meta=dict(model=MODEL,revision=REV,shards=WEIGHTS,torch=str(torch.__version__),
              transformers=transformers.__version__,GPU=torch.cuda.get_device_name(0),
              protocol=sha(root/'code/WP3/temporal.py'),runner=sha(Path(__file__)),
              config={p.name:sha(p) for p in path.iterdir() if p.suffix in ('.json','.txt','.jinja','.model')},
              seed=17,thinking=False,attention='sdpa',release=str(RELEASE),weight_upload=str(UPLOAD))
    file=out/'run.json'
    require(not file.exists() or read(file)==meta,'Different code, model or environment. Use a fresh --out.')
    save(file,meta)
    torch.manual_seed(17)
    proc=Direct(AutoProcessor.from_pretrained(path,local_files_only=True))
    model=Qwen3_5ForConditionalGeneration.from_pretrained(path,local_files_only=True,dtype=torch.bfloat16,
                      device_map={'':'cuda:0'},attn_implementation='sdpa').eval()
    ids=[proc.p.tokenizer.encode(x,add_special_tokens=False) for x in LABELS]
    require(all(len(row)==1 for row in ids) and len({row[0] for row in ids})==4,'A–D token check failed')
    return torch,proc,model,[row[0] for row in ids]


def generate(engine,inputs,limit):
    torch,proc,model,_=engine
    n=inputs['input_ids'].shape[1]
    require(n+limit<=model.config.text_config.max_position_embeddings,'Context overflow')
    with torch.inference_mode():
        ids=model.generate(**inputs.to('cuda:0'),do_sample=False,num_beams=1,
                           max_new_tokens=limit,use_cache=True,temperature=None,
                           top_p=None,top_k=None,repetition_penalty=1.0,return_dict_in_generate=False)
    tokens=ids[0,n:].tolist()
    return dict(raw=proc.p.tokenizer.decode(tokens,skip_special_tokens=True,
                clean_up_tokenization_spaces=False).strip(),input_tokens=n,output_tokens=len(tokens),
                capped=len(tokens)==limit)


def logits(engine,inputs,gold):
    torch,_,model,ids=engine
    with torch.inference_mode():
        vector=model(**inputs.to('cuda:0'),use_cache=False,logits_to_keep=1).logits[0,-1].float()
        logp=vector[ids].log_softmax(0)
        return dict(hit=int(LABELS[int(logp.argmax())]==gold),logp=float(logp[LABELS.index(gold)]),
                    probs=logp.exp().tolist(),entropy=float(-(logp.exp()*logp).sum()),
                    logmass=float(vector[ids].logsumexp(0)-vector.logsumexp(0)))


def video_trial(engine,mod,a,q):
    answers={}
    for mode in ('rank','alone','first'):
        inputs,h=mod.encode(engine[1],a,mode)
        gen=generate(engine,inputs,24)
        answers[mode]=dict(**gen,prompt_hash=h,answer=mod.parse(gen['raw'],mode))
    gold=q['gold'][0]
    nat=logits(engine,mod.encode(engine[1],a,'first')[0],gold)
    rev=logits(engine,mod.encode(engine[1],a[[2,1,0,3,4,5,6]],'first')[0],gold)
    return dict(key=q['key'],sha=q['rgb_sha256'],gold=q['gold'],answers=answers,nat=nat,rev=rev)


def metrics(mod,q,preds,confidence):
    s=mod.score(q,preds)
    return dict(rank=s['rank'],alone=s['alone'],gain=s['delta'],pixel=s['pixel'],exact=s['exact'],
                pixel_exact=int(q['pixel']==q['gold']),first=s['first'],nearest=s['nearest'],
                valid_rank=s['valid_rank'],valid_alone=s['valid_alone'],valid_first=s['valid_first'],
                natural=float(confidence['nat_hit']),reverse=float(confidence['rev_hit']),
                logp_gap=float(confidence['delta']),entropy_gap=float(confidence['delta_H']))


def report(out,tag,data,records):
    import numpy as np
    columns=list(records[0]['scores'])
    videos=[]
    for vid,d in data.items():
        subset=[x['scores'] for x in records if x['video']==vid]
        if subset:
            videos.append(dict(video=vid,group=d['group'],scope=d['scope'],n=len(subset),
                               **{k:mean(r[k] for r in subset) for k in columns}))
    save(out/(tag+'_videos.csv'),videos)
    save(out/(tag+'_windows.csv'),[dict(video=x['video'],key=x['key'],**x['scores']) for x in records])
    result={}
    for groupname in ('benchmark','earlier','later','extra'):
        sub=[v for v in videos if (v['scope']=='extra' if groupname=='extra' else
             v['scope']=='benchmark' and (groupname=='benchmark' or v['group']==groupname))]
        if not sub:
            continue
        avg={k:mean(r[k] for r in sub) for k in columns}
        result[groupname]=dict(videos=len(sub),windows=sum(x['n'] for x in sub),**avg)
        if len(sub)>3:
            a=np.asarray([r['gain'] for r in sub])
            result[groupname]['gain_ci95']=np.quantile(np.random.default_rng(17).choice(
                a,(10000,len(a))).mean(axis=1),[.025,.975]).tolist()
        print(tag,groupname,len(sub),'videos', {k:round(avg[k],4) for k in
            ['rank','alone','pixel','exact','natural','reverse','valid_rank']})
    save(out/(tag+'.json'),result)


def evaluate_video(engine,root,out,mod,data,windows,old,conf,subset):
    records=[]
    baseline=[]
    for i,q in enumerate(windows,1):
        k=q['key']
        path=out/'video_cache'/(k+'.json')
        if not path.exists():
            item=video_trial(engine,mod,frames(root,q),q)
            save(path,item)
        item=read(path)
        require((item['key'],item['sha'],item['gold'])==(k,q['rgb_sha256'],q['gold']),k)
        if subset=='smoke':
            print(k,{m:r['raw'] for m,r in item['answers'].items()})
        answers={m:v['answer'] for m,v in item['answers'].items()}
        signal=dict(nat_hit=item['nat']['hit'],rev_hit=item['rev']['hit'],
                    delta=item['nat']['logp']-item['rev']['logp'],
                    delta_H=item['rev']['entropy']-item['nat']['entropy'])
        records.append(dict(video=q['video'],key=k,scores=metrics(mod,q,answers,signal)))
        before={m:old[k][m+'_answer'] for m in answers}
        baseline.append(dict(video=q['video'],key=k,scores=metrics(mod,q,before,conf[k])))
        if i%10==0 or i==len(windows):
            print('WP3+4',i,'/',len(windows),flush=True)
    if subset!='smoke':
        report(out,'qwen3vl_'+subset,data,baseline)
        report(out,'qwen35_'+subset,data,records)
    else:
        require(all(answers.values()),'Check the raw output format before continuing.')


def evaluate_text(engine,root,out,data,reviews,subset):
    inputs=prompts(root,reviews)
    if subset!='all':
        reviews=[r for r in reviews if data[r['youtube_id']]['group']=='later']
    if subset=='smoke':
        reviews=reviews[:1]
    ids=sorted({r[k] for r in reviews for k in ('question_id','task_id','subtitle_id')})
    answers={}
    for i,key in enumerate(ids,1):
        system,user=inputs[key]
        digest=hashlib.sha256(json.dumps([system,user]).encode()).hexdigest()
        path=out/'text_cache'/(key+'.json')
        if not path.exists():
            messages=[dict(role=r,content=[dict(type='text',text=t)]) for r,t in
                      [('system',system),('user',user)]]
            prompt=engine[1].apply_chat_template(messages,tokenize=False,add_generation_prompt=True)
            result=generate(engine,engine[1](text=[prompt],return_tensors='pt'),1024)
            save(path,dict(key=key,digest=digest,**result))
        answers[key]=read(path)
        require(answers[key]['digest']==digest and answers[key]['key']==key,key)
        if i%20==0 or i==len(ids):
            print('WP2',i,'/',len(ids),flush=True)
    review=[]
    for r in reviews:
        row={k:r[k] for k in ('youtube_id','task_id','subset','trigger_idx','required_windows',
                               'question','reference','rubric')}
        for mode,field in [('Q','question_id'),('T','task_id'),('S','subtitle_id')]:
            item=answers[r[field]]
            row[mode+'_answer']=item['raw']
            row[mode+'_capped']=item['capped']
            row[mode+'_correct']=''
        review.append(row)
    save(out/('wp2_review_'+subset+'.csv'),review)
    print('WP2 needs independent grading. Capped:',sum(x['capped'] for x in answers.values()))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage',choices=['audit','smoke','video','text','all','wp5','retry'])
    parser.add_argument('--root',type=Path,default=Path.cwd())
    parser.add_argument('--rerun',type=Path,help='Optional Qwen3-VL repeat directory to validate in audit mode')
    parser.add_argument('--out',type=Path)
    parser.add_argument('--model',type=Path,help='Existing full local model directory')
    parser.add_argument('--download',action='store_true',help='Allow downloading the pinned checkpoint')
    parser.add_argument('--post-only',action='store_true',help='Only three later lectures')
    args=parser.parse_args()
    root=args.root.resolve()
    out=(args.out or root/'runs/qwen35').resolve()
    if args.stage in ('wp5', 'retry') and (args.post_only or not __debug__):
        parser.error('Use the full split and run without -O.')
    if args.stage=='wp5':
        sys.path.insert(0,str(Path(__file__).resolve().parent/'code/WP5'))
        from qwen35_control import run_control
        run_control(args, root, (args.out or root/'runs/qwen35/wp5').resolve(), backend, protocol, sha)
        return
    require((root/'private/results/wp36_results.zip').is_file(),
            'Run from the populated prolecture-decontamination directory or pass --root.')
    out.mkdir(parents=True,exist_ok=True)
    lock=(out/'.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    data,windows,old,conf,reviews=inventory(root)
    if args.stage=='retry':
        if not (out/'run.json').is_file():
            raise SystemExit('Complete the original video run in this output directory first.')
        sys.path.insert(0,str(Path(__file__).resolve().parent/'code/WP3'))
        from retry_rank import retry
        retry(out, data, windows, protocol(root), lambda: backend(args,root,out),
              lambda q: frames(root,q), generate, read, save)
        return
    if args.stage=='audit':
        audit(root,out,data,windows,reviews)
        if args.rerun:
            compare_old(root,args.rerun)
        return
    subset='post' if args.post_only else 'all'
    if args.stage=='smoke':
        subset='smoke'
    if subset!='all':
        windows=[q for q in windows if data[q['video']]['group']=='later']
    if subset=='smoke':
        windows=windows[:1]
    if args.stage in ('smoke','video','all'):
        require(all(framepath(root,q).is_file() for q in windows),'Missing frame packs. Run audit first.')
    engine=backend(args,root,out)
    if args.stage in ('smoke','video','all'):
        evaluate_video(engine,root,out,protocol(root),data,windows,old,conf,subset)
    if args.stage in ('smoke','text','all'):
        evaluate_text(engine,root,out,data,reviews,subset)
    print('DONE',out)


if __name__=='__main__':
    main()
