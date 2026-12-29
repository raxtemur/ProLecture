def stats(values,correct):
    a=np.asarray(values,dtype=float)
    a=a-a.max()
    prob=np.exp(a)/np.exp(a).sum()
    lp=a-np.log(np.exp(a).sum())
    return dict(logp=float(lp['ABCD'.index(correct)]),hit=int('ABCD'[int(a.argmax())]==correct),
        entropy=float(-np.dot(prob,lp)),probs=prob.tolist())
def measure(a,letter):
    obj={}
    for mode,img in [('nat',a),('rev',a[[2,1,0,3,4,5,6]])]:
        x,_=t.encode(proc,img,'first')
        with torch.no_grad():
            logit=model(**x.to('cuda:0'),use_cache=False,logits_to_keep=1).logits[0,-1].float()
            raw=logit[tokens]
            mass=float(torch.logsumexp(raw,0)-torch.logsumexp(logit,0))
            sc=stats(raw.tolist(),letter)
            sc['logmass']=mass
            obj.update({mode+'_'+k:v for k,v in sc.items()})
    obj['delta']=obj['nat_logp']-obj['rev_logp']
    obj['delta_H']=obj['rev_entropy']-obj['nat_entropy']
    return obj
def real(out,cache):
    # No training-membership labels on benchmark data.
    run=read(cache/'run.json')
    if run['package_sha256']!=t.digest(out/'wp3_temporal.zip') or run['model']!=str(t.MODEL.resolve()):
        raise RuntimeError('Check original WP3 package/model.')
    selections=read(cache/'selection.json')
    trials=[q for batch in selections.values() for q in batch['accepted']]
    outdir=out/'wp4_cache'
    outdir.mkdir(exist_ok=True)
    records=[]
    for i,q in enumerate(trials):
        key=q['key']; dest=outdir/(key+'.json')
        if not dest.exists():
            with np.load(cache/'frames'/q['video']/q['file'],allow_pickle=False) as data:
                a=data['frames']
            if t.sha(a.tobytes())!=q['rgb_sha256']:raise RuntimeError('Damaged frame cache')
            t.dump(dest,dict(key=key,video=q['video'],sha=q['rgb_sha256'],gold=q['gold'][0],
                pixel=int(q['gold'][0]==q['nearest']),**measure(a,q['gold'][0])))
        record=read(dest)
        assert record['sha']==q['rgb_sha256'] and record['gold']==q['gold'][0]
        records.append(record)
        if i%24==0:print('WP4',i+1,len(trials),flush=True)
    if not records: raise RuntimeError('No valid windows')
    t.csvout(out/'wp4_windows.csv',records)
    videos=[]
    with zipfile.ZipFile(out/'wp3_temporal.zip') as z:
        import csv
        roster=list(csv.DictReader(io.StringIO(z.read('videos.csv').decode('utf-8-sig'))))
    for row in roster:
        vs=[u for u in records if u['video']==row['youtube_id']]
        if not vs:continue
        metrics={k:t.mean([u[k] for u in vs]) for k in ('pixel','nat_hit','rev_hit','nat_logp','rev_logp','nat_logmass','rev_logmass','delta','delta_H')}
        videos.append(dict(video=row['youtube_id'],n=len(vs),scope=row['scope'],group=row['group'],**metrics))
    t.csvout(out/'wp4_videos.csv',videos)
    summary={}
    ordered=[r for r in videos if r['scope']=='benchmark']
    for group in ['all_benchmark','earlier','later','boundary','all_files']:
        vs=videos if group=='all_files' else [u for u in ordered if group=='all_benchmark' or u['group']==group]
        if vs:
            summary[group]=dict(videos=len(vs),**{k:t.mean([u[k] for u in vs]) for k in metrics})
    primary=[r for r in videos if r['scope']=='benchmark']
    if primary:
        for key in ('nat_hit','rev_hit','pixel','delta','delta_H'):
            values=np.array([v[key] for v in primary])
            dist=np.random.default_rng(17).choice(values,(10000,len(values))).mean(axis=1)
            summary.setdefault('video_bootstrap_95',{})[key]=np.percentile(dist,[2.5,97.5]).tolist()
        gaps=np.array([v['nat_hit']-v['pixel'] for v in primary])
        summary['estimated_gain_over_nearest']=float(gaps.mean())
        summary['video_bootstrap_95']['gain_over_nearest']=np.percentile(np.random.default_rng(17).choice(gaps,(10000,len(gaps))).mean(axis=1),[2.5,97.5]).tolist()
    t.dump(out/'wp4.json',summary)
    print('WP4 first-frame diagnostics:',summary.get('all_benchmark',{}),flush=True)
