"""Copy the pinned media inventory into this repository, with no writes to upstream paths."""
import argparse
import csv
import fcntl
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MEDIA = ROOT / 'media'
MAN = ROOT / 'manifests'
PRIVATE = ROOT / 'private'
EXPECTED = dict(lecture=38, paired=10, frames=237, annotations=34, transcripts=34, sidecar=72, metadata=2)


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def safe_path(root, relative):
    dest = root / relative
    if Path(relative).is_absolute() or '..' in Path(relative).parts:
        raise ValueError(f'Unsafe relative path {relative}')
    if dest.resolve() != dest.absolute():
        raise ValueError(f'Symbolic links are not allowed in the output path {dest}')
    return dest


def publish(dest, writer, expected=None, check=None):
    """Use a temporary file and an atomic no-clobber operation. Never link to the source."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as stream:
        tmp = Path(stream.name)
    try:
        writer(tmp)
        if expected and digest(tmp) != expected:
            raise ValueError(f'SHA-256 mismatch for {dest.name}')
        if check:
            check(tmp)
        os.link(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)


def save_bytes(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f'Existing file differs, left untouched at {path}')
    else:
        publish(path, lambda p:p.write_bytes(data))


def validate_frame(path, q):
    with np.load(path, allow_pickle=False) as package:
        frames = package['frames']
    if (frames.shape != (7, 288, 512, 3) or frames.dtype != np.uint8
            or hashlib.sha256(frames.tobytes()).hexdigest() != q['rgb_sha256']):
        raise ValueError(f'RGB mismatch for {q["key"]}')
    return frames


def restore(window, target):
    """Recreate one missing pack using the frozen start, decoded indices and permutation."""
    sys.path.insert(0, str(ROOT/'code/WP3'))
    import temporal
    vid = window['video']
    source = safe_path(MEDIA, f'videos/{vid}/{vid}.mp4')
    frames = temporal.decode('ffmpeg', source, window['start'])[window['indices']]
    shown = frames[[0,1,2] + [3 + window['gold'].index(letter) for letter in 'ABCD']]
    buf = io.BytesIO()
    np.savez_compressed(buf, frames=shown)
    publish(target, lambda tmp:tmp.write_bytes(buf.getvalue()), check=lambda p:validate_frame(p, window))


def inputs(profile):
    base = Path(profile.get('base', ROOT.parent))
    project = base / 'math_video_benchmark'
    manim = Path(profile.get('manim', base/'manim_play'))
    bench = Path(profile.get('long', project/'long_bench_av_v1'))
    cache = Path(profile.get('cache', base/'wp3_temporal_results')) / 'frames'
    with (MAN/'files.csv').open(encoding='utf-8-sig') as file:
        sizes = {r['relative_path'].removeprefix('data/'):int(r['bytes']) for r in csv.DictReader(file)}
    hashes = load(MAN/'media_sha256.json')
    for rel in sorted(set(hashes) | set(sizes)):
        if rel.startswith('long_bench_av_v1/'):
            src = bench / rel.split('/', 1)[1]
            kind = 'paired'
        else:
            src = manim/'data'/rel
            kind = {'annotations':'annotations','bundles':'transcripts'}.get(rel.split('/')[0],
                      'lecture' if rel.endswith('.mp4') else 'sidecar')
        yield kind, rel, src, hashes.get(rel), sizes.get(rel), None
    for name in ('metadata.json','timestamps.json'):
        src = PRIVATE/'long'/name
        yield 'metadata', 'long_bench_av_v1/'+name, src, digest(src) if src.is_file() else None, None, None
    for vid, batch in load(MAN/'selection.json').items():
        for q in batch['accepted']:
            if vid != q['video'] or sorted(q['gold']) != list('ABCD'):
                raise ValueError('Bad frame manifest')
            suffix = vid+'/'+q['file']
            yield 'frames', 'frames/wp3/'+suffix, cache/suffix, None, None, q


def process(profile, args):
    entries = list(inputs(profile))
    todo, missing, space = 0, 0, 0
    for kind, rel, source, sha, size, q in entries:
        dest = safe_path(MEDIA, rel)
        if dest.is_file():
            continue
        if args.verify or not source.is_file():
            if not (q and args.restore and not args.verify):
                missing += 1
                continue
        todo += 1
        space += source.stat().st_size if source.is_file() else 3200000
    free = shutil.disk_usage(ROOT).free
    print(f'Inventory {len(entries)} files, {todo} to copy or reconstruct, {missing} unavailable')
    print(f'Estimated new space {space/2**30:.2f} GiB, filesystem free {free/2**30:.2f} GiB',flush=True)
    if args.plan:
        for _, rel, source, _, _, _ in entries:
            if not (MEDIA/rel).exists() and not source.is_file():
                print('Absent', source)
        return 0
    if space and space + 128*1024**2 > free:
        raise SystemExit('Insufficient free space. Existing data was left in place.')
    records, counts, errors = [], {}, []
    old = PRIVATE/'inventory.json'
    known = {x['path']:x['sha256'] for x in load(old) if x.get('sha256')} if old.exists() else {}
    for kind, rel, source, sha, size, q in entries:
        target = safe_path(MEDIA, rel)
        try:
            expected = sha or known.get(rel)
            if not target.is_file():
                if args.verify:
                    raise FileNotFoundError(rel)
                if source.is_file():
                    if size is not None and source.stat().st_size != size:
                        raise ValueError('Source size differs from the original audit')
                    expected = expected or digest(source)
                    publish(target, lambda p:shutil.copyfile(source,p), expected,
                            (lambda p:validate_frame(p,q)) if q else None)
                elif q and args.restore:
                    restore(q,target)
                else:
                    raise FileNotFoundError(str(source))
            if size is not None and target.stat().st_size != size:
                raise ValueError('File size differs from the audit')
            actual = digest(target)
            if expected and actual != expected:
                raise ValueError('File differs from recorded SHA-256')
            if q:
                validate_frame(target,q)
            records.append(dict(path=rel,kind=kind,bytes=target.stat().st_size,sha256=actual))
            counts[kind] = counts.get(kind,0) + 1
            if len(records)%50 == 0:
                print(f'Checked {len(records)}/{len(entries)}',flush=True)
        except Exception as exc:
            errors.append(dict(path=rel,reason=str(exc)))
            if len(errors) <= 8:
                print('ISSUE', rel, exc,flush=True)
    print('Verified',counts)
    if not errors and counts != EXPECTED:
        errors.append(dict(path='manifests',reason='Unexpected inventory counts'))
    for name, value in [('inventory',records),('issues',errors)]:
        path = PRIVATE/(name+'.json')
        if args.verify and name == 'inventory':
            continue
        if name == 'inventory' and old.exists() and errors:
            path = PRIVATE/'inventory.partial.json'
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(value,indent=2)+'\n')
        tmp.replace(path)
    if errors:
        print(f'INCOMPLETE. {len(errors)} issues. See private/issues.json. Rerun after correcting source paths.')
        return 1
    print('MEDIA OK. 38 lecture videos, 10 paired variants, 237 packs with 1,659 RGB frames.')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--plan',action='store_true')
    mode.add_argument('--verify',action='store_true')
    parser.add_argument('--restore',action='store_true',help='Re-decode missing WP3 packs and require original RGB hashes')
    for name in ['manim','long','cache','base']:
        parser.add_argument('--'+name,type=Path)
    parser.add_argument('--verify-root',type=Path,help='Read-only media directory for verification')
    args = parser.parse_args()
    if args.verify_root:
        if not args.verify:
            parser.error('--verify-root requires --verify')
        global MEDIA
        MEDIA = args.verify_root.resolve()
    settings = PRIVATE/'local.json'
    profile = load(settings) if settings.is_file() else {}
    profile.update({k:str(v.resolve()) for k,v in vars(args).items() if isinstance(v,Path)})
    PRIVATE.mkdir(exist_ok=True)
    with (PRIVATE/'collect.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return process(profile,args)


if __name__ == '__main__':
    sys.exit(main())
