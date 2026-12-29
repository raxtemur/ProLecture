"""Recompute numeric results from the ProLecture pilot without running archived code.
Requires Python 3, NumPy. python verify_wp36.py wp36_results.zip [output_directory]
Proportions in [0,1], differences in proportion units, log scores in nats.
"""
import csv, json, zipfile, io, re, hashlib, sys, itertools
from collections import Counter
from pathlib import Path
import numpy as np
B=10000
def un(z,k):return zipfile.ZipFile(io.BytesIO(z.read(k)))
def table(z,k):return list(csv.DictReader(io.StringIO(z.read(k).decode('utf-8-sig'))))
def load(z,k):return json.loads(z.read(k))
def unique(x,k):
    d={r[k]:r for r in x}
    assert len(d)==len(x)
    return d
def near(x,y):
    if not np.allclose(np.asarray(x,float), np.asarray(y,float),rtol=1e-6,atol=2e-7):raise ValueError((x,y))
def parse(s,mode):
    a=re.sub(r'^\s*(?:###\s*)?ANSWER\s*[:=]\s*','',s.upper())
    a=re.sub(r"""[\s\[\](){},.:"'\x60*>→\-]""",'',a)
    valid=a in list('ABCD') if mode=='first' else sorted(a)==list('ABCD')
    return a if valid else ''
def pair(s,g):return (sum(s.index(i)<s.index(j) for i,j in itertools.combinations(g,2))/6 if s else 0.)
def stats(x,bs):
    lo,hi=np.percentile(bs,[2.5,97.5])
    return [float(x),float(lo),float(hi)]
def check_prob(r):
    for k in ('nat','rev'):
        P=r[k+'_probs']
        p=np.array(json.loads(P) if isinstance(P,str) else P)
        assert len(p)==4 and min(p)>0
        near(p.sum(),1)
        ix='ABCD'.index(r['gold'])
        near(r[k+'_hit'],int(p.argmax()==ix))
        near(np.log(p[ix]),r[k+'_logp'])
        near(-p@np.log(p),r[k+'_entropy'])
    near(float(r['nat_logp'])-float(r['rev_logp']),r['delta'])
    near(float(r['rev_entropy'])-float(r['nat_entropy']),r['delta_H'])
def save(name,rows):
    with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
if not __debug__:raise SystemExit('Run with assertions enabled.')
out=Path(sys.argv[2] if len(sys.argv)>2 else 'wp36_audit')
out.mkdir(parents=True,exist_ok=True)
z=zipfile.ZipFile(sys.argv[1])
w=un(z,'wp3_results.zip');kit=un(z,'prolecture_wp36.zip')
for obj in [z,w,kit,un(kit,'wp3_temporal.zip')]:assert obj.testzip() is None
assert hashlib.sha256(z.read('prolecture_wp36.zip')).hexdigest()==load(z,'run.json')['archive']
r3=load(w,'run.json')
assert r3['package_sha256']==hashlib.sha256(kit.read('wp3_temporal.zip')).hexdigest()
assert r3['config_sha256']==load(z,'run.json')['config']
assert w.read('protocol/__main__.py')==kit.read('temporal.py')
v=unique(table(w,'per_video.csv'),'youtube_id')
sel=load(w,'selection.json')
assert set(v)==set(sel)==set(r3['video_hashes'])
trials=unique(table(w,'trials.csv'),'key')
wp4=unique(table(z,'wp4_windows.csv'),'key')
qs=unique([q for el in sel.values() for q in el['accepted']],'key')
assert set(qs)==set(trials)==set(wp4)
gens=[json.loads(line) for line in w.read('generations.jsonl').splitlines()]
ans={(a['key'],a['mode']):a for a in gens}
assert len(gens)==len(ans)==3*len(qs)
invalid=[];rows=[]
for key,q in qs.items():
    a=trials[key];e=wp4[key];g=q['gold'];video=q['video']
    assert video==a['video']==e['video'] and a['gold']==g and e['gold']==g[0]
    assert q['rgb_sha256']==e['sha'] and sorted(g)==list('ABCD')
    assert q['pixel']==a['pixel_answer'] and q['nearest']==a['nearest_answer']
    check_prob(e)
    for mode in ('rank','alone','first'):
        item=ans[key,mode]
        assert item['rgb_sha256']==e['sha']
        assert parse(item['raw'],mode)==item['answer']==a[mode+'_answer']
        if not item['answer']:invalid.append([key,mode,item['raw']])
    rank,alone,pix=(pair(a[k+'_answer'],g) for k in ('rank','alone','pixel'))
    ex=int(a['rank_answer']==g);px=int(q['pixel']==g)
    fi=int(a['first_answer']==g[0]);nn=int(q['nearest']==g[0])
    for k,x in dict(rank=rank,alone=alone,pixel=pix,exact=ex,first=fi,nearest=nn,delta=rank-alone).items():near(a[k],x)
    near(e['pixel'],nn);near(e['nat_hit'],fi)
    rev=float(e['rev_hit'])
    rows.append(dict(video=video,key=key,rank=rank,alone=alone,pixel=pix,delta=rank-alone,rank_pixel=rank-pix,
        exact=ex,exact_alone=int(a['alone_answer']==g),exact_pixel=px,exact_gap=ex-px,first=fi,nearest=nn,first_nn=fi-nn,
        rev=rev,first_rev=fi-rev,logp_diff=float(e['delta']),entropy_diff=float(e['delta_H']),
        switched=int(np.argmax(json.loads(e['nat_probs']))!=np.argmax(json.loads(e['rev_probs']))),
        first_is_D=int(a['first_answer']=='D'),gold_is_D=int(g[0]=='D'),abcd=int(a['alone_answer']=='ABCD')))
