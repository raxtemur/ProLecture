"""Run with python run.py retry.
Only the outputs that reached 256 tokens are regenerated. The old ZIP is read-only.
Use --check for a CPU-only input check. Reuse the same arguments to resume.
"""
import argparse, csv, fcntl, hashlib, io, json, os, sys, zipfile
from pathlib import Path
from collections import Counter
ROOT = Path('private/results')
DIGEST='c49aba299691b6c0f9f7e660061964ab2728dccdcd492ca8ce2b345eb19d7492'
LIMIT=1024
def js(v):
    return json.dumps(v,ensure_ascii=False,sort_keys=True,allow_nan=False)
def sha(b):
    return hashlib.sha256(b).hexdigest()
def check(ok,why):
    if not ok:
        raise ValueError(why)
def load_model(path):
    if not (path/'config.json').is_file():
        raise FileNotFoundError(f'No config.json in {path}. Specify --model /path/to/local/Qwen3-VL-8B-Instruct')
    import torch, transformers
    from transformers import AutoProcessor,Qwen3VLForConditionalGeneration
    check(torch.cuda.is_available(),'CUDA unavailable. Use a GPU session.')
    torch.manual_seed(17)
    proc=AutoProcessor.from_pretrained(str(path),local_files_only=True)
    model=Qwen3VLForConditionalGeneration.from_pretrained(str(path),local_files_only=True,
        dtype=torch.bfloat16,device_map='cuda:0',attn_implementation='sdpa').eval()
    cap=getattr(model.config.text_config,'max_position_embeddings',None)
    def generate(p):
        messages=[dict(role=k,content=[dict(type='text',text=p[k])]) for k in ('system','user')]
        prompt=proc.apply_chat_template(messages,tokenize=False,add_generation_prompt=True)
        check(sha(prompt.encode())==p['rendered_sha256'],'Template has changed, check environment')
        batch=proc(text=[prompt],return_tensors='pt',padding=True).to(model.device)
        n=batch['input_ids'].shape[1]
        check(n==p['input_tokens'],'Input length changed')
        check(not cap or n+LIMIT<=cap,f'Prompt exceeds context ({n}+{LIMIT} > {cap})')
        with torch.inference_mode():
            out=model.generate(**batch,max_new_tokens=LIMIT,do_sample=False,temperature=None,top_k=None,top_p=None)
        new=out[:,n:]
        first=proc.batch_decode(new[:,:256],skip_special_tokens=True,clean_up_tokenization_spaces=False)[0].strip()
        answer=proc.batch_decode(new,skip_special_tokens=True,clean_up_tokenization_spaces=False)[0].strip()
        return dict(answer=answer,prefix_256_equal=(sha(first.encode())==p["old_sha"]),input_tokens=n,output_tokens=new.shape[1],limit_reached=new.shape[1]>=LIMIT,
                    rendered_sha256=sha(prompt.encode()),torch=str(torch.__version__),transformers=transformers.__version__)
    return generate

def encode_csv(rows):
    f=io.StringIO(newline='')
    writer=csv.DictWriter(f,fieldnames=list(rows[0]))
    writer.writeheader()
    for r in rows:
        writer.writerow({k:js(v) if isinstance(v,(dict,list)) else v for k,v in r.items()})
    return f.getvalue().encode('utf-8-sig')

def read_source(file, fresh=False):
    if fresh:
        check(file.is_file(), "Fresh Q/S output is missing. Run python run.py text first.")
    else:
        check(sha(file.read_bytes())==DIGEST,'Expected the original, unchanged wp2_prolecture_results.zip from the 598-prompt run.')
    with zipfile.ZipFile(file) as z:
        files={name:z.read(name) for name in z.namelist()}
    summary=json.loads(files['summary.json'])
    gens={x['prompt_id']:x for x in map(json.loads,files['generations.jsonl'].splitlines())}
    rows=list(csv.DictReader(io.StringIO(files['review.csv'].decode('utf-8-sig'))))
    check(len(gens)==598 and len(rows)==309 and (fresh or sum(x['limit_reached'] for x in gens.values())==332),'Unexpected counts')
    check({x[k] for x in rows for k in ('question_id','subtitle_id')}==set(gens),'Missing IDs')
    if fresh:
        check(summary['settings']['max_new_tokens']==256,'Expected a 256-token first pass')
        check(set(read_source(ROOT/'wp2_prolecture_results.zip')[2])==set(gens),'Prompt set differs from original')
    for key,x in gens.items():
        check(sha(js({k:x[k] for k in ('condition','system','user')}).encode())==key,'Invalid prompt hash')
        check((x['output_tokens']==256)==x['limit_reached'],'Invalid length flag')
    return files,summary,gens,rows

