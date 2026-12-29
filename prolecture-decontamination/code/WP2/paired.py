"""Recalculate the three paired task scores and video-level bootstrap from graded windows."""
import csv,random,collections,json
from pathlib import Path
with Path('private/grades').joinpath('prolecture_review.csv').open(encoding='utf-8-sig',newline='') as f:
    rows=list(csv.DictReader(f))
groups=collections.defaultdict(list)
for a in rows:
    if a['subset']=='primary':groups[a['id']].append(a)
if len(groups)!=243:raise ValueError('Missing tasks')
T=[]
with Path('private/grades').joinpath('tasks_QTS.csv').open(encoding='utf-8-sig',newline='') as f:
    video_id={a['task_id']:a['youtube_id'] for a in csv.DictReader(f)}
for t,g in groups.items():
    if len(g)!=len(set(a['window'] for a in g)) or len(g)!=int(g[0]['required']):raise ValueError(t)
    keys=['Q_prelim','title_correct','S_prelim']
    if not all(a[k] in ('0','1') for k in keys for a in g):raise ValueError('Missing grade: '+t)
    T.append((video_id[t],*[int(all(a[k]=='1' for a in g)) for k in keys]))
videos=sorted(set(a[0] for a in T))
assert len(videos)==34
print('n, Q, title, S',len(T),*[sum(a[k] for a in T) for k in (1,2,3)])
for name,k in [('title',2),('subtitles',3)]:
    clusters=[(sum(a[k]-a[1] for a in T if a[0]==v),sum(a[0]==v for a in T)) for v in videos]
    rng=random.Random(17)
    vals=[]
    for _ in range(10000):
        sample=rng.choices(clusters,k=len(videos))
        vals.append(100*sum(x for x,n in sample)/sum(n for x,n in sample))
    vals.sort()
    print(name,'vs Q in pp',round(100*sum(x for x,n in clusters)/len(T),2),'95% percentile interval',round(vals[249],2),round(vals[9749],2))
    print('Q, paired condition',collections.Counter((a[1],a[k]) for a in T))
