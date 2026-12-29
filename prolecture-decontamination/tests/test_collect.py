import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import collect


class MediaTests(unittest.TestCase):
    def test_inventory(self):
        items = list(collect.inputs({}))
        self.assertEqual(len(items),427)
        self.assertEqual(len({r[1] for r in items}),427)
        self.assertEqual(sum(r[0]=='frames' for r in items),237)
        self.assertEqual(sum(r[0]=='lecture' for r in items),38)
        self.assertEqual(sum(r[0]=='paired' for r in items),10)
        self.assertEqual(sum(r[0]=='sidecar' for r in items),72)

    def test_resume_corruption_and_missing_input(self):
        with tempfile.TemporaryDirectory() as td, redirect_stdout(io.StringIO()):
            root = Path(td).resolve()
            source = root/'source'
            target = root/'media/videos/clip.mp4'
            source.write_bytes(b'original')
            frames = np.zeros((7,288,512,3),dtype=np.uint8)
            archive = root/'x.npz'
            np.savez_compressed(archive,frames=frames)
            entry = dict(rgb_sha256=hashlib.sha256(frames.tobytes()).hexdigest(),key='x')
            records = [('lecture','videos/clip.mp4',source,collect.digest(source),8,None),
                       ('frames','frames/x.npz',archive,None,None,entry)]
            options = SimpleNamespace(verify=False,restore=False,plan=False)
            with patch.multiple(collect,ROOT=root,MEDIA=root/'media',PRIVATE=root,EXPECTED=dict(lecture=1,frames=1),inputs=lambda _:records):
                self.assertEqual(collect.process({},options),0)
                self.assertNotEqual(source.stat().st_ino,target.stat().st_ino)
                inode = target.stat().st_ino
                self.assertEqual(collect.process({},options),0)
                self.assertEqual(inode,target.stat().st_ino)
                source.unlink()
                archive.unlink()
                options.verify=True
                self.assertEqual(collect.process({},options),0)
                target.write_bytes(b'corrupt!')
                options.verify=False
                self.assertEqual(collect.process({},options),1)
                self.assertEqual(target.read_bytes(),b'corrupt!')
                target.unlink()
                self.assertEqual(collect.process({},options),1)
                self.assertFalse(target.exists())

    def test_bad_rgb(self):
        with tempfile.TemporaryDirectory() as td:
            a = Path(td)/'a.npz'
            np.savez_compressed(a,frames=np.zeros((7,288,512,3),dtype=np.uint8))
            with self.assertRaises(ValueError):
                collect.validate_frame(a,dict(key='sample',rgb_sha256='0'*64))

    def test_paths(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td).resolve()
            (d/'link').symlink_to(d)
            for name in ['../bad','/bad','link/bad']:
                with self.assertRaises(ValueError):
                    collect.safe_path(d,name)


if __name__ == '__main__':
    unittest.main()
