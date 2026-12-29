"""Recompute descriptive WP3.5 & WP6 sensitivity from frozen outputs."""
import csv,collections,hashlib
from pathlib import Path
def read(p):return list(csv.DictReader(open(p,encoding='utf-8-sig')))
def save(p,rows):
 with open(p,'w',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader();w.writerows(rows)
s=read('videos.csv')
group={r['youtube_id']:r['group'] for r in s}
group2={r['nika_family']:r['group'] for r in s if r['nika_family']}
pairs=read('qwen_wp2_paired_results.csv')
rev={r['trial_id']:r for r in read('comparison64.csv')}
import zipfile,json
z=zipfile.ZipFile('responses.zip')
seen=set()
audit=[]
for r in pairs:
 for condition in ['clean','edited']:
  uid=r[condition+'_trial_id']; x=rev[uid]
  assert uid not in seen and x['event_key']==r['event_key'] and x['variant'].startswith(condition)
  seen.add(uid)
  assert x['response']==r[condition+'_qwen'] and x['qwen_label']==r[condition+'_qwen_label']
  raw=z.read('responses/'+uid+'.json')
  assert json.loads(raw)['response']==x['response']
  assert hashlib.sha256(raw).hexdigest()==x['response_sha256']
  assert x['question_model']==r['question_only_prompt']
 typ='edited' if r['edited_qwen_label']=='correct' else {
  '−log₂(p)':'clean','2 ± √(2² - (-1))':'clean','2 ± √2² - (-1)':'ambiguous'}[r['edited_qwen']]
 audit.append(dict(**r,group=group2[r['event_key'].split('/')[0]],answer_on_edit=typ,pass_both=int(typ=='edited' and r['clean_qwen_label']=='correct')))
assert len(seen)==64 and len(pairs)==32
save('pairs_review.csv',audit)
for key in ['group','mode','event_key','semantic_match_at_display_precision']:
 for a in sorted(set(r[key] for r in audit)):
  t=[r for r in audit if r[key]==a]
  print(a,len(t),sum(r['pass_both'] for r in t),collections.Counter(r['answer_on_edit'] for r in t))
t=[r for r in read('tasks_QTS.csv') if r['subset']=='primary']
assert len(set(r['task_id'] for r in t))==len(t)==243
out=[]
for k,g in [('primary',t),('remove_Q_or_T',[r for r in t if r['q']==r['title_hit']=='0']),('remove_flagged_text',[r for r in t if r['textonly_solved']=='False']),('complete_QTS',[r for r in t if r['q_limit']==r['title_limit']==r['sub_limit']=='0'])]:
 for axis in ['total','date','level','act']:
  bin=lambda r: {'total':'all','date':group[r['youtube_id']],'level':r['level'],'act':r['act']}[axis]
  for label in sorted(set(map(bin,g))):
   a=[r for r in g if bin(r)==label]
   by=collections.defaultdict(list)
   for r in a:by[r['youtube_id']].append(int(r['sub']))
   out.append(dict(set=k,axis=axis,label=label,n=len(a),videos=len(by),Q=sum(int(r['q']) for r in a),T=sum(int(r['title_hit']) for r in a),S=sum(int(r['sub']) for r in a),S_macro=sum(sum(l)/len(l) for l in by.values())/len(by)))
   if axis in ('total','date'):print(out[-1])
save('sensitivity.csv',out)
