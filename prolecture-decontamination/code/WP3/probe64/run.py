#!/usr/bin/env python3
import argparse,fcntl,importlib.metadata as md,json,os,shutil,sys,time,traceback
from pathlib import Path
from common import ROOT,PROJECT,read,save,sha,digest,safe_video,relative_question,FrameCache
from report import report
VERSION='qwen3vl-spectra-probe64-1.0'

def package_versions():
 result={}
 for n in ['torch','torchvision','transformers','qwen-vl-utils','accelerate','numpy','Pillow','huggingface-hub']:
  try:result[n]=md.version(n)
  except md.PackageNotFoundError:result[n]=None
 return result

def main():
 ap=argparse.ArgumentParser();ap.add_argument('--stage',choices=['plan','run','report'],default='run')
 ap.add_argument('--bench',type=Path,default=PROJECT/'long_bench_av_v1')
 ap.add_argument('--output',type=Path,default=Path('runs/WP3/probe64'))
 ap.add_argument('--model',type=Path,default=Path(os.environ.get('QWEN_MODEL','models/Qwen3-VL-8B-Instruct')),help='Local checkpoint directory')
 ap.add_argument('--revision',help='Expected snapshot directory name')
 ap.add_argument('--limit',type=int,help='Execution-only limit; repeat without it to complete the same plan')
 args=ap.parse_args();out=args.output.resolve();bench=args.bench.resolve()
 args.model=str(args.model.expanduser().resolve())
 if args.revision and Path(args.model).name!=args.revision:
  ap.error('Checkpoint directory differs from --revision')
 if out==bench or out.is_relative_to(bench):raise ValueError('Output must be outside benchmark')
 out.mkdir(parents=True,exist_ok=True)
 with (out/'.run.lock').open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  if args.stage=='report':report(out);return
  conditions=read(ROOT.parents[2]/'private/long/conditions64.json')
  source=read(ROOT/'SPECTRA_SOURCE.json')
  for name,h in source['files'].items():
   if sha(ROOT.parents[2]/'private/vendor'/name)!=h:raise ValueError('Vendored SPECTRA code changed: '+name)
  code_files=sorted(p for p in ROOT.rglob('*.py') if '__pycache__' not in p.parts)
  model_config=dict(checkpoint_path=args.model,device='cuda:0',inference=dict(window_mode='prefix',fps=.5,keep_history=False,
      max_context_tokens=None,max_new_tokens=128,temperature=0,torch_dtype='bfloat16',attn_implementation='sdpa',
      frame_min_tokens=16,frame_max_tokens=512,max_visual_tokens=16384,oom_retries=0,
      system_prompt='Observe the supplied mathematics video. A question about a specific part of the observed video will follow. Answer using the supplied video. Keep the answer brief.'))
  p=dict(version=VERSION,model=args.model,requested_revision=args.revision,modality='video_only',audio=False,
      backend='SPECTRA Qwen3VLOfflineModel / reset, ingest_chunk, one respond per condition',
      comparison='MiniCPM AV vs Qwen video-only; not a controlled modality or streaming/offline comparison',
      timestamp_policy='original interval translated to relative frame-list timeline; first sampled frame is time zero; frame rounding <=60ms',
      model_config=model_config,conditions=conditions,conditions_sha256=sha(ROOT.parents[2]/'private/long/conditions64.json'),
      code_hashes={str(f.relative_to(ROOT)):sha(f) for f in code_files},spectra_source=source)
  p['protocol_sha256']=digest(p)
  if (out/'protocol.json').exists() and read(out/'protocol.json')!=p:raise ValueError('Protocol changed; choose new output directory')
  save(out/'protocol.json',p)
  for f in code_files:
   dest=out/'code'/f.relative_to(ROOT);dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,dest)
  shutil.copyfile(ROOT.parents[2]/'private/long/conditions64.json',out/'code/conditions64.json')
  shutil.copyfile(ROOT/'SPECTRA_SOURCE.json',out/'code/SPECTRA_SOURCE.json')
  for folder in ['responses','errors']:(out/folder).mkdir(exist_ok=True)
  print('PLAN: 64 conditions; 7 events; 0.5 FPS; video_only; full supplied window; one answer per condition.',flush=True)
  if args.stage=='plan':return
  for binary in ['ffmpeg','ffprobe']:
   if shutil.which(binary) is None:raise RuntimeError('Missing '+binary)
  print('Checking source videos...',flush=True)
  for path,h in sorted({(t['video_path'],t['video_sha256']) for t in conditions}):
   if sha(safe_video(bench,path))!=h:raise ValueError('Video SHA256 mismatch: '+path)
  todo=[]
  for t in conditions:
   f=out/'responses'/(t['trial_id']+'.json')
   if f.exists():
    r=read(f)
    if r['protocol_sha256']!=p['protocol_sha256'] or r['trial_id']!=t['trial_id']:raise ValueError('Stored response mismatch')
   else:todo.append(t)
  if not todo:report(out);return
  if args.limit is not None:
   if args.limit<1:raise ValueError('--limit must be positive')
   todo=todo[:args.limit]
  import torch
  if not torch.cuda.is_available():raise RuntimeError('CUDA not available in selected environment')
  from transformers import Qwen3VLForConditionalGeneration
  old=read(out/'runtime.json') if (out/'runtime.json').exists() else None
  versions=package_versions()
  if old and old['packages']!=versions:raise ValueError('Environment versions changed; use a new output directory')
  snapshot=args.model
  print('Using local checkpoint',snapshot,flush=True)
  runtime=dict(packages=versions,python=sys.version,executable=sys.executable,resolved_revision=Path(snapshot).name,
      snapshot_path=snapshot,model_config_sha256=sha(Path(snapshot)/'config.json'),gpu=torch.cuda.get_device_name(0),
      cuda_visible_devices=os.getenv('CUDA_VISIBLE_DEVICES'),audio=False,source_protocol_sha256=p['protocol_sha256'])
  if old and old['model_config_sha256']!=runtime['model_config_sha256']:raise ValueError('Model snapshot changed')
  save(out/'runtime.json',runtime)
  sys.path.insert(0,str(ROOT.parents[2]/'private/vendor'))
  from adapter import MeasuredQwen
  cfg=dict(model_config,checkpoint_path=snapshot)
  print('Loading SPECTRA Qwen3-VL once...',flush=True)
  model=MeasuredQwen.from_config(cfg)
  cache=FrameCache(bench,conditions)
  # Keep decode groups together. The first call is a short Taylor forward item.
  order={'taylor/taylor_answer':0,'entropy/mean':1}
  todo.sort(key=lambda t:(order.get(t['event_key'],2),t['event_key'],t['variant'],t['delay_seconds'],t['wording'],t['mode']!='forward'))
  for i,t in enumerate(todo,1):
   try:
    print(f"[{i}/{len(todo)}] {t['event_key']} {t['variant']} {t['mode']} d={t['delay_seconds']:g} q{t['wording']}",flush=True)
    sampled=cache.get(t);pts=[x for x,_ in sampled];frames=[f for _,f in sampled]
    query=relative_question(t,pts[0]);torch.manual_seed(t['seed']);torch.cuda.manual_seed_all(t['seed'])
    answer,trace=model.answer(frames,query)
    trace.update(actual_frame_timestamps=pts,frames_sent=len(frames),frame_times_match_reference=True,
        clip_time_zero_original_seconds=pts[0],source_interval=[t['media_start_seconds'],t['media_end_seconds']],
        pixel_sha256=digest([__import__('hashlib').sha256(f.tobytes()).hexdigest() for f in frames]))
    save(out/'responses'/(t['trial_id']+'.json'),dict(trial_id=t['trial_id'],protocol_sha256=p['protocol_sha256'],response=answer,model_query=query,trace=trace))
    (out/'errors'/(t['trial_id']+'.json')).unlink(missing_ok=True)
    print('ANSWER:',answer[:700],flush=True)
   except KeyboardInterrupt:
    report(out);raise
   except Exception as exc:
    save(out/'errors'/(t['trial_id']+'.json'),dict(error_type=type(exc).__name__,message=str(exc),traceback=traceback.format_exc()))
    report(out);raise
  report(out)

if __name__=='__main__':
 try:main()
 except KeyboardInterrupt:print('Interrupted. Repeat the same launch command to resume.',file=sys.stderr);sys.exit(130)
 except Exception as e:print(f'STOPPED: {type(e).__name__}: {e}',file=sys.stderr);sys.exit(1)
