#!/usr/bin/env python3
"""Export raw answers, preserve human review, summarize and plot assessed content."""
from __future__ import annotations

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re
import zipfile


def load(path):return json.loads(Path(path).read_text())


def csv_write(path,fields,rows):
    tmp=path.with_suffix(path.suffix+'.tmp')
    with tmp.open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore')
        writer.writeheader();writer.writerows(rows)
    tmp.replace(path)


def simple_number(text):
    """Only a complete short numerical answer can receive an automatic label.

    Prose, equations, alternatives and number words remain for human review.
    This is a conservative shortcut, not a format requirement for the model.
    """
    s=text.strip()
    match=re.fullmatch(r'([+-]?(?:\d+(?:\.\d+)?|\.\d+))(?:\s*bits?(?:\s+per\s+(?:instruction|message))?)?\.?',s,re.I)
    return float(match.group(1)) if match else None


def automatic_label(text,task):
    # Formula/sign and eigenvalue answers require semantic review.
    if task['event_key'] not in ['taylor/taylor_answer','entropy/mean','cross_entropy/ce_mean_first']:
        return ''
    target=simple_number(task['expected_display']);value=simple_number(text)
    if target is None or value is None:return ''
    return 'correct' if abs(target-value)<=1e-8 else 'incorrect'


def build_plot(out,rows):
    usable=[r for r in rows if r['effective_label'] in ['correct','incorrect']]
    if not usable:
        (out/'accuracy.png').unlink(missing_ok=True)
        return 'No scored answers yet; no accuracy plot created.'
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        return 'matplotlib unavailable; CSV and Markdown are ready. Plot can be made locally.'
    delays=sorted({r['delay_seconds'] for r in rows})
    fig,axes=plt.subplots(1,2,figsize=(11,4),sharey=True)
    for ax,mode in zip(axes,['forward','backward']):
        for variant,color in [('clean_control','#2677b5'),('edited','#d65d32')]:
            values=[]
            for delay in delays:
                group=[r for r in usable if r['mode']==mode and r['variant']==variant and r['delay_seconds']==delay]
                values.append(sum(r['effective_label']=='correct' for r in group)/len(group) if group else float('nan'))
            ax.plot(range(len(delays)),values,'o-',label=variant,color=color)
        ax.set_xticks(range(len(delays)),[f'{d:g}' for d in delays])
        ax.set_xlabel('Delta (video seconds; categorical spacing)')
        ax.set_title(mode);ax.grid(alpha=.2);ax.set_ylim(-.03,1.03);ax.legend()
    axes[0].set_ylabel('Recall accuracy among assessed answers')
    fig.suptitle('Descriptive result; see coverage and per-event tables')
    fig.tight_layout();fig.savefig(out/'accuracy.png',dpi=180);plt.close(fig)
    return 'accuracy.png: pooled descriptive curves; do not treat wordings as independent sources.'


