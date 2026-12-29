"""Run after grading the CSV files. Missing labels stay pending."""
from pathlib import Path
from collections import Counter,defaultdict
import csv,json,sys
D=Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).parent
def read(mode):
    p=D/(mode+'_review.csv')
    if not p.exists():return []
    with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def val(r,k,allowed='0 1'):
    x=r[k].strip()
    if x and x not in allowed.split(): raise ValueError(f'Bad label {x!r} in {k}')
    return x
def check(ok):
    if not ok: raise ValueError('Missing or duplicated rows')
result={}
pl=read('prolecture')
if pl:
    groups=defaultdict(list)
    for r in pl:groups[r['id']].append(r)
    check(len(pl)==309 and len(groups)==289)
    for subset,n in [('primary',243),('blind_baseline',46)]:
        c=Counter();c['n']=0
        for g in groups.values():
            if g[0]['subset']!=subset:continue
            check(len(g)==len({r['window'] for r in g})==int(g[0]['required']))
            c['n']+=1
            marks=[val(r,'title_correct') for r in g]
            if '' in marks:c['pending']+=1;continue
            hit=int(all(x=='1' for x in marks)); c['graded']+=1;c['title_correct']+=hit
            for k in ('Q_prelim','S_prelim'):
                base=int(all(int(r[k]) for r in g))
                c[k+'_correct_on_graded']+=base
                c[k+'_to_title_'+str(base)+str(hit)]+=1
        check(c['n']==n)
        result[subset]={**c,'accuracy_on_graded':c['title_correct']/c['graded'] if c['graded'] else None}
L=read('long')
if L:
    check(len(L)==len({r['clean_trial_id'] for r in L})==32)
    per={}
    for a in L:
        x=val(a,'title_matches','clean edited neither unclear')
        if a['id'] in per and per[a['id']]!=x:raise ValueError('Inconsistent grades for '+a['id'])
        per[a['id']]=x
    check(len(per)==25)
    result['long_unique']=dict(Counter(x or 'pending' for x in per.values()))
P=read('pilot')
if P:
    check(len(P)==len({r['task_id'] for r in P})==8)
    for design in ['changed','invariant']:
        c=Counter()
        for a in P:
            if a['design']!=design:continue
            c['n']+=1
            q,s=[val(a,k+'_correct') for k in ('control','variant')]
            if not q or not s:c['pending']+=1;continue
            c['pair_'+q+s]+=1
            if q=='1':
                c['control_passed']+=1
                c['variant_passed_after_control']+=int(s)
                if design=='changed' and s=='0':
                    repeat=val(a,'variant_repeats_control')
                    c['repeated_old_target' if repeat=='1' else 'other_failure' if repeat=='0' else 'repeat_pending']+=1
        result['pilot_'+design]=dict(c)
if not result:raise SystemExit('No *_review.csv found')
print(json.dumps(result,ensure_ascii=False,indent=2))
