import csv,json,hashlib,collections,runpy,sys
from pathlib import Path
import numpy as np
from itertools import permutations
def read(p):
 return list(csv.DictReader(open(p,encoding='utf-8-sig')))
def save(p,rows):
 with open(p,'w',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader();w.writerows(rows)
s=read('videos.csv')
row=next(r for r in s if r['youtube_id']=='l6DKRf-fAAM')
v=Path(sys.argv[1]) if len(sys.argv)>1 else Path('entropy_original.mp4')
assert v.stat().st_size==int(row['bytes'])
p=runpy.run_path(str(Path(__file__).with_name('temporal.py')))
data=p['extract']('ffmpeg',v,row,Path('cache'))
print(len(data['rejected']))
out=[]
for d in data['accepted']:
 a=np.load(Path('cache/frames')/d['video']/d['file'])['frames']
 gold=d['gold'];pred=d['pixel']
 assert p['sha'](a.tobytes())==d['rgb_sha256']
 out.append(dict(start=d['start'],gold=gold,pred=pred,nearest=d['nearest'],first=int(gold[0]==d['nearest']),rank=p['pair'](pred,gold),exact=int(pred==gold),**{k:d[k] for k in ['min_mae','indices','rgb_sha256']}))
save('pixel.csv',out)
print(v,p['digest'](v),len(out),[np.mean([r[k] for r in out]) for k in ['rank','exact','first']])
print([(q['start'],q['gold'],q['pred']) for q in out])
