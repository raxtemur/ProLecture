"""WP2 title ablation plus an optional text-only sensitivity check. Offline."""
import argparse, csv, hashlib, io, json, os, re, sys, zipfile, fcntl
from collections import Counter, defaultdict
from pathlib import Path

REV='0c351dd01ed87e9c1b53cbc748cba10e6187ff3b'
BASE = Path('runs/WP2')
MODEL = Path(os.environ.get('QWEN_MODEL','models/Qwen3-VL-8B-Instruct'))
ROOT = Path(__file__).resolve().parents[3]/'private/wp2/title'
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
def validate(P):
    require(Counter(p['mode'] for p in P)=={'prolecture':289,'long':25,'pilot':16},'Incomplete manifest')
    D={p['id']:p for p in P}
    require(len(D)==len(P),'Duplicate prompt ID')
    require(all(set(p)=={'id','mode','limit','system','user'} and not re.search(r'<\|[^<>]*\|>',p['user']) for p in P),'Unexpected fields or tokens')
    for mode,n in [('prolecture',309),('long',32)]:
        rows=csvdata(mode)
        require(len(rows)==n and set(a['id'] for a in rows)=={p['id'] for p in P if p['mode']==mode},mode)
        counts=Counter(a['id'] for a in rows)
        for a in rows:
            expected='Lecture title:\n'+a['title']+'\n\n'+('Question:\n' if mode=='prolecture' else '')+a['question']
            require(a['title'].strip() and expected==D[a['id']]['user'],a['id'])
            if mode=='prolecture':require(counts[a['id']]==int(a['required']),a['id'])
    cf=csvdata('pilot')
    require(len(cf)==8 and sum(a['design']=='changed' for a in cf)==7,'Pilot count')
    for a in cf:
        for arm in ['control','variant']:
            p=D[a[arm+'_id']]
            require(p['user']=='Question:\n'+a[arm+'_question'] and p['mode']=='pilot','Bad pilot prompt')
    require(len(csvdata('titles'))==34,'Title inventory')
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
        return dict(answer=answer,input_tokens=n,output_tokens=int(tok.shape[1]),
                    limit_reached=bool(tok.shape[1]>=p['limit']),rendered_sha256=sha(prompt),
                    torch=str(torch.__version__),transformers=transformers.__version__)
    return one
def makepack(out,P,A,settings,modes):
    material={'generations.jsonl':'\n'.join(js(A[p['id']]) for p in P)+'\n'}
    for mode in modes:
        rows=csvdata(mode)
        if mode=='pilot':
            for a in rows:
                for arm in ['control','variant']:
                    ans=A[a[arm+'_id']]
                    a[arm+'_answer']=ans['answer'];a[arm+'_limit']=ans['limit_reached']
                a.update(control_correct='',variant_correct='',variant_repeats_control='',notes='')
        else:
            for a in rows:
                ans=A[a['id']]
                a.update(title_answer=ans['answer'],limit_reached=ans['limit_reached'])
                if mode=='long':a.update(title_matches='') # clean, edited, neither, unclear
                else:a.update(title_correct='')
                a['notes']=''
        material[mode+'_review.csv']=encoded(rows)
    material['titles.csv']=read('titles.csv').encode('utf-8-sig')
    meta=dict(settings=settings,counts=dict(Counter(p['mode'] for p in P)),
              unique=len(A),empty=sum(not a['answer'] for a in A.values()),
              limit=sum(a['limit_reached'] for a in A.values()),scoring='pending review')
    material['summary.json']=js(meta)
    material['README.md']=read('README.md')
    material['score.py']=read('score.py')
    tmp=out.with_suffix('.tmp')
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
        for k,v in material.items():z.writestr(k,v)
    tmp.replace(out)
    print(js(meta)); print(out.resolve())
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--mode',choices=['title','pilot','all','long','prolecture'],default='title')
    parser.add_argument('--model',type=Path,default=MODEL)
    parser.add_argument('--out',type=Path,default=BASE/'title')
    args=parser.parse_args()
    modes={'title':['prolecture','long'],'all':['prolecture','long','pilot']}.get(args.mode,[args.mode])
    P=json.loads(read('inputs.json'));validate(P)
    P=[p for p in P if p['mode'] in modes]
    print('Validated',dict(Counter(p['mode'] for p in P)), 'total',len(P),flush=True)
    if args.check:
        print('Local model config:',(args.model/'config.json').is_file(),args.model)
        return
    require((args.model/'config.json').is_file(),'No local model config. Use --model PATH')
    settings=dict(model=str(args.model.resolve()),seed=17,do_sample=False,runner=sha(read('__main__.py')),
                  attention='sdpa',dtype='bfloat16',weights_independently_verified=False)
    target=args.out;target.mkdir(exist_ok=True,parents=True)
    lock=(target/'run.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    cache=target/'cache';cache.mkdir(exist_ok=True)
    answers={};generate=None
    for p in P:
        digest=sha(js([settings,p]))
        dest=cache/(digest+'.json')
        if dest.exists():
            row=json.loads(dest.read_text(encoding='utf-8'))
            require(row['digest']==digest and all(row[k]==v for k,v in p.items()),'Cache mismatch')
        else:
            if generate is None:generate=engine(args.model)
            row={**p,'digest':digest,**generate(p)}
            tmp=dest.with_suffix('.tmp');tmp.write_text(js(row),encoding='utf-8');tmp.replace(dest)
        answers[p['id']]=row
        print(f'{len(answers)}/{len(P)}',flush=True)
    makepack(target/('wp2_'+args.mode+'_results.zip'),P,answers,settings,modes)
if __name__=='__main__':main()
