"""Fresh animation sequences for testing controlled exposure, no copyrighted assets."""
import random,itertools
import numpy as np
from PIL import Image,ImageDraw
COLORS=['red','green','blue','yellow']
PAL=['#ff5555','#33dd88','#549aff','#ffd344']
def split(n=400):
    assert n%16==0
    data=[]
    for i in range(n):
        rng=random.Random('pl_v1_scene_'+str(i))
        points=[(x*20+16,y*22+14) for x in range(12) for y in range(6)]
        nodes=sorted(rng.sample(points,8))
        order=list(range(4));rng.shuffle(order)
        shown=list(range(4));rng.shuffle(shown)
        data.append(dict(id=i,nodes=nodes,order=order,shown=shown,gold='ABCD'[shown.index(order[0])]))
    # Separate split RNG.
    # Split by shuffled IDs independent of scene properties.
    ids=list(range(n));random.Random(17031).shuffle(ids)
    for k,i in enumerate(ids):
        data[i]['split']='train' if k<n//2 else ('cal' if k<3*n//4 else 'test')
    return data
def frames(r):
    nodes=[tuple(pt) for pt in r['nodes']]
    out=[]
    for j in range(7):
        a=Image.new('RGB',(256,160),'#111520')
        d=ImageDraw.Draw(a)
        d.line(nodes,fill='#959db2',width=2)
        for k,(x,y) in enumerate(nodes):
            c='#eeeeee'
            if j<3 and k==j:c='#ea78ee'
            if j>=3 and k==j+1:c=PAL[j-3]
            rad=9 if c!='#eeeeee' else 5
            d.ellipse((x-rad,y-rad,x+rad,y+rad),fill=c)
        out.append(np.asarray(a))
    return np.array(out)
def auc(p,n):
    x=np.asarray(p)[:,None]-np.asarray(n)[None,:]
    return float((x>0).mean()+.5*(x==0).mean())
def evaluate(records,key):
    get=lambda s:np.array([r[key] for r in records if r['split']==s])
    pos,cal,neg=map(get,['train','cal','test'])
    out={'auc':auc(pos,neg),'n_seen':len(pos),'n_cal':len(cal),'n_unseen':len(neg)}
    for f in [.01,.05]:
        k=int(f*len(cal))
        threshold=float(np.sort(cal)[::-1][k])
        out[str(f)]={'threshold_strict_gt':threshold,'cal_fpr':float((cal>threshold).mean()),
          'observed_fpr':float((neg>threshold).mean()),'tpr':float((pos>threshold).mean())}
    return out
def toy():
    # Evaluate a small supervised image classifier as a pipeline positive control only.
    dataset=split()
    def features(r):
        a=frames(r)[:3].astype(float)
        return a.reshape(3,10,16,16,16,3).mean((2,4)).ravel()/255
    x=np.stack([features(r) for r in dataset])
    train=np.array([r['split']=='train' for r in dataset])
    y=np.array([r['order'][0] for r in dataset])
    mean=x[train].mean(axis=0)
    x=x-mean
    z=x[train]
    weights=np.linalg.solve(z@z.T+np.eye(len(z))*2,np.eye(4)[y[train]]-.25)
    for k,X in [('nat',x),('rev',(x+mean).reshape(len(x),3,-1)[:,::-1].reshape(x.shape)-mean)]:
        vals=X@z.T@weights
        prob=np.exp(vals-vals.max(axis=1,keepdims=True));prob/=prob.sum(axis=1,keepdims=True)
        for r,q in zip(dataset,prob):
            r[k]=float(np.log(q[r['order'][0]]))
            r[k+'_correct']=int(q.argmax()==r['order'][0])
    for r in dataset:
        r['delta']=r['nat']-r['rev']
        r['blind']=sum(pt[1] for pt in r['nodes'])/8
    return dataset,{**{k:evaluate(dataset,k) for k in ['nat','delta','blind']},
          'accuracy':{s:float(np.mean([r['nat_correct'] for r in dataset if r['split']==s])) for s in ['train','test','cal']}}
if __name__=='__main__':
    import json
    a,b=toy()
    print(json.dumps(b,indent=2))
    open('toy.json','w').write(json.dumps(dict(metrics=b,data=a)))
