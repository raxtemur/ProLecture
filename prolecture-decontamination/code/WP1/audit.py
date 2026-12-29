"""Read-only inventory of ProLecture sources, merged annotations and response windows."""
import argparse
import ast
import csv
import hashlib
import html
import io
import json
import math
import os
import re
import sys
import tempfile
import zipfile
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('media')
PROJECT = Path('runs/WP1')
YT = re.compile(r'[A-Za-z0-9_-]{11}')
FLAGS = ['blind_solved','textonly_solved','visiononly_solved','frozenframe_solved']


def sha(b):
    return hashlib.sha256(b).hexdigest()


def read_ref(name):
    return (Path(__file__).resolve().parents[2]/'private/wp1'/name).read_bytes()


def archived_ids(root, issues):
    return set(json.loads((Path(__file__).resolve().parents[2]/'manifests/archived.json').read_text()))


def load_object(p, issues):
    if not p.is_file():
        return {}
    try:
        data=json.loads(p.read_bytes().decode('utf-8-sig'))
        if isinstance(data,dict):
            return data
        raise ValueError('object expected')
    except (OSError,ValueError) as exc:
        issues.append([str(p),str(exc)])
        return {}


def read_date(value):
    text=str(value or '').replace('-','')[:8]
    try:
        return datetime.strptime(text,'%Y%m%d').date().isoformat()
    except ValueError:
        return ''


def period(date,cutoff):
    if not date or date==cutoff:
        return 'unknown'
    return 'post_snapshot' if date>cutoff else 'earlier_membership_unknown'


