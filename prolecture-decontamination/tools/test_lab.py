"""Regression tests restricted to the frozen lab input files. No live model needed."""
import io
import json
from pathlib import Path
import runpy
import tempfile
import unittest
import zipfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
LAB = ROOT/'private'


@unittest.skipUnless((LAB/'results/wp36_results.zip').is_file(), 'Lab data required')
class LabTests(unittest.TestCase):
    def test_exact_source_overlap(self):
        audit=runpy.run_path(str(ROOT/'code/WP1/audit.py'))
        refs=json.loads(audit['read_ref']('references.json'))
        ids=set(json.loads((ROOT/'manifests/selection.json').read_text()))
        matches=audit['match_vidchapters'](ids,refs)
        self.assertEqual({k:v[0] for k,v in matches.items()},
                         {'3d6DsjIBzJ4':'train','e50Bj7jn9IQ':'train'})
        proof=ids.intersection(i for q in refs['proof'].values() for i in q['ids'])
        self.assertEqual(len(proof),3)
        self.assertEqual(len(proof|set(matches)),4)

    def test_fresh_limit_selection(self):
        retry=runpy.run_path(str(ROOT/'code/WP2/retry.py'))
        source=LAB/'results/wp2_prolecture_results.zip'
        with zipfile.ZipFile(source) as z:
            files={name:z.read(name) for name in z.namelist()}
        gens=[json.loads(line) for line in files['generations.jsonl'].splitlines()]
        self.assertEqual(sum(r['limit_reached'] for r in gens),332)
        # Simulate one shorter generation in a fresh run and check that limits are recomputed.
        next(r for r in gens if r['limit_reached']).update(output_tokens=255, limit_reached=False)
        files['generations.jsonl']=''.join(json.dumps(r)+'\n' for r in gens).encode()
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'fresh.zip'
            with zipfile.ZipFile(path,'w') as archive:
                for k,v in files.items():
                    archive.writestr(k,v)
            with self.assertRaises(ValueError):
                retry['read_source'](path)
            with patch.dict(retry['read_source'].__globals__,ROOT=LAB/'results'):
                data=retry['read_source'](path,fresh=True)
            self.assertEqual(sum(r['limit_reached'] for r in data[2].values()),331)

    def test_scoring_current_source(self):
        with zipfile.ZipFile(LAB/'results/wp36_results.zip') as archive:
            with zipfile.ZipFile(io.BytesIO(archive.read('wp3_results.zip'))) as wp3:
                gens=[json.loads(r) for r in wp3.read('generations.jsonl').splitlines()]
                sel=json.loads(wp3.read('selection.json'))
            self.assertEqual(sel,json.loads((ROOT/'manifests/selection.json').read_text()))
            temporal=runpy.run_path(str(ROOT/'code/WP3/temporal.py'))
            self.assertEqual(len(gens),711)
            for x in gens:
                self.assertEqual(temporal['parse'](x['raw'],x['mode']),x['answer'])
            control=runpy.run_path(str(ROOT/'code/WP5/control.py'))
            expected=json.loads((ROOT/'reference/wp5.json').read_text())
            for mode in ('base','qa','caption','text'):
                rows=json.loads(archive.read(f'synthetic_{mode}.json'))
                self.assertEqual(len(rows),400)
                if mode=='base':
                    baseline=rows
                for row,b in zip(rows,baseline):
                    row['change']=row['nat_logp']-b['nat_logp']
                for score in ('nat_logp','delta','delta_H','change'):
                    result=control['evaluate'](rows,score)
                    self.assertAlmostEqual(result['auc'],expected[mode][score]['auc'])
                    for fpr in ('0.01','0.05'):
                        self.assertEqual(result[fpr],expected[mode][score][fpr])


if __name__=='__main__':
    unittest.main(verbosity=2)
