"""Recompute paired ProLecture comparisons. Requires pandas and NumPy.
Usage: python compare_prolecture.py INPUT_DIR [OUTPUT_DIR]
INPUT_DIR contains qwen{3vl,35}_all{.json,_windows.csv,_videos.csv}
and WP2_Qwen35_review.csv. Labels are editable. This script does not judge text.
Q/T/S_correct are Qwen3.5 labels. Q/T/S_old are archived Qwen3-VL labels.
All rate estimates and intervals use fractions. Log probability and entropy use nats.
"""
import json, sys
from pathlib import Path
import numpy as np
import pandas as pd

base = Path(sys.argv[1]) if len(sys.argv)>1 else Path('.')
out = Path(sys.argv[2]) if len(sys.argv)>2 else base
out.mkdir(exist_ok=True,parents=True)
if not __debug__: raise RuntimeError('Run without -O to retain validation')
def load(model):
    stem = model+'_all'
    w=pd.read_csv(base/(stem+'_windows.csv')).set_index('key').sort_index()
    v=pd.read_csv(base/(stem+'_videos.csv')).set_index('video').sort_index()
    j=json.loads((base/(stem+'.json')).read_text())
    assert len(v)==38 and len(w)==237 and v.index.is_unique and w.index.is_unique
    assert not v.isna().any().any() and not w.isna().any().any()
    assert w.groupby('video').size().equals(v.n)
    cols=list(w.columns.drop('video'))
    np.testing.assert_allclose(w.groupby('video')[cols].mean(),v[cols],atol=1e-10)
    np.testing.assert_allclose(w.gain,w['rank']-w.alone,atol=1e-10)
    for k in ('rank','alone','first'):
        assert w.loc[w['valid_'+k]==0,k].eq(0).all()
    for key,stats in j.items():
        g=v[v.scope.eq(key)] if key in ['benchmark','extra'] else v[v.scope.eq('benchmark') & v.group.eq(key)]
        assert len(g)==stats['videos'] and g.n.sum()==stats['windows']
        np.testing.assert_allclose(g[cols].mean(),[stats[c] for c in cols],atol=1e-10)
    v['order_effect']=v.natural-v.reverse
    v['rank_minus_pixel']=v['rank']-v.pixel
    v['exact_minus_pixel']=v.exact-v.pixel_exact
    return w,v
a,A=load('qwen3vl')
b,B=load('qwen35')
pd.testing.assert_frame_equal(A[['scope','group','n']],B[['scope','group','n']])
pd.testing.assert_frame_equal(a[['video','pixel','pixel_exact','nearest']],b[['video','pixel','pixel_exact','nearest']])
d=pd.read_csv(base/'WP2_Qwen35_review.csv')
assert len(d)==309 and not d.duplicated(['task_id','trigger_idx']).any()
g=d.groupby('task_id')
assert (g.size()==g.required_windows.first()).all()
for col in ('youtube_id','subset','question','Q_answer','T_answer','release_group','textonly_solved','publication_date'):
    assert g[col].nunique().eq(1).all()
assert d.release_group.eq(d.youtube_id.map(B.group)).all()
assert set(d.youtube_id)==set(B[B.scope=='benchmark'].index)
for m in 'QTS':
    for k in ['old','correct']:
        assert d[m+'_'+k].isin([0,1]).all()
t=g[['youtube_id','subset','release_group','textonly_solved','publication_date']].first()
for m in 'QTS':
    for k in ['old','correct']:
        t[m+'_'+k]=g[m+'_'+k].min()
    t[m+'_capped']=g[m+'_capped'].max()
    t[m+'_review']=g[m+'_review'].max()
    print(m,'capped',int(d[m+'_capped'].sum() if m=='S' else t[m+'_capped'].sum()))
assert len(t)==289 and (t.subset=='primary').sum()==243
t.to_csv(out/'WP2_paired_tasks.csv',encoding='utf-8-sig')
rows=[]
def compare(pop,metric,x,y,unit,ids=None):
    tab=pd.DataFrame({'x':np.asarray(x,float),'y':np.asarray(y,float),'n':1})
    if ids is not None:tab=tab.groupby(np.asarray(ids)).sum()
    n=len(tab)
    def value(z):return z[...,:2]/z[...,2,None]
    z=tab.to_numpy()
    u,v=value(z.sum(axis=0))
    low=high=np.nan
    if n>=10:
        idx=np.random.default_rng(17).integers(n,size=(10000,n))
        samples=value(z[idx].sum(axis=1))
        low,high=np.quantile(samples[:,1]-samples[:,0],[.025,.975])
    rows.append([pop,metric,n,unit,u,v,v-u,low,high])