keys=list(rows[0])[2:]
vs=[]
for video,meta in v.items():
    r=[a for a in rows if a['video']==video]
    assert len(r)==int(meta['n']) and len(r)>0
    d={k:float(np.mean([a[k] for a in r])) for k in keys}
    for k in ['rank','alone','pixel','delta','exact','first','nearest']:near(d[k],meta[k])
    vs.append(dict(video=video,scope=meta['scope'],group=meta['group'],n=len(r),**d))
save('videos.csv',vs)
main=[r for r in vs if r['scope']=='benchmark']
metrics=load(w,'metrics.json')
S={}
def boot(d,rng):
    a=np.array([[r[k] for k in keys] for r in d])
    return a.mean(0),a[rng.integers(len(d),size=(B,len(d)))].mean(axis=1)
for name,vs0 in [('benchmark',main),('all',vs),('complete_benchmark',[r for r in main if r['n']==8])]:
    S[name]={}
    rng=np.random.default_rng(17)
    for label in ['total','earlier','later','boundary']:
        group=[r for r in vs0 if label=='total' or r['group']==label]
        if not group:continue
        point,bs=boot(group,np.random.default_rng(17) if label=='total' else rng)
        S[name][label]={'n':len(group),'windows':sum(r['n'] for r in group),**{k:stats(point[j],bs[:,j]) for j,k in enumerate(keys)}}
        for k in ['rank','alone','first','nearest','exact','pixel','delta']:near(S[name][label][k][0],metrics[name][label][k])
        if label=='earlier':left,bl=point,bs
        if label=='later':
            S[name]['early_minus_late']={k:stats(left[j]-point[j],bl[:,j]-bs[:,j]) for j,k in enumerate(keys)}
    near(S[name]['total']['delta'][1:],metrics[name]['delta_ci95'])
    near(S[name]['early_minus_late']['delta'][1:],metrics[name]['earlier_minus_later']['delta']['exploratory_ci95'])
    S[name]['window_counts']={}
    for label in ('total','earlier','later','boundary'):
        ids={r['video'] for r in vs0 if label=='total' or r['group']==label}
        rw=[r for r in rows if r['video'] in ids]
        if not rw:continue
        S[name]['window_counts'][label]={k:float(sum(r[k] for r in rw)) for k in ('exact','exact_pixel','exact_alone','first','nearest','switched','abcd','first_is_D','gold_is_D')}
        S[name]['window_counts'][label]['pooled_delta']=float(np.mean([r['delta'] for r in rw]))
for k,k4 in [('first','nat_hit'),('nearest','pixel'),('rev','rev_hit'),('logp_diff','delta'),('entropy_diff','delta_H')]:
    near(S['benchmark']['total'][k][0],load(z,'wp4.json')['all_benchmark'][k4])
S['invalid']=invalid
S['rejection_reasons']=dict(Counter(r['reason'] for s in sel.values() for r in s['rejected']))
S['generations']=len(gens)
# Synthetic samples: sampling separately in train and held-out test; paired model comparisons.
split=load(z,'split.json')
assert len(split)==len(unique(split,'id'))==len({str(d['nodes']) for d in split})==400
for r in split:assert r['gold']=='ABCD'[r['shown'].index(r['order'][0])]
ix=lambda s:np.flatnonzero([r['split']==s for r in split])
tr,te,ca=map(ix,['train','test','cal'])
assert (len(tr),len(te),len(ca))==(200,100,100)
rng=np.random.default_rng(17)
def weights(n):
    return rng.multinomial(n,[1/n]*n,size=B).astype(float)/n
wt,wn=weights(len(tr)),weights(len(te))
def diff(d):
    return stats(d[tr].mean()-d[te].mean(),wt@d[tr]-wn@d[te])
