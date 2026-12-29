"""Instrumentation around the unmodified uploaded SPECTRA adapter."""
import math,time
import torch
from spectra.models.qwen3vl_offline import Qwen3VLOfflineModel

class MeasuredQwen(Qwen3VLOfflineModel):
 def _prepare_inputs(self,query,budget_scale):
  inputs=super()._prepare_inputs(query,budget_scale)
  self.trace['input_tokens']=int(inputs['input_ids'].shape[1])
  grid=inputs.get('video_grid_thw')
  if grid is None:raise ValueError('Processor produced no video grid')
  g=grid.detach().cpu().tolist();self.trace['video_grid_thw']=g
  if len(g)!=1 or int(g[0][0])*2!=math.ceil(self.expected_frames/2)*2:
   raise ValueError('Processor changed temporal frame count')
  self.trace['visual_tokens']=sum(int(t*h*w)//4 for t,h,w in g)
  self.trace['temporal_padding_frames']=math.ceil(self.expected_frames/2)*2-self.expected_frames
  cfg=getattr(self._model.config,'text_config',self._model.config)
  cap=getattr(cfg,'max_position_embeddings',None)
  if cap and self.trace['input_tokens']+self._max_new_tokens>cap:raise ValueError('Input exceeds model context')
  return inputs

 def _respond_once(self,query,budget_scale=1.0):
  # Generation and decoding stay in SPECTRA. Wrap generate solely for accounting.
  original=self._model.generate
  def measured(*args,**kwargs):
   out=original(*args,**kwargs)
   n=int(out.shape[1])-int(kwargs['input_ids'].shape[1])
   self.trace['generated_tokens']=n
   eos=self._model.generation_config.eos_token_id
   eos=[] if eos is None else ([eos] if isinstance(eos,int) else list(eos))
   last=int(out[0,-1].item()) if n else None
   self.trace['ended_with_eos']=last in eos
   self.trace['generation_limit_reached']=n>=self._max_new_tokens and last not in eos
   return out
  self._model.generate=measured
  try:return super()._respond_once(query,budget_scale)
  finally:self._model.generate=original

 def answer(self,frames,query):
  self.reset_state();self.trace={};self.expected_frames=len(frames)
  for frame in frames:self.ingest_chunk(frame)
  if len(self._context_window)!=len(frames) or self._conversation_history:
   raise ValueError('Unexpected context eviction/history')
  torch.cuda.synchronize();torch.cuda.reset_peak_memory_stats();start=time.perf_counter()
  try:
   result=self.respond(query);torch.cuda.synchronize()
   self.trace.update(inference_seconds=time.perf_counter()-start,peak_cuda_allocated_bytes=torch.cuda.max_memory_allocated(),
       buffered_frames=len(self._context_window),window_mode=self.window_mode,audio=False)
   return result,dict(self.trace)
  finally:self.reset_state()