for sub in ['primary','blind_baseline','earlier','later','text_yes','text_no','all_tasks']:
    z=t[t.subset=='primary']
    if sub=='all_tasks':z=t
    if sub=='blind_baseline':z=t[t.subset==sub]
    if sub in ['earlier','later']:z=z[z.release_group==sub]
    if sub.startswith('text_'):z=z[z.textonly_solved==(sub=='text_yes')]
    for mode in 'QTS':
        compare(sub,'WP2_'+mode,z[mode+'_old'],z[mode+'_correct'],len(z),z.youtube_id)
    for mode in 'TS':
        compare(sub,'WP2_'+mode+'-Q',z[mode+'_old']-z.Q_old,z[mode+'_correct']-z.Q_correct,len(z),z.youtube_id)
    if sub=='primary':
        for trial in ['old','correct']:
            for mode in 'TS':
                compare('within_'+trial,'WP2_'+mode+'-Q',z['Q_'+trial],z[mode+'_'+trial],len(z),z.youtube_id)
        for mode in 'QTS':
            on=z[mode+'_review'].eq(1)
            y=z[mode+'_correct']
            print(mode,'flagged',on.sum(),'range if changed',y[~on].sum(),y[~on].sum()+on.sum())
main=A.scope=='benchmark'
for sub,mask in [('benchmark',main),('earlier',main & (A.group=='earlier')),('later',main & (A.group=='later')),('extra',~main),('all_videos',A.n>0)]:
    for key in A.columns.drop(['n','scope','group']):
        compare(sub,key,A.loc[mask,key],B.loc[mask,key],A.loc[mask,'n'].sum())
    if sub=='benchmark':
        for name,f in [('old',A[mask]),('new',B[mask])]:
            for x,y in [('alone','rank'),('pixel','rank'),('pixel_exact','exact'),('reverse','natural')]:
                compare('within_'+name,y+'-'+x,f[x],f[y],f.n.sum())
            for key in ['logp_gap','entropy_gap']:
                compare('within_'+name,key,0*f[key],f[key],f.n.sum())
core=a.video.isin(A[main].index)
for name,valid in [('rank_valid',['valid_rank']),('both_valid',['valid_rank','valid_alone'])]:
    m=core & a[valid].eq(1).all(axis=1) & b[valid].eq(1).all(axis=1)
    x,y=[w[m].groupby('video').mean(numeric_only=True) for w in [a,b]]
    for key in (['rank','exact'] if len(valid)==1 else ['rank','alone','gain','pixel']):
        compare(name,key,x[key],y[key],m.sum())
    if len(valid)>1:
        compare('within_new_valid','rank-alone',y.alone,y['rank'],m.sum())
for name,w in [('old',a),('new',b)]:
    print(name,'valid main',w.loc[core,['valid_rank','valid_alone','valid_first']].sum().to_list())
    f=w[core].copy()
    f['neutral_gain']=f.gain+0.5*(f.valid_alone-f.valid_rank)
    f['neutral_rank']=f['rank']+0.5*(1-f.valid_rank)
    f=f.groupby('video').mean(numeric_only=True)
    if name=='old':old=f
    else:
        for key in ['neutral_rank','neutral_gain']:compare('impute_chance',key,old[key],f[key],core.sum())
# Shared Qwen3.5 release split. Keep the two strata separate in each draw.
# Only 3 late lectures. Treat these intervals as exploratory.
for model,f in [('old',A[main]),('new',B[main])]:
    for key in ['exact','pixel_exact','exact_minus_pixel','rank_minus_pixel','order_effect']:
        rng=np.random.default_rng(17)
        x=f.loc[f.group=='later',key].to_numpy()
        y=f.loc[f.group=='earlier',key].to_numpy()
        delta=rng.choice(y,(10000,len(y))).mean(1)-rng.choice(x,(10000,len(x))).mean(1)
        lo,hi=np.quantile(delta,[.025,.975])
        rows.append(['early_minus_late_'+model,key,len(f),f.n.sum(),x.mean(),y.mean(),y.mean()-x.mean(),lo,hi])
res=pd.DataFrame(rows,columns=['population','metric','lectures','tasks_or_windows','left','right','right_minus_left','ci_low','ci_high'])
res.to_csv(out/'ProLecture_paired_metrics.csv',index=False)
print('Verified. In within_* rows the left/right columns refer to the second/first term in the metric (or zero and the gap). In early_minus_late_* rows left is late and right is early.')
