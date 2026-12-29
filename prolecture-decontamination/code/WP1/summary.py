"""Recompute the roster, overlaps and task-level denominators without private inputs."""
import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def table(name):
    with (ROOT / 'manifests' / name).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def require(ok, message):
    if not ok:
        raise ValueError(message)


def main():
    roster = table('videos.csv')
    lectures = table('lectures.csv')
    tasks = table('text_scores.csv')
    all_ids = {row['youtube_id'] for row in roster}
    main_ids = {row['youtube_id'] for row in roster if row['scope'] == 'benchmark'}
    require(len(roster) == len(all_ids) == 38, 'Video roster')
    require(len(lectures) == len(main_ids) == 34, 'Benchmark population')
    require(main_ids == {row['youtube_id'] for row in lectures} ==
            {row['youtube_id'] for row in tasks}, 'Lecture IDs do not agree')
    require(len({x['task_id'] for x in tasks}) == len(tasks) == 289, 'Task IDs')
    require(sum(int(x['windows']) for x in tasks) == 309, 'Required windows')
    vc = {x['youtube_id'] for x in lectures if x['vidchapters'] == 'train'}
    pn = {x['youtube_id'] for x in lectures if x['proof_news'] == 'match'}
    primary = [x for x in tasks if x['subset'] == 'primary']
    overlap = sum(x['youtube_id'] in vc | pn for x in primary)
    require((len(vc), len(pn), len(vc | pn), overlap) == (2, 3, 4, 29), 'Overlap')
    print(f'WP1   VidChapters {len(vc)}, Proof News {len(pn)}, union {len(vc | pn)}/34 lectures, {overlap}/243 tasks')
    for group, expected in [('primary', (243, 8, 11, 79)), ('blind_baseline', (46, 6, 7, 26))]:
        sample = [x for x in tasks if x['subset'] == group]
        scores = tuple(sum(int(x[k]) for x in sample) for k in ('q','title_hit','sub'))
        require((len(sample), *scores) == expected, 'Unexpected Q/T/S scores')
        print(f'WP2   {group} Q/T/S {scores} of {len(sample)}')
    selection = json.loads((ROOT / 'manifests/selection.json').read_text())
    require(set(selection) == all_ids, 'Frame selection IDs')
    windows = [q for vid in selection for q in selection[vid]['accepted']]
    require(len(windows) == len({x['key'] for x in windows}) == 237, 'Selection size')
    require(sum(x['video'] in main_ids for x in windows) == 210, 'Main windows')
    print('WP3   210 benchmark windows and 27 additional windows')
    split = json.loads((ROOT / 'manifests/synthetic_split.json').read_text())
    require(Counter(x['split'] for x in split) == {'train':200,'cal':100,'test':100}, 'Split')
    require(all(x['gold'] == 'ABCD'[x['shown'].index(x['order'][0])] for x in split), 'Gold label')
    print('WP5   400 synthetic scenes, labels and splits checked')


if __name__ == '__main__':
    main()
