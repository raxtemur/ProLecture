"""Check an isolated copy of the exact source export. Optionally rerun on an ML Space host."""
import argparse
import csv
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def require(test, why):
    if not test:
        raise SystemExit(why)


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def verify_replay(work):
    results = work/'runs/replay/wp345'
    summary = read(results/'summary.json')
    require(summary['generations']==711,'Unexpected temporal response count')
    ref = read(work/'reference/wp3.json')['benchmark']['total']
    for k in ('rank','alone','pixel','first','exact'):
        require(math.isclose(summary['benchmark']['total'][k][0],ref[k],abs_tol=1e-10),k)
    def table(path):
        with path.open(encoding='utf-8-sig', newline='') as f:
            return {(r['mode'],r['score']):r for r in csv.DictReader(f)}
    old, new = table(work/'reference/calibration.csv'), table(results/'calibration.csv')
    require(set(old)==set(new) and len(old)==16,'Unexpected calibration rows')
    for key in old:
        for field in old[key]:
            if field not in ('mode','score'):
                require(math.isclose(float(old[key][field]),float(new[key][field]),abs_tol=1e-8),
                        f'Calibration differs at {key} {field}')
    print('Reference checks passed for WP3 and all 16 WP5 calibration rows.',flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lab',type=Path,help='Path to the populated lab project')
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument('--archive-only',action='store_true',help='Use saved results without media or GPU')
    modes.add_argument('--gpu',action='store_true',help='GPU checks plus one video-only probe')
    modes.add_argument('--full',action='store_true',help='Fresh main Q/T/S, paired probe, temporal and LoRA runs')
    args=parser.parse_args()
    require(__debug__,'Use Python without -O')
    require(sys.version_info>=(3,11),'Use Python 3.11 or newer')
    if (args.gpu or args.full or args.archive_only) and not args.lab:
        parser.error('This mode requires --lab DIR')
    os.umask(0o077)
    os.environ.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',HF_HUB_OFFLINE='1',PYTHONDONTWRITEBYTECODE='1')
    subprocess.run([sys.executable,'tools/export_code.py'],cwd=ROOT,check=True)
    work=Path(tempfile.mkdtemp(prefix='check-',dir=ROOT/'runs'))
    print('Isolated working directory',work,flush=True)
    with zipfile.ZipFile(ROOT/'runs/prolecture-source.zip') as archive:
        archive.extractall(work)
    log=work/'preflight.log'
    def step(*parts):
        line='python '+' '.join(str(x) for x in parts)
        print(line,flush=True)
        with log.open('a',encoding='utf-8') as f:
            print(line,file=f,flush=True)
            result=subprocess.run([sys.executable,'-u',*parts],cwd=work,stdout=f,stderr=subprocess.STDOUT)
        if result.returncode:
            print(log.read_text(errors='replace')[-1700:])
            raise SystemExit(f'FAILED. See {log}')
    def run(*parts):
        step('run.py',*parts)
    step('-m','compileall','-q','code','tools','tests','run.py','qwen35_probe.py')
    step('-m','unittest','discover','-s','tests','-v')
    step('code/WP3/probe64/test_probe.py')
    run('summary')
    run('toy')
    print('PUBLIC CHECKS OK',flush=True)
    if args.lab:
        lab=args.lab.resolve()
        private=lab/'private'
        for name in ['long/conditions64.json','vendor/spectra/__init__.py','grades/prolecture_review.csv',
                     'results/wp36_results.zip','wp1/references.json','wp2/audit/summary.json']:
            require((private/name).is_file(),f'Missing lab input {private/name}')
        # A separate writable private directory keeps audit logs away from the original run.
        target=work/'private'
        target.mkdir()
        for name in ['vendor','checks','wp1','wp2','long','grades','results']:
            (target/name).symlink_to(private/name,target_is_directory=True)
        for name in ['local.json','inventory.json']:
            if (private/name).is_file():
                shutil.copyfile(private/name,target/name)
        step('code/WP3/probe64/test_probe.py')
        step('tools/test_lab.py')
        run('replay')
        verify_replay(work)
        run('title','--check')
        run('retry','--check')
        run('followup','--check')
        run('probe64','--stage','plan')
        print('ARCHIVE REPLAY OK',flush=True)
        if not args.archive_only:
            media=lab/'media'
            require((media/'videos').is_dir(),f'Missing {media}/videos. Run the lab collector first.')
            step('tools/collect.py','--verify','--verify-root',str(media))
            for name in ['videos','annotations','bundles','long_bench_av_v1']:
                (work/'media'/name).symlink_to(media/name,target_is_directory=True)
            # WP1 uses the real directory root to preserve relative file names in the audit.
            run('wp1','--root',str(media),'--out',str(work/'runs/WP1'))
            with zipfile.ZipFile(work/'runs/WP1/manim_play_audit.zip') as archive:
                audit=json.loads(archive.read('summary.json'))['all_merged']
            baseline=read(private/'wp2/audit/summary.json')['all_merged']
            for field in ('sources','tasks','validated','subsets','source_ids_with_public_match','primary_on_matched_sources'):
                require(audit[field]==baseline[field],f'WP1 drift in {field}')
            run('text','--check')
            print('MEDIA AND WP1–WP2 INPUTS OK',flush=True)
        if args.gpu or args.full:
            run('check')
            run('probe64','--stage','run','--limit','1')
            print('GPU SMOKE TEST OK',flush=True)
        if args.full:
            run('text')
            run('retry','--fresh')
            run('title','--mode','prolecture')
            run('probe64','--stage','run')
            run('video-all')
            step('code/verify_results.py','runs/WP45/wp36_results.zip','runs/fresh-verification')
            fresh=read(work/'runs/fresh-verification/summary.json')
            require(fresh['generations']==711,'Window count changed. Check decoder and source files.')
            require(read(work/'runs/WP3/selection.json')==read(work/'manifests/selection.json'),
                    'Frame selection changed. Inspect the new output before comparison.')
            print('FRESH RUN OK. New open-ended responses still need independent grading.')
    print('PASS. Log',log)


if __name__=='__main__':
    main()
