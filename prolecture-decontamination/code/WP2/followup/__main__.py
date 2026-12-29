"""WP2 title ablation plus an optional text-only sensitivity check. Offline."""
import argparse, csv, hashlib, io, json, os, re, sys, zipfile, fcntl
from collections import Counter, defaultdict
from pathlib import Path

REV='0c351dd01ed87e9c1b53cbc748cba10e6187ff3b'
BASE = Path('runs/WP2')
MODEL = Path(os.environ.get('QWEN_MODEL','models/Qwen3-VL-8B-Instruct'))
ROOT = Path(__file__).resolve().parents[3]/'private/wp2/followup'
def read(name):
    if name in ('__main__.py','score.py'): return Path(__file__).with_name(name).read_text()
    if ROOT.is_dir(): return (ROOT/name).read_text(encoding='utf-8-sig')
    with zipfile.ZipFile(ROOT) as z: return z.read(name).decode('utf-8-sig')
def csvdata(name):
    return list(csv.DictReader(io.StringIO(read(name+'.csv'))))
def encoded(L):
    s=io.StringIO(newline='')
    w=csv.DictWriter(s,fieldnames=L[0].keys());w.writeheader();w.writerows(L)
    return s.getvalue().encode('utf-8-sig')
def js(x):return json.dumps(x,ensure_ascii=False,sort_keys=True)
def sha(x):return hashlib.sha256(x.encode()).hexdigest()
def require(ok,why):
    if not ok: raise ValueError(why)
def engine(model):
    import torch, transformers
    from transformers import AutoProcessor,Qwen3VLForConditionalGeneration
    require(torch.cuda.is_available(),'GPU session required')
    torch.manual_seed(17)
    proc=AutoProcessor.from_pretrained(str(model),local_files_only=True)
    net=Qwen3VLForConditionalGeneration.from_pretrained(str(model),local_files_only=True,
        dtype=torch.bfloat16,device_map='cuda:0',attn_implementation='sdpa').eval()
    def one(p):
        messages=[{'role':k,'content':[{'type':'text','text':p[k]}]} for k in ('system','user')]
        prompt=proc.apply_chat_template(messages,tokenize=False,add_generation_prompt=True)
        batch=proc(text=[prompt],return_tensors='pt',padding=True).to(net.device)
        n=batch['input_ids'].shape[1]
        cap=getattr(net.config.text_config,'max_position_embeddings',None)
        require(not cap or n+p['limit']<=cap,'Context overflow')
        with torch.inference_mode():
            tok=net.generate(**batch,max_new_tokens=p['limit'],do_sample=False,
                             temperature=None,top_k=None,top_p=None)[:,n:]
        answer=proc.batch_decode(tok,skip_special_tokens=True,clean_up_tokenization_spaces=False)[0].strip()
        raw=tok[0].tolist()
        pre=proc.batch_decode(tok[:,:1024],skip_special_tokens=True,clean_up_tokenization_spaces=False)[0].strip()
        special=set(proc.tokenizer.all_special_ids)
        return dict(answer=answer,first1024_sha=sha(pre),special_tokens=sum(t in special for t in raw),
                    tail_token_ids=raw[-16:],input_tokens=n,output_tokens=int(tok.shape[1]),
                    limit_reached=bool(tok.shape[1]>=p['limit']),rendered_sha256=sha(prompt),
                    torch=str(torch.__version__),transformers=transformers.__version__)
    return one
def main():
    parser=argparse.ArgumentParser(description='Paired short-form WP2 pilot, or separate token-limit sensitivity test')
    parser.add_argument('--mode',choices=['brief','extend'],default='brief')
    parser.add_argument('--model',type=Path,default=MODEL)
    parser.add_argument('--out',type=Path,default=BASE/'followup')
    parser.add_argument('--check',action='store_true')
    args=parser.parse_args()
    isbrief=args.mode=='brief'
    old={a['id']:a for a in json.loads(read('old.json'))}
    data=csvdata('pilot')
    jobs=[]
    for a in old.values():
        if not (a['mode']=='pilot' if isbrief else a['limit_reached']):continue
        system=a['system']
        if isbrief:
            system=('Answer this math question in English in at most 60 words. Give the requested result first, '
                    'then one compact calculation or justification. Use plain text. Stop immediately after the justification.')
        jobs.append(dict(id=a['id'],user=a['user'],system=system,limit=1024 if isbrief else 2048))
    J={a['id'] for a in jobs}
    require(len(jobs)==len(J)==(16 if isbrief else 61),'Incomplete inputs')
    if isbrief:require(J=={a[k+'_id'] for a in data for k in ('control','variant')},'Pair mismatch')
    print(args.mode,len(jobs),'inputs. Local config:',(args.model/'config.json').is_file(),flush=True)
    if args.check:return
    require((args.model/'config.json').is_file(),'No local model config. Use --model PATH')
    args.out.mkdir(exist_ok=True,parents=True)
    lock=(args.out/'lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    cache=args.out/'cache';cache.mkdir(exist_ok=True)
    settings=dict(mode=args.mode,model=str(args.model.resolve()),seed=17,do_sample=False,
                  runner=sha(read('__main__.py')),dtype='bfloat16',attention='sdpa')
    A={};gen=None
    for p in jobs:
        oid=p['id'];key=sha(js([settings,p]))
        path=cache/(key+'.json')
        if not path.exists():
            if gen is None:gen=engine(args.model)
            ans=gen(p)
            a=dict(**p,**ans,digest=key,original_id=oid)
            if not isbrief:
                a['template_match']=a['rendered_sha256']==old[oid]['rendered_sha256']
                a['prefix_match']=a['first1024_sha']==sha(old[oid]['answer'])
            tmp=path.with_suffix('.tmp');tmp.write_text(js(a),encoding='utf-8');tmp.replace(path)
        a=json.loads(path.read_text(encoding='utf-8'))
        require(a['digest']==key and a['original_id']==oid,'Cache mismatch')
        A[oid]=a
        print(f'{len(A)}/{len(jobs)}',flush=True)
    summary=dict(settings=settings,n=len(A),empty=sum(not a['answer'] for a in A.values()),
                 limit=sum(a['limit_reached'] for a in A.values()))
    if not isbrief:
        summary['template_mismatches']=[k for k,a in A.items() if not a['template_match']]
        summary['prefix_mismatches']=[k for k,a in A.items() if not a['prefix_match']]
    out=args.out/('wp2_'+args.mode+'_results.zip')
    tmp=out.with_suffix('.tmp')
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('summary.json',js(summary))
        z.writestr('generations.jsonl',''.join(js(v)+'\n' for v in A.values()))
        z.writestr('README.md',read('README.md'))
        if isbrief:
            for a in data:
                for k in ('control','variant'):
                    res=A[a[k+'_id']]
                    a[k+'_answer']=res['answer'];a[k+'_limit']=res['limit_reached']
                a.update(control_correct='',variant_correct='',variant_repeats_control='',notes='')
            z.writestr('pilot_review.csv',encoded(data))
            z.writestr('score.py',read('score.py'))
        else:
            z.writestr('extension.csv',encoded([dict(id=k,group=old[k]['mode'],previous=old[k]['answer'],
                current=a['answer'],limit=a['limit_reached'],template_match=a['template_match'],
                prefix_match=a['prefix_match']) for k,a in A.items()]))
    tmp.replace(out);print(js(summary));print(out.resolve())
if __name__=='__main__':main()
