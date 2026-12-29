"""Run from a checkout. All outputs live under runs/, never in the frozen archives."""
import io
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CODE = ROOT / 'code'
RUN = ROOT / 'runs'
PRIVATE = ROOT / 'private'


def execute(program, *args, cwd=ROOT):
    subprocess.run([sys.executable, str(program), *map(str, args)], check=True, cwd=cwd)


def zip_bytes(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, 'w') as package:
        for name, body in sorted(files.items()):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            package.writestr(info, body, compress_type=zipfile.ZIP_DEFLATED)
    return stream.getvalue()


def build():
    """Retain the original zipapp protocol checks across independent WP3 and WP4 runs."""
    path = RUN / 'build'
    path.mkdir(parents=True, exist_ok=True)
    temporal = (CODE / 'WP3/temporal.py').read_bytes()
    wp3 = zip_bytes({'__main__.py':temporal,
                     'videos.csv':(ROOT/'manifests/videos.csv').read_bytes(),
                     'README.md':b'WP3. Run through run.py. See METHODS.md in the repository.'})
    stages = '\n\n'.join((CODE / name).read_text() for name in ['WP4/confidence.py','WP5/lora.py'])
    driver = (CODE/'driver.py').read_text().replace('# STAGE FUNCTIONS', stages)
    compile(driver, 'wp45', 'exec')
    combined = zip_bytes({'__main__.py':driver, 'temporal.py':temporal,
                          'wp3_temporal.zip':wp3, 'control.py':(CODE/'WP5/control.py').read_bytes()})
    for file, contents in [('wp3.zip',wp3),('wp45.zip',combined)]:
        target = path / file
        if not target.exists() or target.read_bytes() != contents:
            temp = target.with_suffix('.tmp')
            temp.write_bytes(contents)
            temp.replace(target)
    return path


def replay():
    execute(CODE/'WP1/summary.py')
    execute(CODE/'WP2/paired.py')
    folder = RUN/'replay/pairs'
    folder.mkdir(parents=True, exist_ok=True)
    for name in ('videos.csv','qwen_wp2_paired_results.csv','comparison64.csv','responses.zip','tasks_QTS.csv'):
        shutil.copyfile(PRIVATE/'checks'/name, folder/name)
    execute(CODE/'WP3/pairs.py', cwd=folder)
    execute(CODE/'verify_results.py', PRIVATE/'results/wp36_results.zip', RUN/'replay/wp345')
    print('REPLAY OK')


def main():
    if not __debug__:
        raise SystemExit('Run without -O. This protocol requires assertions.')
    os.chdir(ROOT)
    config = PRIVATE/'local.json'
    if config.exists():
        for key, value in json.loads(config.read_text()).items():
            if key in ['QWEN_MODEL','ASR_MODEL']:
                os.environ.setdefault(key, value)
    os.environ.setdefault('QWEN_MODEL',str(ROOT/'models/Qwen3-VL-8B-Instruct'))
    os.environ.setdefault('HF_HUB_OFFLINE','1')
    os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
    direct = {'summary':'WP1/summary.py', 'wp1':'WP1/audit.py', 'text':'WP2/text.py',
              'title':'WP2/title','followup':'WP2/followup','retry':'WP2/retry.py',
              'question':'WP2/question_only.py','asr':'WP2/subtitles.py',
              'probe64':'WP3/probe64/run.py','paired':'WP2/paired.py'}
    stages = {'wp4':'video','wp5':'control','check':'check','toy':'local','video-all':'all'}
    name, *args = sys.argv[1:] or ['help']
    if name == 'replay' and not (PRIVATE/'grades/prolecture_review.csv').is_file():
        raise SystemExit('Full replay requires the lab bundle. For the public checks run python tools/preflight.py.')
    if name in direct:
        execute(CODE/direct[name], *args)
    elif name == 'replay':
        replay()
    elif name == 'wp3':
        execute(build()/'wp3.zip', '--root', ROOT/'media','--out', RUN/'WP3', *args)
    elif name in stages:
        if name == 'wp4' and not (RUN/'WP3/wp3_results.zip').is_file():
            raise SystemExit('Complete python run.py wp3 first, or use video-all.')
        execute(build()/'wp45.zip', '--root', ROOT/'media', '--cache', RUN/'WP3',
                '--out', RUN/'WP45', '--stage', stages[name], *args)
    else:
        print('python run.py STAGE [options]\nStages:', *direct, 'replay wp3', *stages)
        if name not in ('help','-h','--help'):
            raise SystemExit(2)


if __name__ == '__main__':
    main()
