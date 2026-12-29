"""Supplementary retry of capped, unparsed contextual rankings only."""
import re
from itertools import combinations


def retry(out, data, windows, mod, engine_factory, frames, generate, read, save):
    folder = out / 'wp3_rank_128'
    audit, pending, results = [], [], []
    for q in windows:
        if data[q['video']]['scope'] != 'benchmark':
            continue
        key = q['key']
        item = read(out / 'video_cache' / (key + '.json'))
        if (item['key'], item['gold'], item['sha']) != (key, q['gold'], q['rgb_sha256']):
            raise ValueError(f'Cache mismatch at {key}')
        row = item['answers']['rank']
        if row['answer']:
            continue
        raw = row['raw'].strip()
        match = re.fullmatch(r'Candidate ([A-D])(?:, Candidate ([A-D])){3}', raw)
        order = ''.join(re.findall(r'Candidate ([A-D])', raw)) if match else ''
        if sorted(order) != list('ABCD'):
            order = ''
        status = 'complete_candidate_list' if order else 'invalid'
        if row['capped'] and not order:
            status = 'capped_no_order'
            pending.append((q, row))
        pairs = sum(order.index(a) < order.index(b) for a, b in combinations(q['gold'], 2)) if order else 0
        audit.append(dict(key=key, video=q['video'], gold=q['gold'], status=status,
                          parsed_order=order, tokens=row['output_tokens'], correct_pairs=pairs))
    if not pending:
        print('No pending retries.')
        return
    engine = engine_factory()
    for q, old in pending:
        key = q['key']
        inputs, digest = mod.encode(engine[1], frames(q), 'rank')
        if digest != old['prompt_hash']:
            raise ValueError(f'Changed prompt for {key}')
        path = folder / 'cache' / (key + '.json')
        if not path.exists():
            new = generate(engine, inputs, 128)
            save(path, dict(key=key, prompt_hash=digest, limit=128, **new, raw_24=old['raw'],
                            prefix_match=new['raw'].startswith(old['raw']), parsed=mod.parse(new['raw'], 'rank')))
        row = read(path)
        if (row['key'], row['prompt_hash'], row['limit'], row['raw_24']) != (key, digest, 128, old['raw']):
            raise ValueError(f'Changed retry cache for {key}')
        results.append(row)
    save(folder / 'WP3_Qwen35_audit_44.csv', audit)
    save(folder / 'retry_128.csv', results)
    print('Supplementary retries', len(results), folder)
