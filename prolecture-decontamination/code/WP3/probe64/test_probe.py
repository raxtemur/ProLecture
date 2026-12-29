import contextlib,importlib,math,shutil,subprocess,sys,tempfile,types,unittest
from pathlib import Path
import numpy as np
from PIL import Image
from common import ROOT,read,save,relative_question,FrameCache
from report import report
LAB = ROOT.parents[2] / 'private'
questions = unittest.skipUnless((LAB/'long/conditions64.json').is_file(), 'Requires the lab question set')
vendor = unittest.skipUnless((LAB/'vendor/spectra').is_dir(), 'Requires the lab SPECTRA sources')


class ProtocolTests(unittest.TestCase):
 @questions
 def test_all_64_windows_and_relative_questions(self):
  ts=read(ROOT.parents[2]/'private/long/conditions64.json');self.assertEqual(len(ts),64);self.assertEqual(len({t['trial_id'] for t in ts}),64)
  for t in ts:
   pts=t['reference_frame_timestamps'];self.assertTrue(all(t['media_start_seconds']<=p<t['media_end_seconds'] for p in pts))
   q=relative_question(t,pts[0]);self.assertNotIn('original video timeline',q);self.assertIn('supplied clip timeline',q)
   self.assertEqual(q.split('timeline. ',1)[1],t['question'].split('timeline. ',1)[1])
 def test_unrecognized_question_fails(self):
  with self.assertRaises(ValueError):relative_question({'question':'arbitrary'},0)
 @vendor
 def test_uploaded_spectra_is_unchanged(self):
  from common import sha
  for name,h in read(ROOT/'SPECTRA_SOURCE.json')['files'].items():self.assertEqual(sha(ROOT.parents[2]/'private/vendor'/name),h)
 def test_actual_frame_selection_and_trace_guard(self):
  if not shutil.which('ffmpeg'):self.skipTest('ffmpeg unavailable')
  with tempfile.TemporaryDirectory() as td:
   root=Path(td)
   subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=red:s=64x64:r=30','-t','6','-c:v','libx264',str(root/'v.mp4')],check=True)
   t=dict(video_path='v.mp4',decode_origin_seconds=0.,media_start_seconds=1.,media_end_seconds=5.,reference_frame_timestamps=[2.,4.])
   cache=FrameCache(root,[t]);frames=cache.get(t);self.assertEqual([x for x,_ in frames],[2.,4.])
   t['reference_frame_timestamps']=[2.1,4.]
   with self.assertRaisesRegex(ValueError,'timestamps differ'):cache.get(t)
 @questions
 def test_reporting_pending_is_not_incorrect_and_review_hash_checked(self):
  with tempfile.TemporaryDirectory() as td:
   out=Path(td);save(out/'protocol.json',dict(protocol_sha256='p',conditions=read(ROOT.parents[2]/'private/long/conditions64.json')))
   for folder in ['responses','errors','code']:(out/folder).mkdir()
   t=read(ROOT.parents[2]/'private/long/conditions64.json')[0]
   save(out/'responses'/(t['trial_id']+'.json'),dict(protocol_sha256='p',response=t['expected_display'],trace={}))
   s=report(out);self.assertEqual(s['completed'],1);self.assertEqual(s['labels'],{'correct':1})
   import csv
   from numeric_review import csv_write
   with (out/'review.csv').open(encoding='utf-8-sig') as f:rs=list(csv.DictReader(f))
   rs[0].update(label='uncertain',response_sha256='bad');csv_write(out/'review.csv',list(rs[0]),rs)
   with self.assertRaisesRegex(ValueError,'response changed'):report(out)
@vendor
class AdapterTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.previous=sys.modules.get('torch')
  fake=types.ModuleType('torch');fake.no_grad=contextlib.nullcontext;fake.OutOfMemoryError=type('OutOfMemoryError',(Exception,),{})
  fake.cuda=types.SimpleNamespace(synchronize=lambda:None,reset_peak_memory_stats=lambda:None,max_memory_allocated=lambda:123)
  sys.modules['torch']=fake;sys.path.insert(0,str(ROOT.parents[2]/'private/vendor'));cls.adapter=importlib.import_module('adapter')
 @classmethod
 def tearDownClass(cls):
  if cls.previous:sys.modules['torch']=cls.previous
  else:sys.modules.pop('torch',None)
 def test_prefix_preserves_150_seconds_and_reset(self):
  from spectra.models.offline_vlm import resolve_window_seconds
  m=self.adapter.MeasuredQwen(None,None,None,window_seconds=resolve_window_seconds({'window_mode':'prefix'}),seconds_per_chunk=2,oom_retries=0)
  for i in range(90):m.ingest_chunk(Image.new('RGB',(16,16)))
  self.assertEqual(len(m._context_window),90);self.assertEqual(m.window_mode,'prefix');self.assertEqual(m.modality,'video_only')
  m.reset_state();self.assertEqual(len(m._context_window),0)
 def test_original_generate_called_once_and_state_reset(self):
  class Tensor:
   def __init__(self,x):self.x=x
   def detach(self):return self
   def cpu(self):return self
   def tolist(self):return self.x
  class Batch(dict):
   def to(self,device):return self
  class Processor:
   def apply_chat_template(self,messages,**kwargs):self.messages=messages;return 'prompt'
   def __call__(self,**kwargs):return Batch(input_ids=np.zeros((1,10),dtype=int),video_grid_thw=Tensor([[2,4,4]]))
   def batch_decode(self,t,**kwargs):return ['0.995']
  class Model:
   device='cpu';config=types.SimpleNamespace(max_position_embeddings=999);generation_config=types.SimpleNamespace(eos_token_id=2)
   def __init__(self):self.calls=0
   def generate(self,**kwargs):self.calls+=1;return np.array([[0]*10+[3,2]])
  proc=Processor();model=Model()
  def vision(*args,**kwargs):return None,[(np.zeros((4,3,32,32)),{'fps':.5,'frames_indices':[0,1,2,3]})],{}
  m=self.adapter.MeasuredQwen(model,proc,vision,window_seconds=math.inf,seconds_per_chunk=2,max_new_tokens=128,oom_retries=0)
  answer,trace=m.answer([Image.new('RGB',(16,16)) for i in range(3)],'question only')
  self.assertEqual(answer,'0.995');self.assertEqual(model.calls,1);self.assertEqual(trace['generated_tokens'],2)
  self.assertFalse(trace['generation_limit_reached']);self.assertEqual(len(m._context_window),0)
  self.assertEqual(proc.messages[-1]['content'][-1]['text'],'question only')
if __name__=='__main__':unittest.main(verbosity=2)
