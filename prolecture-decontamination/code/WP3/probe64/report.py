import csv,collections,zipfile
from pathlib import Path
from common import read,save,sha
from numeric_review import automatic_label,csv_write

def report(out):
 p=read(out/'protocol.json');old={}
 if (out/'review.csv').exists():
  with (out/'review.csv').open(encoding='utf-8-sig',newline='') as f:old={x['trial_id']:x for x in csv.DictReader(f)}
 rows=[];reviews=[]
 for t in p['conditions']:
  path=out/'responses'/(t['trial_id']+'.json');r=read(path) if path.exists() else None
  if r and r['protocol_sha256']!=p['protocol_sha256']:raise ValueError('Response protocol mismatch')
  text=r['response'] if r else '';label=automatic_label(text,t) if r else '';source='numeric_auto' if label else ''
  prev=old.get(t['trial_id'],{});response_sha=sha(path) if r else ''
  if prev.get('label'):
   if prev.get('response_sha256')!=response_sha:raise ValueError('Review response changed')
   if prev['label'] not in ['correct','incorrect','uncertain']:raise ValueError('Invalid review label')
   label=prev['label'];source='review'
  trace=r.get('trace',{}) if r else {}
  rows.append(dict(trial_id=t['trial_id'],event_key=t['event_key'],variant=t['variant'],mode=t['mode'],delay_seconds=t['delay_seconds'],wording=t['wording'],
      status='completed' if r else 'technical_error' if (out/'errors'/(t['trial_id']+'.json')).exists() else 'pending',
      modality='video_only',fps=.5,view_start=t['media_start_seconds'],view_end=t['media_end_seconds'],
      question_original=t['question'],question_model=r.get('model_query','') if r else '',expected=t['expected_display'],response=text,
      qwen_label=label,score_source=source,minicpm_av_response=t['minicpm_response'],minicpm_av_label=t['minicpm_semantic_label'],
      comparison_caveat='Qwen offline video-only vs MiniCPM native AV; modalities and inference paths differ',
      input_tokens=trace.get('input_tokens'),visual_tokens=trace.get('visual_tokens'),generated_tokens=trace.get('generated_tokens'),
      generation_limit_reached=trace.get('generation_limit_reached'),inference_seconds=trace.get('inference_seconds'),
      think_tag=('<think>' in text or '</think>' in text),limitations=t['limitations']))
  if r:reviews.append(dict(trial_id=t['trial_id'],response_sha256=response_sha,label=prev.get('label',''),notes=prev.get('notes',''),event_key=t['event_key'],expected=t['expected_display'],response=text))
 csv_write(out/'answers.csv',list(rows[0]),rows)
 if reviews:csv_write(out/'review.csv',list(reviews[0]),reviews)
 groups=collections.defaultdict(list)
 for r in rows:groups[(r['event_key'],r['mode'],r['delay_seconds'],r['wording'])].append(r)
 metrics=[]
 for (event,mode,delta,w),rs in sorted(groups.items()):
  c=collections.Counter(r['qwen_label'] for r in rs if r['status']=='completed')
  metrics.append(dict(event_key=event,mode=mode,delay_seconds=delta,wording=w,planned=len(rs),completed=sum(r['status']=='completed' for r in rs),
     correct=c['correct'],incorrect=c['incorrect'],uncertain=c['uncertain'],unreviewed=c[''],
     assessed_accuracy=c['correct']/(c['correct']+c['incorrect']) if c['correct']+c['incorrect'] else None))
 csv_write(out/'metrics.csv',list(metrics[0]),metrics)
 summary=dict(planned=len(rows),completed=sum(r['status']=='completed' for r in rows),labels=dict(collections.Counter(r['qwen_label'] or 'unreviewed' for r in rows if r['status']=='completed')),
      modality='video_only',benchmark_task='recall_presented_value',formal_level='unassigned',comparable_as_pure_model_effect=False)
 save(out/'summary.json',summary)
 lines=['# Qwen3-VL-8B / SPECTRA offline probe','',f"Завершено {summary['completed']}/{len(rows)} условий. Вход: видео без аудио. Веса загружены один раз за процесс.",'',
 'Семантическая проверка формул и собственных значений обязательна: unreviewed не означает ошибку. Автооценка применяется только к коротким однозначным численным ответам. В review.csv можно заполнить label: correct/incorrect/uncertain и notes, затем выполнить report.','',
 'Сравнение с MiniCPM смешивает различия модели, модальности и способа обработки контекста. Частоты кадров и временные окна сохранены; одинакового числа токенов между архитектурами нет.','',
 '| Эпизод | Режим | Δ | Вопрос | Верно | Неверно | Неоднозначно | Без оценки |','|---|---|---:|---:|---:|---:|---:|---:|']
 for r in metrics:lines.append(f"| {r['event_key']} | {r['mode']} | {r['delay_seconds']:g} | {r['wording']} | {r['correct']} | {r['incorrect']} | {r['uncertain']} | {r['unreviewed']} |")
 (out/'findings.md').write_text('\n'.join(lines)+'\n')
 with zipfile.ZipFile(out/'qwen_results.tmp','w',zipfile.ZIP_DEFLATED) as z:
  for name in ['protocol.json','runtime.json','answers.csv','review.csv','metrics.csv','summary.json','findings.md']:
   if (out/name).is_file():z.write(out/name,name)
  for folder in ['responses','errors','code']:
   for file in sorted((out/folder).rglob('*')):
    if file.is_file() and '__pycache__' not in file.parts:z.write(file,file.relative_to(out))
 (out/'qwen_results.tmp').replace(out/'qwen_results.zip')
 print(f"RESULTS: {out/'qwen_results.zip'} ({summary['completed']}/{len(rows)})",flush=True)
 return summary