def match_vidchapters(ids,refs):
    candidates={hashlib.sha256(i.encode()).digest():i for i in ids if YT.fullmatch(i)}
    matches={}
    for split,m in refs['vidchapters'].items():
        buf=read_ref(split+'.sha256')
        if len(buf)!=32*m['count'] or sha(buf)!=m['digest_list_sha256']:
            raise ValueError('Corrupt reference file for '+split)
        for offset in range(0,len(buf),32):
            found=candidates.get(buf[offset:offset+32])
            if found:
                matches[found]=(split,offset//32)
    return matches


def label(validation):
    if validation.get('status')!='validated':
        return str(validation.get('status') or 'status_unknown')
    if validation.get('blind_solved') is True:
        return 'blind_baseline'
    if validation.get('blind_solved') is False:
        return 'primary'
    return 'validated_blind_unknown'


def rows_from_annotations(data, issues):
    records=[]
    seen=set()
    digests={}
    for path in sorted((data/'annotations').glob('*.jsonl')):
        try:
            blob=path.read_bytes()
            lines=blob.decode('utf-8-sig').splitlines()
        except (OSError,UnicodeError) as exc:
            issues.append([path.name,str(exc)])
            continue
        digests[path.name]=sha(blob)
        for line_num,line in enumerate(lines,1):
            if not line.strip():
                continue
            loc=f'{path.name}:{line_num}'
            try:
                row=json.loads(line)
                if not isinstance(row,dict) or not isinstance(row.get('id'),str) or not row['id']:
                    raise ValueError('missing task ID or non-object record')
                if not isinstance(row.get('video'),dict):
                    raise ValueError('missing video object')
                vid=row['video'].get('youtube_id') or path.stem
                if not isinstance(vid,str):
                    raise ValueError('invalid video ID')
                if vid!=path.stem:
                    issues.append([loc,'filename and video.youtube_id differ: '+vid])
                if row['id'] in seen:
                    issues.append([loc,'duplicate task ID, excluded subsequent row: '+row['id']])
                    continue
                seen.add(row['id'])
                records.append((vid,loc,row))
            except ValueError as exc:
                issues.append([loc,str(exc)])
    return records,digests


def transcript_index(bundle):
    segments=[]
    for cue in bundle.get('transcript') or []:
        if not isinstance(cue,dict):
            continue
        try:
            a,b=float(cue['start']),float(cue['end'])
        except (TypeError, KeyError, ValueError):
            continue
        text=html.unescape(re.sub(r'<[^>]+>','',str(cue.get('text') or ''))).strip()
        if 0<=a<b and math.isfinite(b) and text:
            segments.append((a,b,text))
    return sorted(segments)


def collect(root,out):
    data=root
    if not (data/'annotations').is_dir():
        raise FileNotFoundError(f'{data}/annotations is unavailable. Use --root PATH_TO_MEDIA')
    issues=[]
    records,ann_hashes=rows_from_annotations(data,issues)
    if not records:
        raise ValueError('No readable merged annotations/*.jsonl records, check directory or schema.')
    archived=archived_ids(root,issues)
    refs=json.loads(read_ref('references.json'))
    baseline={r['youtube_id']:r for r in csv.DictReader(io.StringIO(read_ref('prolecture_34.csv').decode('utf-8-sig')))}
    files=defaultdict(list)
    for p in sorted((data/'videos').rglob('*')):
        if p.suffix.lower() not in {'.mp4','.webm','.mov','.mkv','.m4v','.avi','.m4a','.vtt','.srt','.ass','.json'}:
            continue
        if not p.is_file() or (p.suffix.lower()=='.json' and not p.name.endswith('.info.json')):
            continue
        name=p.relative_to(data/'videos').parts
        vid=name[0] if len(name)>1 and YT.fullmatch(name[0]) else p.name.split('.')[0]
        if not YT.fullmatch(vid):
            issues.append([str(p.relative_to(root)),'cannot infer ID, verify mapping'])
        files[vid].append(p)
    bundles={p.parent.name:p for p in sorted((data/'bundles').glob('*/bundle.json'))}
    by_id=defaultdict(list)
    for vid,loc,row in records:
        by_id[vid].append((loc,row))
    ids=set(files)|set(by_id)|set(bundles)|set(refs['previous_sources'])|{Path(n).stem for n in ann_hashes}
    by_id=dict(by_id)
    matches=match_vidchapters(ids,refs)
    proof_ids={i for q in refs['proof'].values() for i in q['ids']}
    videos=[]; tasks=[]; windows=[]; inventory=[]
    for vid in sorted(ids):
        prev=baseline.get(vid,{})
        source_rows=by_id.get(vid,[])
        bundle=load_object(bundles[vid],issues) if vid in bundles else {}
        if bundle.get('video_id',vid)!=vid:
            issues.append([vid,'bundle.video_id mismatch'])
            bundle={}
        info=load_object(data/'videos'/vid/(vid+'.info.json'),issues)
        if info.get('id',vid)!=vid:
            issues.append([vid,'info.json ID mismatch'])
            info={}
        transcript=transcript_index(bundle)
        meta=source_rows[0][1]['video'] if source_rows else {}
        media=[];subs=[]
        for p in files[vid]:
            rel=p.relative_to(root).as_posix()
            kind='other'
            if p.suffix.lower() in {'.mp4','.webm','.mov','.mkv','.m4v','.avi'}:
                kind='video';media.append(rel)
            if p.suffix.lower() in {'.srt','.vtt','.ass'}:
                kind='subtitles';subs.append(rel)
            inventory.append([vid,kind,rel,p.stat().st_size])
        date=prev.get('date_public') or read_date(meta.get('release_date')) or read_date(bundle.get('upload_date')) or read_date(info.get('upload_date'))
        if prev and read_date(meta.get('release_date')) and prev['date_public']!=read_date(meta['release_date']):
            issues.append([vid,'annotation date differs from public watch page'])
        split,pos=matches.get(vid,('no_exact_id' if YT.fullmatch(vid) else 'unknown',''))
        proof='match' if vid in proof_ids else ('no_id_in_query' if YT.fullmatch(vid) else 'unknown')
        state='unknown' if archived is None else ('listed' if vid in archived else 'not_listed')
        count=Counter()
        for loc,row in source_rows:
            valid=row.get('validation') or {}
            if not isinstance(valid,dict):
                issues.append([loc,'malformed validation']);valid={}
            group=label(valid)
            count[group]+=1
            q=row.get('question')
            if not isinstance(q,str) or not q.strip():
                issues.append([loc,'missing question']);q=''
            triggers=row.get('triggers') or []
            if not isinstance(triggers,list):
                issues.append([loc,'triggers not a list']);triggers=[]
            required=0
            for j,tr in enumerate(triggers):
                try:
                    a,b=float(tr['t_start']),float(tr['t_end'])
                    if not (0<=a<b and math.isfinite(b)):
                        raise ValueError('invalid trigger interval')
                except (KeyError,ValueError,TypeError):
                    issues.append([loc,f'invalid trigger {j}']);continue
                required+=int(tr.get('required') is True)
                prefix=[cue for cue in transcript if cue[1]<=b]
                windows.append([vid,row['id'],group,state,tr.get('idx',j),tr.get('required'),a,b,tr.get('t_ideal'),json.dumps(tr.get('evidence_span')),json.dumps(tr.get('trigger_modality')),len(prefix),max((c[1] for c in prefix),default='')])
            if not required:issues.append([loc,'no valid required window'])
            tasks.append([vid,row['id'],loc,group,state,valid.get('status'),*[valid.get(k) for k in FLAGS],
                          row.get('reasoning_level'),row.get('temporal_rel'),row.get('act'),row.get('audio_dependency'),
                          row.get('question_time'),q,len(triggers),required,split,proof,refs['previous_sources'].get(vid,'')])
        if source_rows and not media:issues.append([vid,'annotated without an indexed video'])
        if source_rows and not transcript:issues.append([vid,'no timed bundle transcript, check subtitles'])
        if prev and source_rows and (len(source_rows)!=int(prev['readme_samples']) or count['primary']!=int(prev['readme_primary'])):
            issues.append([vid,'counts differ from 27 Nov README'])
        videos.append([vid,prev.get('youtube_url') or ('https://www.youtube.com/watch?v='+vid if YT.fullmatch(vid) else ''),
                       meta.get('title') or bundle.get('title') or info.get('title') or prev.get('title'),date,
                       meta.get('duration') or bundle.get('duration') or info.get('duration'),prev.get('watch_seconds'),meta.get('source_code') or bundle.get('source_code'),
                       len(media),len(subs),len(transcript),len(source_rows),count['primary'],count['blind_baseline'],count['rejected'],state,
                       refs['previous_sources'].get(vid,''),split,pos,proof,refs['captions'].get(vid,''),
                       period(date,'2025-10-11'),period(date,'2026-02-04'),prev.get('readme_samples'),prev.get('readme_primary')])
    for vid in sorted(set(baseline)-set(by_id)):
        issues.append([vid,'in 27 Nov README, absent from current merged tasks'])
    for vid in sorted(set(by_id)-set(baseline)):
        issues.append([vid,'additional annotated source vs 27 Nov README'])
    def table(name,header,rows):
        with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.writer(f);w.writerow(header.split())
            for row in rows:
                assert len(row)==len(header.split())
                w.writerow(row)
    table('sources.csv','youtube_id url title publication_date local_duration_s public_duration_s source_code video_files subtitle_files transcript_cues tasks primary blind_baseline rejected archived_flag nika_family vidchapters zero_based_index proof_news author_srt qwen_publication minicpm_publication readme_tasks readme_primary',videos)
    table('files.csv','youtube_id kind relative_path bytes',inventory)
    table('tasks.csv','youtube_id task_id location subset archived_flag status blind_solved textonly_solved visiononly_solved frozenframe_solved level temporal_rel act audio_dependency question_time question windows required_windows vidchapters proof_news nika_family',tasks)
    table('windows.csv','youtube_id task_id subset archived_flag trigger_idx required start_s end_s ideal_s evidence_span trigger_modality complete_cues_through_end last_cue_end_s',windows)
    table('review.csv','reference issue',issues)
    def aggregate(group):
        counts=Counter(r[3] for r in group)
        primary=[r for r in group if r[3]=='primary']
        overlaps=set(matches)|proof_ids
        return dict(sources=len({r[0] for r in group}),tasks=len(group),subsets=dict(counts),
                    validated=sum(r[5]=='validated' for r in group),
                    source_ids_with_public_match=sorted({r[0] for r in group if r[0] in overlaps}),
                    primary_on_matched_sources=sum(r[0] in overlaps for r in primary),
                    primary_textonly_solved=sum(r[7] is True for r in primary),
                    primary_textonly_known=sum(isinstance(r[7],bool) for r in primary),
                    primary_by_level=dict(Counter(r[10] for r in primary)),
                    primary_required_windows=sum(r[17] for r in primary))
    summary=dict(root=str(root),time_utc=datetime.now(timezone.utc).isoformat(),all_merged=aggregate(tasks),
        archive_list=sorted(archived) if archived is not None else None,
        excluding_listed=aggregate([r for r in tasks if r[4]=='not_listed']) if archived is not None else None,
        annotated_in_nika=sorted(set(by_id)&set(refs['previous_sources'])),
        union_annotated_plus_nika=len(set(by_id)|set(refs['previous_sources'])),
        window_count=len(windows),video_files=sum(r[1]=='video' for r in inventory),
        partial_files_outside_merged=len(list((data/'annotations'/'partial').rglob('*.jsonl'))),
        review_items=len(issues),annotation_sha256=ann_hashes)
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    return summary


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=ROOT)
    parser.add_argument('--out',type=Path,default=PROJECT)
    opt=parser.parse_args()
    root=opt.root.resolve()
    out=opt.out.resolve()
    if root==out or root in out.parents:
        raise ValueError('Output must be outside manim_play.')
    out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=out) as d:
        folder=Path(d)
        summary=collect(root,folder)
        path=out/'manim_play_audit.zip'
        with zipfile.ZipFile(folder/'audit.tmp','w',zipfile.ZIP_DEFLATED) as z:
            for p in sorted(folder.glob('*.csv'))+[folder/'summary.json']:
                z.write(p,p.name)
        os.replace(folder/'audit.tmp',path)
    print(json.dumps({k:v for k,v in summary.items() if k!='annotation_sha256'},indent=2,ensure_ascii=False))
    print(path)


if __name__=='__main__':
    main()
