import hashlib,json,re,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
PROJECT = Path('media')
def read(p):return json.loads(Path(p).read_text())
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,x):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(x,ensure_ascii=False,indent=2,allow_nan=False)+'\n');tmp.replace(p)
def safe_video(bench,relative):
 p=(bench/relative).resolve()
 if not p.is_relative_to(bench.resolve()):raise ValueError('Video path outside benchmark')
 return p

def relative_question(t,origin):
 # SPECTRA passes PIL frames as one video; Qwen timestamps start at frame 0.
 # Convert ONLY the explicit target interval. Keep the semantic wording intact.
 pattern=r'\[([0-9.]+), ([0-9.]+)\) seconds on the original video timeline'
 matches=list(re.finditer(pattern,t['question']))
 if len(matches)!=1:raise ValueError('Expected one original-timeline target interval')
 a,b=map(float,matches[0].groups())
 if a<origin or b<=a:raise ValueError('Invalid question interval relative to supplied frames')
 replacement=f'[{a-origin:.3f}, {b-origin:.3f}) seconds on the supplied clip timeline'
 return re.sub(pattern,replacement,t['question'])

class FrameCache:
 def __init__(self,bench,conditions):
  self.bench=bench;self.key=None;self.bounds={}
  for t in conditions:
   k=(t['video_path'],t['decode_origin_seconds'])
   self.bounds[k]=max(self.bounds.get(k,0),t['media_end_seconds'])
 def get(self,t):
  from PIL import Image
  k=(t['video_path'],t['decode_origin_seconds'])
  if k!=self.key:
   path=safe_video(self.bench,t['video_path']);origin=k[1];stop=self.bounds[k];duration=stop-origin
   info=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_streams','-of','json',str(path)]))['streams'][0]
   if abs(float(info.get('start_time',0)))>.05:raise ValueError('Nonzero stream origin')
   w,h=int(info['width']),int(info['height'])
   cmd=['ffmpeg','-nostdin','-hide_banner','-threads','1','-ss',f'{origin:.9f}','-i',str(path),'-t',f'{duration:.9f}',
        '-map','0:v:0','-an','-vf',f'trim=duration={duration:.9f},select=gte(t\\,selected_n/0.5),showinfo',
        '-vsync','0','-pix_fmt','rgb24','-f','rawvideo','pipe:1']
   result=subprocess.run(cmd,capture_output=True)
   if result.returncode:raise RuntimeError(result.stderr.decode(errors='replace')[-2500:])
   pts=[float(x)+origin for x in re.findall(r'\bn:\s*\d+\s+pts:\s*[-\d]+\s+pts_time:([\d.eE+\-]+)',result.stderr.decode(errors='replace'))]
   size=w*h*3
   if len(result.stdout)!=len(pts)*size:raise ValueError('Frame bytes/PTS mismatch')
   self.frames=[(p,Image.frombytes('RGB',(w,h),result.stdout[i*size:(i+1)*size])) for i,p in enumerate(pts)]
   self.key=k
  selected=[(p,f) for p,f in self.frames if t['media_start_seconds']<=p<t['media_end_seconds']]
  expected=t['reference_frame_timestamps'];actual=[p for p,_ in selected]
  if len(actual)!=len(expected) or any(abs(a-b)>1e-4 for a,b in zip(actual,expected)):
   raise ValueError(f'Frame timestamps differ from MiniCPM reference: actual={actual}, expected={expected}')
  if not actual:raise ValueError('Empty video input')
  # The SPECTRA frame-list path uses uniform timestamps; source rounding is small.
  if max(abs(p-actual[0]-i*2) for i,p in enumerate(actual))>.06:
   raise ValueError('Frame spacing is not representable by fixed 0.5 FPS')
  return selected
