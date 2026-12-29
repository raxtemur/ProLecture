"""Public regressions for the source distribution. No benchmark answers or model required."""
import hashlib
import itertools
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'tools'))
sys.path.insert(0,str(ROOT/'code/WP3'))
sys.path.insert(0,str(ROOT/'code/WP5'))
import control
import temporal
import run
from unittest.mock import patch


class ProtocolTests(unittest.TestCase):
    def test_scoring_all_permutations(self):
        for p in itertools.permutations('ABCD'):
            gold = ''.join(p)
            self.assertEqual(temporal.pair(gold,gold),1)
            self.assertEqual(temporal.pair(gold[::-1],gold),0)
            self.assertEqual(temporal.parse('Answer: '+' → '.join(p),'rank'),gold)
        self.assertEqual(temporal.parse('AABB','rank'),'')
        self.assertEqual(temporal.pair('', 'ABCD'),0)

    def test_pixels(self):
        x = np.empty((7,288,512,3),dtype=np.uint8)
        x[:] = np.array([0,5,10,40,20,50,30],dtype=np.uint8)[:,None,None,None]
        self.assertEqual(temporal.visual(x), ('BDAC','B'))

    def test_frozen_split(self):
        self.assertEqual(json.loads(json.dumps(control.split())),
                         json.loads((ROOT/'manifests/synthetic_split.json').read_text()))
        self.assertEqual(control.auc([1,1],[1,1]),0.5)

    def test_transcript_boundary(self):
        text = runpy.run_path(str(ROOT/'code/WP2/text.py'))
        cues = text['parse_cues']({'transcript':[
            {'start':2,'end':3.01,'text':'future'},
            {'start':1,'end':3,'text':'visible'},
            {'start':0,'end':0,'text':'discard'}]})
        selected = text['prefix_text']([x for x in cues if x[1]<=3])
        self.assertEqual(selected,'visible')

    def test_order_and_confidence(self):
        with tempfile.TemporaryDirectory() as td, patch.object(run,'RUN',Path(td)):
            build = run.build()
            with zipfile.ZipFile(build/'wp45.zip') as kit:
                self.assertEqual(kit.read('wp3_temporal.zip'),(build/'wp3.zip').read_bytes())
            driver=runpy.run_path(str(build/'wp45.zip'))
            m=driver['stats']([2000,2001,2000,2000],'B')
            self.assertEqual(m['hit'],1)
            self.assertAlmostEqual(sum(m['probs']),1)
            self.assertAlmostEqual(m['logp'],np.log(m['probs'][1]))
            row=control.split()[0]
            target=driver['experiment_data'](row)[3+'ABCD'.index(row['gold'])]
            np.testing.assert_array_equal(target,control.frames(row)[3+row['order'][0]])

    def test_resume_duplicate(self):
        with tempfile.TemporaryDirectory() as td, patch.object(run,'RUN',Path(td)):
            out=Path(td)
            package=run.build()/'wp3.zip'
            (out/'run.json').write_text(json.dumps({'package_sha256':temporal.digest(package)}))
            selection=json.loads((ROOT/'manifests/selection.json').read_text())
            (out/'selection.json').write_text(json.dumps(selection))
            rows=[dict(key=q['key'],mode=mode,answer=answer,raw=answer,rgb_sha256=q['rgb_sha256'])
                  for entry in selection.values() for q in entry['accepted']
                  for mode,answer in [('first',q['gold'][0]),('rank',q['gold']),('alone',q['gold'])]]
            journal=out/'generations.jsonl'
            def call(last):
                journal.write_text(''.join(json.dumps(x)+'\n' for x in rows+[last]))
                return subprocess.run([sys.executable,str(package),'--out',str(out),'--report'],
                                      text=True,capture_output=True)
            test=call(rows[0])
            self.assertEqual(test.returncode,0,test.stderr)
            with zipfile.ZipFile(out/'wp3_results.zip') as kit:
                self.assertEqual(len(kit.read('generations.jsonl').splitlines()),711)
            self.assertEqual(len(journal.read_text().splitlines()),712)
            test=call(dict(rows[0],raw='conflict'))
            self.assertNotEqual(test.returncode,0)
            self.assertIn('Conflicting cached answers',test.stderr)

    @unittest.skipUnless(shutil.which('ffmpeg'),'FFmpeg required')
    def test_decode_and_restore(self):
        import collect
        with tempfile.TemporaryDirectory() as td:
            root=Path(td).resolve()
            video=root/'videos/sample/sample.mp4'
            video.parent.mkdir(parents=True)
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=128x72:rate=4',
                            '-t','12','-c:v','mpeg4',str(video)],check=True)
            images=temporal.decode('ffmpeg',video,0)
            self.assertEqual(images.shape,(20,288,512,3))
            expected=images[[0,1,2,6,3,5,4]]
            q=dict(video='sample',indices=list(range(7)),gold='BDCA',start=0,key='sample',
                   rgb_sha256=hashlib.sha256(expected.tobytes()).hexdigest())
            dest=root/'cache.npz'
            with patch.object(collect,'MEDIA',root):
                collect.restore(q,dest)
            np.testing.assert_array_equal(collect.validate_frame(dest,q),expected)


if __name__ == '__main__':
    unittest.main()