def analyze(out,plots=True,quiet=False):
    out=Path(out);protocol=load(out/'protocol.json');tasks=protocol['trials']
    old={}
    if (out/'review.csv').exists():
        with (out/'review.csv').open(encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                if row.get('protocol_sha256')!=protocol['protocol_sha256']:raise ValueError('review.csv belongs to another protocol')
                if row['trial_id'] in old:raise ValueError('Duplicate review trial_id')
                old[row['trial_id']]=row
    known={t['trial_id'] for t in tasks}
    if set(old)-known:raise ValueError('Unknown IDs in review.csv')
    reviews=[];rows=[]
    for t in tasks:
        p=out/'responses'/(t['trial_id']+'.json')
        result=load(p) if p.exists() else None
        if result and result['protocol_sha256']!=protocol['protocol_sha256']:raise ValueError('Result protocol mismatch')
        error=out/'errors'/(t['trial_id']+'.json')
        status='completed' if result else ('technical_error' if error.exists() else 'pending')
        text=result['response'] if result else ''
        previous=old.get(t['trial_id'],{})
        label=previous.get('recall_label','').strip().lower()
        if label not in ['', 'correct','incorrect','uncertain']:raise ValueError('Invalid recall_label for '+t['trial_id'])
        auto=automatic_label(text,t) if result else ''
        effective=label or auto
        # A non-completed run cannot acquire a content score from a CSV edit.
        if not result:effective=''
        trace=result.get('input_trace',{}) if result else {}
        row=dict(trial_id=t['trial_id'],protocol_sha256=protocol['protocol_sha256'],
            event_key=t['event_key'],variant=t['variant'],mode=t['mode'],delay_seconds=t['delay_seconds'],
            wording=t['wording'],status=status,view_start=t['media_start_seconds'],view_end=t['media_end_seconds'],
            question_time=t['question_at_seconds'],expected_display=t['expected_display'],response=text,
            automatic_label=auto,recall_label=label,effective_label=effective,
            score_source=('human' if label else 'exact_short_answer' if auto else 'unreviewed'),
            failure_kind=previous.get('failure_kind',''),notes=previous.get('notes',''),
            known_reminder=bool(t['known_reminders']),correct_proof_risk=t['correct_proof_risk'],
            input_kv_tokens=trace.get('input_kv_tokens'),frames_sent=trace.get('frames_sent'),
            audio_seconds=(trace.get('audio_samples_sent',0)/16000 if result else None),
            generation_limit_reached=trace.get('generation_limit_reached'),
            prefill_seconds=trace.get('prefill_wall_seconds'),generation_seconds=trace.get('generation_wall_seconds'))
        rows.append(row)
        if result:reviews.append(row)
    fields=list(rows[0])
    csv_write(out/'review.csv',fields,reviews)
    csv_write(out/'trials.csv',fields,rows)
    keys=['event_key','variant','mode','delay_seconds','wording']
    groups=defaultdict(list)
    for r in rows:groups[tuple(r[k] for k in keys)].append(r)
    metrics=[]
    for key,rs in sorted(groups.items()):
        completed=sum(r['status']=='completed' for r in rs)
        correct=sum(r['effective_label']=='correct' for r in rs)
        incorrect=sum(r['effective_label']=='incorrect' for r in rs)
        uncertain=sum(r['effective_label']=='uncertain' for r in rs)
        n=correct+incorrect
        metrics.append(dict(zip(keys,key),planned=len(rs),completed=completed,
            technical_errors=sum(r['status']=='technical_error' for r in rs),assessed=n,
            uncertain=uncertain,unreviewed=completed-n-uncertain,correct=correct,
            accuracy=correct/n if n else '',assessment_coverage=n/completed if completed else ''))
    csv_write(out/'metrics.csv',list(metrics[0]),metrics)
    # Compare each delay with the shortest delay, holding the episode, variant,
    # mode and wording fixed. This is descriptive, not a causal forgetting test.
    matched=defaultdict(list)
    for r in rows:matched[(r['event_key'],r['variant'],r['mode'],r['wording'])].append(r)
    comparisons=[]
    for _,rs in sorted(matched.items()):
        rs=sorted(rs,key=lambda r:r['delay_seconds']);base=rs[0]
        for r in rs[1:]:
            a,b=base['effective_label'],r['effective_label']
            change=(a+' -> '+b) if a in ['correct','incorrect'] and b in ['correct','incorrect'] else 'not_comparable_yet'
            comparisons.append(dict(event_key=r['event_key'],variant=r['variant'],mode=r['mode'],wording=r['wording'],
                baseline_delay=base['delay_seconds'],delay=r['delay_seconds'],baseline_trial_id=base['trial_id'],trial_id=r['trial_id'],
                baseline_response=base['response'],response=r['response'],baseline_label=a,label=b,change=change,
                known_reminder=r['known_reminder'],correct_proof_risk=r['correct_proof_risk']))
    if comparisons:csv_write(out/'delay_comparisons.csv',list(comparisons[0]),comparisons)
    paired=defaultdict(dict)
    for r in rows:paired[(r['event_key'],r['mode'],r['delay_seconds'],r['wording'])][r['variant']]=r
    pairs=[]
    for (event,mode,delay,wording),pair in sorted(paired.items()):
        clean,edited=pair['clean_control'],pair['edited']
        labels=[clean['effective_label'],edited['effective_label']]
        pairs.append(dict(event_key=event,mode=mode,delay_seconds=delay,wording=wording,
            clean_response=clean['response'],edited_response=edited['response'],
            clean_label=labels[0],edited_label=labels[1],
            both_recalled=(int(labels==['correct','correct']) if all(x in ['correct','incorrect'] for x in labels) else '')))
    csv_write(out/'paired_results.csv',list(pairs[0]),pairs)
    complete=[r for r in rows if r['status']=='completed'];scored=[r for r in rows if r['effective_label'] in ['correct','incorrect']]
    summary=dict(planned=len(rows),completed=len(complete),assessed=len(scored),
        uncertain=sum(r['effective_label']=='uncertain' for r in rows),
        unreviewed=sum(r['status']=='completed' and not r['effective_label'] for r in rows),
        correct=sum(r['effective_label']=='correct' for r in rows),
        technical_errors=sum(r['status']=='technical_error' for r in rows),
        distinct_events=len(protocol['events']),source_families=len({t['family'] for t in tasks}),
        accuracy=(sum(r['effective_label']=='correct' for r in scored)/len(scored) if scored else None),
        assessment_coverage=(len(scored)/len(complete) if complete else None))
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
    if not plots:(out/'accuracy.png').unlink(missing_ok=True)
    plot_note=build_plot(out,rows) if plots else 'Plots deferred until final analysis.'
    md=['# Forward/backward: результаты', '',
        f"Завершено {summary['completed']} / {summary['planned']}; оценено {summary['assessed']}; неопределённых оценок {summary['uncertain']}; без оценки {summary['unreviewed']}; технических ошибок {summary['technical_errors']}.", '',
        'Точность считается только среди ответов с оценкой correct/incorrect; coverage показывается отдельно. uncertain и технические ошибки не считаются автоматически неправильными.', '',
        'Автооценка применяется только к полному короткому числовому ответу. Связные ответы, формулы, числа словами и неоднозначные случаи требуют review.csv. Человеческая оценка имеет приоритет.', '',
        'Поля для редактирования в review.csv: recall_label (correct / incorrect / uncertain), failure_kind и notes. После правок повторите analyze.py.', '',
        'paired_results.csv сопоставляет clean/error; delay_comparisons.csv сравнивает каждый интервал с минимальным при том же эпизоде, варианте, режиме и вопросе.', '',
        plot_note, '',
        'Повторное предъявление ответа и дальнейшее правильное доказательство отмечаются отдельно. Это известные риски по разметке, а не исчерпывающий аудит всех подсказок. Одинаковые эпизоды, варианты и формулировки не являются независимыми источниками.', '',
        '| Event | Variant | Mode | Δ s | Wording | Completed | Assessed | Correct | Accuracy |',
        '|---|---|---|---:|---:|---:|---:|---:|---:|']
    for r in metrics:
        acc='—' if r['accuracy']=='' else f"{r['accuracy']:.3f}"
        md.append(f"| {r['event_key']} | {r['variant']} | {r['mode']} | {r['delay_seconds']:g} | {r['wording']} | {r['completed']} | {r['assessed']} | {r['correct']} | {acc} |")
    md+=['','## Исходные ответы','']
    for r in complete:
        md += [f"### {r['event_key']} · {r['variant']} · {r['mode']} · Δ={r['delay_seconds']:g} · q{r['wording']}", '',
               f"Вход [{r['view_start']:.3f}, {r['view_end']:.3f}); эталон предъявленного значения: {r['expected_display']}.", '',
               '\n'.join('    '+line for line in (r['response'] or '(empty answer)').splitlines()), '']
    (out/'report.md').write_text('\n'.join(md))
    tmp=out/'results_bundle.tmp'
    with zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as z:
        for name in ['protocol.json','runtime.json','progress.json','review.csv','trials.csv','metrics.csv','paired_results.csv','delay_comparisons.csv','summary.json','report.md','accuracy.png']:
            if (out/name).is_file():z.write(out/name,name)
        for folder in ['responses','errors']:
            for p in sorted((out/folder).glob('*.json')):z.write(p,p.relative_to(out))
        for p in [Path(__file__),Path(__file__).with_name('run_times.py'),Path(__file__).with_name('backend.py')]:z.write(p,'code/'+p.name)
    tmp.replace(out/'results_bundle.zip')
    if not quiet:print(f"RESULTS: {summary['completed']}/{summary['planned']}, assessed {summary['assessed']}; BUNDLE: {out/'results_bundle.zip'}",flush=True)
    return summary


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('output',type=Path)
    analyze(p.parse_args().output)
