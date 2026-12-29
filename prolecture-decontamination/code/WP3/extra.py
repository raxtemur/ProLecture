from pathlib import Path
import runpy,sys
import numpy as np
from itertools import combinations
p=runpy.run_path(str(Path(__file__).with_name('temporal.py')))
v=Path(sys.argv[1]) if len(sys.argv)>1 else Path('entropy_original.mp4')
assert p['digest'](v)=='9763e5b14d6ae02052017052db4237bf04a0089d9253ad83194bfdd58e03799d'
p['extract'].__globals__['N']=32
p['extract'].__globals__['perms']=lambda vid:sum((p['perms']('additional'+str(i)) for i in range(4)),[])
q=p['extract']('ffmpeg',v,dict(youtube_id='entropy_additional',local_duration_s='1939.19'),Path('cache'))
import csv
starts=[float(r['start']) for r in csv.DictReader(open('pixel.csv',encoding='utf-8-sig'))]
out=[]
for d in q['accepted']:
 if min(abs(t-d['start']) for t in starts)<10:continue
 if any(abs(d['start']-r['start'])<10 for r in out):continue
 gold=d['gold'];pred=d['pixel']
 out.append(dict(start=d['start'],gold=gold,pred=pred,nearest=d['nearest'],first=int(gold[0]==d['nearest']),rank=p['pair'](pred,gold),exact=int(pred==gold),**{k:d[k] for k in ['min_mae','indices','rgb_sha256']}))
p['csvout'](Path('pixel_more.csv'),out)
print('extra',len(q['accepted']),len(q['rejected']),len(out),[sum(r[k] for r in out) for k in ['rank','exact','first']])
