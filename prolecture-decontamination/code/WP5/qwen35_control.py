"""Use the shared WP4 score and WP5 training functions with the Qwen3.5 backend."""
import fcntl
import importlib.util
import json
from pathlib import Path
import random

import numpy as np
from PIL import Image


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def targets(model):
    layers = model.model.language_model.layers
    indices = [i for i in range(len(layers) - 8, len(layers))
               if hasattr(layers[i], 'self_attn')]
    if indices != [27, 31]:
        raise RuntimeError(f'Unexpected full attention layers {indices}')
    return indices


def run_control(args, root, out, backend, protocol, sha):
    source = Path(__file__).resolve().parent
    t = protocol(root)
    c = load(source / 'control.py')
    lora = load(source / 'lora.py')
    confidence = load(source.parent / 'WP4/confidence.py')
    out.mkdir(parents=True, exist_ok=True)

    def read(path):
        return json.loads(path.read_text())

    def guard(path, value):
        if path.exists() and read(path) != value:
            raise RuntimeError(f'Changed inputs in {path}. Use a fresh --out.')
        t.dump(path, value)

    with (out / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        meta = dict(rank=8, layers=[27, 31], source=sha(Path(lora.__file__)),
                    control=sha(Path(c.__file__)), scoring=sha(Path(confidence.__file__)),
                    launcher=sha(Path(__file__)))
        if any(out.glob('synthetic_*.json')) and not all((out / f).is_file()
                for f in ('protocol.json', 'split.json', 'run.json')):
            raise RuntimeError('Unidentified cache. Use a fresh --out.')
        if (out/'protocol.json').exists() and read(out/'protocol.json') != meta:
            raise RuntimeError('Different WP5 code. Use a fresh --out.')
        torch, proc, model, tokens = backend(args, root, out)
        targets(model)
        guard(out / 'protocol.json', meta)
        # Both modules normally receive these bindings from the Qwen3-VL zipapp.
        for module in (confidence, lora):
            vars(module).update(torch=torch, proc=proc, model=model, tokens=tokens, t=t,
                                c=c, np=np, Image=Image, random=random, json=json,
                                guard=guard, read=read)
        lora.measure = confidence.measure
        lora.calibrate(out)
        print('DONE', out / 'wp5.json')