def run(files,summary,gens,rows,out,model,loader=load_model,parent_digest=DIGEST):
    todo=[k for k,x in gens.items() if x['limit_reached']]
    src=summary['settings']
    version=sha(Path(__file__).read_bytes())
    cache=out/'retry_cache'/sha(js([version,parent_digest,str(model),LIMIT]).encode())
    cache.mkdir(parents=True,exist_ok=True)
    generate=None
    for i,k in enumerate(todo,1):
        x=gens[k]
        path=cache/(k+'.json')
        if not path.exists():
            if generate is None:generate=loader(model)
            # Only system/user are given to the chat template.
            request={f:x[f] for f in ('system','user','rendered_sha256','input_tokens')}
            request['old_sha']=sha(x['answer'].encode())
            result=generate(request)
            check(result['answer'] and result['rendered_sha256']==x['rendered_sha256'],'Invalid generation')
            check(all(x[f]==result[f] for f in ('torch','transformers')),'Use the same torch and transformers versions as in the original run')
            tmp=path.with_suffix('.tmp')
            tmp.write_text(js(dict(prompt_id=k,**result)),encoding='utf-8')
            os.replace(tmp,path)
        new=json.loads(path.read_text(encoding='utf-8'))
        check(new['prompt_id']==k and new['input_tokens']==x['input_tokens'] and new['rendered_sha256']==x['rendered_sha256'],'Mismatched cache record')
        check(bool(new['answer']) and (new['output_tokens']==LIMIT)==new['limit_reached'],'Bad cached output')
        x.update(new)
        if i==1 or i%10==0 or i==len(todo):
            print(f'Retry {i}/{len(todo)}',flush=True)
    for k,x in gens.items():
        x['actual_max_new_tokens']=LIMIT if k in todo else 256
    for row in rows:
        q=gens[row['question_id']];s=gens[row['subtitle_id']]
        row.update(q_limit=q['limit_reached'],sub_limit=s['limit_reached'],question_only_answer=q['answer'],subtitles_only_answer=s['answer'])
        check(not row['q_correct'] and not row['sub_correct'],'Input already scored')
    changed=[k for k in todo if not gens[k]['prefix_256_equal']]
    flags=[k for k,x in gens.items() if x['limit_reached']]
    summary.update(original_settings=src,settings=dict(src,max_new_tokens=LIMIT,runner_sha256=version,
                   reuse_policy='Only regenerate outputs at the original 256-token limit. See actual_max_new_tokens.'),
                   parent_sha256=parent_digest,reused=len(gens)-len(todo),regenerated=len(todo),
                   reached_token_limit=len(flags),still_at_limit_ids=flags,changed_prefix_ids=changed,
                   empty_answers=sum(not x['answer'] for x in gens.values()),scoring='pending manual review')
    files.update({'summary.json':json.dumps(summary,ensure_ascii=False,indent=2).encode(),
        'generations.jsonl':''.join(js(x)+'\n' for x in gens.values()).encode(),'review.csv':encode_csv(rows)})
    dest=out/'wp2_prolecture_results_1024.zip'
    tmp=dest.with_suffix('.tmp')
    with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for n,b in files.items():z.writestr(n,b)
    with zipfile.ZipFile(tmp) as z:
        check(z.testzip() is None,'ZIP validation failed')
    os.replace(tmp,dest)
    print(f'Reused {len(gens)-len(todo)} | regenerated {len(todo)} | at 1024 tokens {len(flags)} | different decoded prefixes {len(changed)}')
    print(dest)
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--source',type=Path,default=ROOT/'wp2_prolecture_results.zip')
    parser.add_argument('--out',type=Path, default=Path('runs/WP2/retry'))
    parser.add_argument('--fresh',action='store_true',help='Retry the current runs/WP2/text output')
    args=parser.parse_args()
    if args.fresh:
        args.source=Path('runs/WP2/text/wp2_prolecture_results.zip')
        if args.out==Path('runs/WP2/retry'):
            args.out=Path('runs/WP2/fresh_retry')
    data=read_source(args.source,args.fresh)
    model=Path(os.environ.get('QWEN_MODEL','models/Qwen3-VL-8B-Instruct'))
    if args.fresh:
        check(Path(data[1]['settings']['model']).resolve()==model.resolve(),'Changed checkpoint')
    capped=sum(x['limit_reached'] for x in data[2].values())
    print(f'598 prompts | reuse {598-capped} | retry {capped} | cap 1024',flush=True)
    if args.check:return
    out=args.out or args.source.parent
    out.mkdir(parents=True,exist_ok=True)
    with (out/'.retry.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        run(*data,out,model,parent_digest=sha(args.source.read_bytes()))
if __name__=='__main__':main()
