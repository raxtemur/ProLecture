def experiment_data(r):
    frames=c.frames(r)
    shown=frames[[0,1,2]+[3+j for j in r['shown']]]
    return shown
def train_example(r,mode):
    names=[c.COLORS[x] for x in r['order']]
    desc='The nodes light up in this order: '+', '.join(names)+'.'
    content=[]; ims=[]
    if mode=='text':
        content.append(dict(type='text',text='Describe the four highlights for this graph with points '+str(r['nodes'])+'.'))
    else:
        for a in c.frames(r)[[0,1,2]+[3+x for x in r['order']]]:
            content.append(dict(type='image'))
            ims.append(Image.fromarray(a))
        content.append(dict(type='text',text=('Which color appeared immediately after the three purple highlights? Answer with one color.' if mode=='qa' else 'Describe the order of the four colors highlighted after purple.')))
    text=proc.apply_chat_template([dict(role='user',content=content)],tokenize=False,add_generation_prompt=True)
    x=proc(text=[text],images=ims or None,return_tensors='pt').to('cuda:0')
    ans=names[0] if mode=='qa' else desc
    tail=proc.tokenizer(ans,add_special_tokens=False,return_tensors='pt').input_ids.to('cuda:0')
    x.pop('token_type_ids',None)
    x['input_ids']=torch.cat([x['input_ids'],tail[:,:-1]],1)
    # Qwen3.5 tracks image/text positions. The appended answer is plain text.
    if 'mm_token_type_ids' in x:
        ids = x['mm_token_type_ids']
        x['mm_token_type_ids'] = torch.cat([ids, ids.new_zeros(tail[:, :-1].shape)], dim=1)
    x['attention_mask']=torch.ones_like(x['input_ids'])
    return x,tail
def attach():
    class LoRA(torch.nn.Module):
        def __init__(self,l):
            super().__init__()
            self.base=l
            self.A=torch.nn.Parameter(torch.empty(8,l.in_features,device=l.weight.device,dtype=torch.float32))
            torch.nn.init.kaiming_uniform_(self.A,a=5**.5)
            self.B=torch.nn.Parameter(torch.zeros(l.out_features,8,device=l.weight.device,dtype=torch.float32))
        def forward(self,x):
            return self.base(x)+2*((x.float()@self.A.T)@self.B.T).to(x.dtype)
    model.requires_grad_(False)
    modules=[]
    for layer in model.model.language_model.layers[-8:]:
        # Hybrid Qwen3.5 has linear-attention blocks without these projections.
        if not hasattr(layer, 'self_attn'):
            continue
        for name in ['q_proj','v_proj']:
            att=layer.self_attn
            prev=getattr(att,name)
            new=LoRA(prev)
            setattr(att,name,new)
            modules.append((att,name,prev,new))
    return modules
def train(rows,mode,out):
    torch.manual_seed(17)
    mods=attach()
    params=[p for _,_,_,m in mods for p in (m.A,m.B)]
    optim=torch.optim.AdamW(params,lr=0.0002,weight_decay=0)
    trainrows=[r for r in rows if r['split']=='train']
    losses=[]
    # No dropout. Keep frozen weights in eval mode and update only the low-rank residual.
    for epoch in range(2):
        random.Random(17+epoch).shuffle(trainrows)
        optim.zero_grad(set_to_none=True)
        for i,r in enumerate(trainrows):
            x,y=train_example(r,mode)
            pred=model(**x,use_cache=False,logits_to_keep=y.shape[1]).logits
            loss=torch.nn.functional.cross_entropy(pred[0].float(),y[0])
            if not torch.isfinite(loss):raise ValueError('Nonfinite loss')
            (loss/4).backward()
            losses.append(float(loss.detach()))
            if (i+1)%4==0:
                torch.nn.utils.clip_grad_norm_(params,1.0,error_if_nonfinite=True)
                optim.step()
                optim.zero_grad(set_to_none=True)
            if (i+1)%40==0:print('LoRA',mode,epoch+1,i+1,'loss',round(t.mean(losses[-40:]),4),flush=True)
    if not any(bool(p.abs().max().item()) for p in params[1::2]):raise RuntimeError('No LoRA update')
    t.dump(out/(mode+'_loss.json'),losses)
    return mods
def calibrate(out):
    rows=json.loads(json.dumps(c.split()))  # normalize node tuples before comparing a saved JSON split
    assert len({str(r['nodes']) for r in rows})==400
    guard(out/'split.json',rows)
    summary={}
    for mode in ['base','qa','caption','text']:
        p=out/('synthetic_'+mode+'.json')
        if not p.exists():
            mods=train(rows,mode,out) if mode!='base' else []
            results=[]
            for i,r in enumerate(rows):
                results.append(dict(id=r['id'],split=r['split'],gold=r['gold'],**measure(experiment_data(r),r['gold'])))
                if (i+1)%50==0:print('WP5',mode,i+1,'/',len(rows),flush=True)
            for att,name,layer,_ in mods:setattr(att,name,layer)
            del mods
            t.dump(p,results)
        results=read(p)
        if len(results)!=len(rows) or any(
                any(a[k]!=b[k] for k in ('id','gold','split')) for a,b in zip(results,rows)):
            raise ValueError(f'Incomplete or misaligned WP5 cache in {p}')
        if mode=='base':baseline=results
        for a,b in zip(results,baseline):
            assert (a['id'],a['gold'],a['split'])==(b['id'],b['gold'],b['split'])
            a['change']=a['nat_logp']-b['nat_logp']
            a['gain']=a['nat_hit']-b['nat_hit']
        functions=['nat_logp','delta','delta_H','change']
        summary[mode]={k:c.evaluate(results,k) for k in functions}
        summary[mode]['accuracy']={s:{k:t.mean([r[k] for r in results if r['split']==s]) for k in ['nat_hit','gain','nat_logmass']} for s in ['train','test','cal']}
        summary[mode]['gain_difference']=summary[mode]['accuracy']['train']['gain']-summary[mode]['accuracy']['test']['gain']
        t.dump(out/'wp5.json',summary)
        print(mode,summary[mode]['accuracy'],flush=True)
