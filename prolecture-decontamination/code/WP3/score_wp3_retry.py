"""Reproduce the ProLecture WP3 retry analysis with no inference.
Usage: python score_wp3_retry.py INPUT_DIR OUTPUT_DIR
Requires pandas and numpy. INPUT_DIR contains retry_128.csv, WP3_Qwen35_audit_44.csv,
qwen35_all_videos.csv, qwen35_all_windows.csv and qwen3vl_all_windows.csv.
The audit table contains the 18 complete permutations manually transcribed from
the original terminal output and the reference labels from the WP3 trials.
The 128-token rule is exploratory. Invalid answers receive zero in both metrics.
"""
import re, sys
from pathlib import Path
from itertools import combinations
import numpy as np
import pandas as pd

def permutation(order):
    return sorted(order)==list('ABCD')

def extract(text):
    # A mere enumeration of available candidates is not a proposed order.
    labels=re.findall(r'(?im)^[ \t]*(?:\d+\.|-)[ \t]*\**Candidate ([A-D])\b',text)
    numbered=re.findall(r'(?im)^[ \t]*([1-4])\.[ \t]*\**Candidate ([A-D])\b',text)
    order=''.join(c for _,c in numbered).upper()
    if ([n for n,_ in numbered]==list('1234') and permutation(order)
        and re.search(r'chronological order',text,re.I)):
        return ''.join(labels),order
    return ''.join(labels),''

def load(file):
    return pd.read_csv(src/file,keep_default_na=False).set_index('key',verify_integrity=True)

def validate(ok,why):
    if not ok: raise ValueError(why)

def pair_count(p,gold):
    return sum(p.index(x)<p.index(y) for x,y in combinations(gold,2)) if p else 0

def compare(scope,df):
    v=df.groupby('video').mean(numeric_only=True)
    for m in ['rank','exact']:
        x,y=v['qwen3vl_'+m],v['qwen35_'+m]
        diff=y-x
        boot=np.random.default_rng(17).choice(diff.to_numpy(),(10000,len(v))).mean(axis=1)
        low,high=np.quantile(boot,[.025,.975])
        stats.append(dict(protocol=scope,metric=m,lectures=len(v),windows=len(df),
            valid=int(df['qwen35_valid'].sum()),qwen3vl=x.mean(),qwen35=y.mean(),
            pixel=v['pixel_'+m].mean(),difference=diff.mean(),ci_low=low,ci_high=high,
            earlier=v.loc[v.later==0,'qwen35_'+m].mean(),later=v.loc[v.later==1,'qwen35_'+m].mean()))

if __name__=='__main__':
    src=Path(sys.argv[1])
    out=Path(sys.argv[2])
    videos=pd.read_csv(src/'qwen35_all_videos.csv').set_index('video',verify_integrity=True)
    a=load('qwen3vl_all_windows.csv')
    b=load('qwen35_all_windows.csv')
    b=b[b.video.isin(videos.index[videos.scope=='benchmark'])].copy()
    a=a.loc[b.index]
    validate(len(b)==210 and b.video.nunique()==34 and a.video.equals(b.video) and a.valid_rank.eq(1).all(),'Sample mismatch')
    validate(a.pixel.equals(b.pixel) and a.pixel_exact.equals(b.pixel_exact),'Pixel baseline mismatch')
    audit=load('WP3_Qwen35_audit_44.csv')
    retry=load('retry_128.csv')
    validate(len(audit)==44 and set(audit.index)==set(b.index[b.valid_rank==0]),'Audit mismatch')
    validate(len(retry)==24 and set(retry.index)==set(audit.index[audit.status=='capped_no_order']),'Retry keys mismatch')
    validate(retry.limit.eq(128).all() and retry.output_tokens.eq(128).all() and retry.capped.all(),'Unexpected limit or completion status')
    validate(retry.parsed.eq('').all(),'Unexpected original parser output')
    validate(all(t and s.startswith(t) for s,t in zip(retry.raw,retry.raw_24)) and retry.prefix_match.all(),'Text prefix mismatch')
    review=retry.copy()
    review['list_labels'],review['numbered_order']=zip(*(extract(t) for t in review.raw))
    review['gold']=audit.gold
    review['exact_exploratory']=(review.numbered_order==review.gold).astype(int)
    review['pairs_exploratory']=[pair_count(p,g) for p,g in zip(review.numbered_order,review.gold)]
    review['row_in_retry']=np.arange(1,25)
    stats=[]
    table=pd.DataFrame(dict(video=b.video, later=b.video.map(videos.group).eq('later').astype(int),
        qwen3vl_rank=a['rank'],qwen3vl_exact=a.exact,pixel_rank=b.pixel,pixel_exact=b.pixel_exact,
        qwen35_rank=b['rank'],qwen35_exact=b.exact,qwen35_valid=b.valid_rank))
    compare('strict_24',table)
    for protocol,orders in [('candidate_lists_24',audit.parsed_order),('selective_retry_128',review.numbered_order)]:
        for key,p in orders.items():
            if not p: continue
            gold=audit.at[key,'gold']
            validate(permutation(p) and permutation(gold) and table.at[key,'qwen35_valid']==0,key)
            table.loc[key,['qwen35_rank','qwen35_exact','qwen35_valid']]=[pair_count(p,gold)/6,int(p==gold),1]
        compare(protocol,table)
        compare(protocol+'_common_valid',table[table.qwen35_valid==1])
    out.mkdir(exist_ok=True,parents=True)
    review.to_csv(out/'WP3_retry_review.csv',encoding='utf-8-sig')
    s=pd.DataFrame(stats)
    s.to_csv(out/'WP3_retry_metrics.csv',index=False)
    print(s.round(5).to_string(index=False))
