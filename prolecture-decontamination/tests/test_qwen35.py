"""Small regressions that need no weights, media or private prompts."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT, ROOT/'code/WP3', ROOT/'code/WP5'):
    sys.path.insert(0, str(folder))
import qwen35_probe as probe
import qwen35_control
from retry_rank import retry
from verify_prolecture_wp5 import original_split


class Qwen35Test(unittest.TestCase):
    def test_split(self):
        self.assertEqual(list(original_split()), probe.read(ROOT/'manifests/synthetic_split.json'))

    def test_hybrid_layers(self):
        layers = [SimpleNamespace() for _ in range(32)]
        for idx in (3, 27, 31):
            layers[idx].self_attn = object()
        model = SimpleNamespace(model=SimpleNamespace(language_model=SimpleNamespace(layers=layers)))
        self.assertEqual(qwen35_control.targets(model), [27, 31])
        layers[30].self_attn = object()
        with self.assertRaises(RuntimeError):
            qwen35_control.targets(model)

    def test_direct_template(self):
        class Processor:
            tokenizer = object()

            def apply_chat_template(self, *args, **kwargs):
                return '</think>' if kwargs['enable_thinking'] is False else ''
        processor = Processor()
        direct = probe.Direct(processor)
        self.assertIs(direct.tokenizer, processor.tokenizer)
        self.assertEqual(direct.apply_chat_template([]), '</think>')

    def test_retry_uses_only_truncated_answers(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            windows, calls = [], []
            for key, raw, parsed, cap in [('ok','ABCD','ABCD',False),
                                         ('list','Candidate A, Candidate C, Candidate D, Candidate B','',False),
                                         ('bad','Context, Candidate C, Candidate A, Candidate B','',False),
                                         ('cut','Explanation','',True)]:
                q = dict(key=key, video='sample', gold='ACDB', rgb_sha256='foo')
                windows.append(q)
                row = dict(raw=raw, answer=parsed, capped=cap, output_tokens=24, prompt_hash='prompt')
                probe.save(out/'video_cache'/(key+'.json'),
                           dict(key=key, sha='foo', gold='ACDB', answers=dict(rank=row)))
            def generate(engine, inputs, limit):
                calls.append((inputs, limit))
                return dict(raw='Explanation continued', output_tokens=128, capped=True)
            mod = SimpleNamespace(encode=lambda proc, frame, mode: (frame, 'prompt'), parse=lambda *_: '')
            for _ in range(2):
                retry(out, {'sample': {'scope':'benchmark'}}, windows, mod, lambda: (None, None),
                      lambda q: q['key'], generate, probe.read, probe.save)
            self.assertEqual(calls, [('cut', 128)])
            rows = probe.table((out/'wp3_rank_128/WP3_Qwen35_audit_44.csv').read_bytes())
            self.assertEqual([r['parsed_order'] for r in rows], ['ACDB', '', ''])
            self.assertEqual(rows[0]['correct_pairs'], '6')

    def test_refuse_changed_protocol(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            probe.save(out/'protocol.json', {'rank': 4})
            with self.assertRaisesRegex(RuntimeError, 'Different WP5'):
                qwen35_control.run_control(None, ROOT, out, None, probe.protocol, probe.sha)