wp5=load(z,'wp5.json')
S['synthetic']={}
det=[];controls={}
for m in ['base','qa','caption','text']:
    obj=S['synthetic'][m]={}
    syn=load(z,'synthetic_'+m+'.json')
    assert len(syn)==len(split)
    for r,s in zip(syn,split):
        assert all(r[k]==s[k] for k in ('id','split','gold'))
        check_prob(r)
    val=lambda k:np.array([r[k] for r in syn],float)
    hit=val('nat_hit')
    if m=='base':basehit=hit;lp0=val('nat_logp')
    else:
        losses=np.array(load(z,m+'_loss.json'))
        assert losses.shape==(400,) and np.all(np.isfinite(losses))
        obj['epoch_mean_loss']=losses.reshape(2,-1).mean(1).tolist()
    obj['accuracy']={s:float(hit[ix(s)].mean()) for s in ['train','test','cal']}
    for s,k in obj['accuracy'].items():near(k,wp5[m]['accuracy'][s]['nat_hit'])
    obj['gain_difference']=diff(hit-basehit)
    near(obj['gain_difference'][0],wp5[m]['gain_difference'])
    for k in ['nat_logp','delta','delta_H','change']:
        v0=val(k) if k!='change' else val('nat_logp')-lp0
        d=v0[tr,None]-v0[None,te]
        u=(d>0)+0.5*(d==0)
        ba=((wt@u)*wn).sum(1)
        if m=='base':controls[k]=(u.mean(),ba)
        auc=stats(u.mean(),ba)
        dac=stats(auc[0]-controls[k][0],ba-controls[k][1])
        ref=wp5[m][k]
        near(auc[0],ref['auc'])
        obj[k]={'auc':auc,'auc_minus_base':dac}
        d2=v0[tr,None]-v0[None,ca]
        obj[k]['exploratory_auc_vs_cal']=float(np.mean((d2>0)+.5*(d2==0)))
        result=dict(mode=m,score=k,auc=auc[0],low=auc[1],high=auc[2],diff_vs_base=dac[0],diff_low=dac[1],diff_high=dac[2])
        for a in (0.01,0.05):
            threshold=np.sort(v0[ca])[::-1][int(a*len(ca))]
            point=dict(tpr=float((v0[tr]>threshold).mean()),observed_fpr=float((v0[te]>threshold).mean()),cal_fpr=float((v0[ca]>threshold).mean()),threshold_strict_gt=float(threshold))
            for z0,v1 in point.items():near(v1,ref[str(a)][z0])
            obj[k][str(a)]=point
            result['true_positive_'+str(a)]=round(point['tpr']*len(tr))
            result['false_positive_'+str(a)]=round(point['observed_fpr']*len(te))
        det.append(result)
save('calibration.csv',det)
# Exploratory model-free check on the same 200 vs 100 allocation.
# Five stratified folds, no model outputs. Compare only within each test fold.
feat=[]
for d in split:
    onehot=np.eye(4)
    feat.append(np.r_[np.ravel(d['nodes']),onehot[d['order']].ravel(),
        onehot[d['shown']].ravel(),onehot['ABCD'.index(d['gold'])]])
feat=np.array(feat); rng=np.random.default_rng(17)
groups=list(zip(np.array_split(rng.permutation(tr),5),np.array_split(rng.permutation(te),5)))
aucs=[]
for left,right in groups:
    va=np.r_[left,right]; fit=np.setdiff1d(np.r_[tr,te],va)
    y=np.isin(fit,tr)*1.
    X=(feat-feat[fit].mean(0))/np.maximum(feat[fit].std(0),1e-6)
    mat=X[fit]
    weights=np.linalg.solve(mat.T@mat+len(fit)*np.eye(mat.shape[1]),mat.T@(y-y.mean()))
    d=(X[left]@weights)[:,None]-(X[right]@weights)[None,:]
    aucs.append(float(((d>0)+.5*(d==0)).mean()))
S['exploratory_ridge_input_only']={'auc_by_fold':aucs,'mean':float(np.mean(aucs))}
print('Input-only ridge, mean within-fold AUC:',np.mean(aucs))
if 'wp6_archived_sensitivity.csv' in z.namelist(): S['archived_wp6_totals']=[r for r in table(z,'wp6_archived_sensitivity.csv') if r['axis']=='total']
(out/'summary.json').write_text(json.dumps(S,ensure_ascii=False,indent=2))
print('Checked',len(rows),'windows,',len(gens),'generations,',len(vs),'videos,',len(split)*4,'synthetic evaluations.')
for k,v0 in S['benchmark']['total'].items():print(k,np.round(v0,5))
print('Early minus late, full order net of pixels:',S['benchmark']['early_minus_late']['exact_gap'])
for m,d in S['synthetic'].items():print(m,'AUC',np.round(d['nat_logp']['auc'],4),'AUC difference',np.round(d['nat_logp']['auc_minus_base'],4),'gain difference',np.round(d['gain_difference'],4))
