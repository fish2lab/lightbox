"""For the CPU fallback: photographs as memory-mapped mip levels. Every worker shares one copy, any zoom samples near 1:1."""
import json
import shutil
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import skia

from . import negative
from .scan import load


def _write(d, name, rgb):
    levels = []
    while True:
        h, w = rgb.shape[:2]
        f = d / f'{name}-{len(levels)}.raw'
        np.dstack([rgb, np.full((h, w), 255, np.uint8)]).tofile(f)
        levels.append([f.name, w, h])
        if max(w, h) <= 200:
            return levels
        rgb = cv2.resize(rgb, (max(1, w // 2), max(1, h // 2)), interpolation=cv2.INTER_AREA)


def _one(a):
    p, folder, d, side = a
    src = Path(folder) / p['file']
    key = [side, src.stat().st_mtime_ns, src.stat().st_size]
    meta = d / f"{p['n']}.json"
    if meta.exists() and (m := json.loads(meta.read_text(encoding='utf-8')))['key'] == key:
        return
    rgb = load(src, side)
    out = {'key': key}
    if p['negative']:
        out['neg'] = _write(d, f"{p['n']}n", rgb)
        rgb = negative.invert(rgb)
    out['pos'] = _write(d, f"{p['n']}p", rgb)
    meta.write_text(json.dumps(out), encoding='utf-8')


def prepare(photos, folder, out, sides, jobs=5):
    d = out / 'cache'
    d.mkdir(parents=True, exist_ok=True)
    need = sum((s ** 2 * 0.75 * 4 * 1.34) for s in sides.values())
    if shutil.disk_usage(d).free < need + 2e9:
        raise SystemExit(f'Needs about {need / 1e9:.1f} GB of free disk for the working copy. Free some space, or render at --size 1080.')
    with ProcessPoolExecutor(jobs) as ex:
        list(ex.map(_one, [(p, folder, d, sides[p['file']]) for p in photos]))
    return d


@lru_cache(None)
def _levels(d, n, kind):
    m = json.loads((Path(d) / f'{n}.json').read_text(encoding='utf-8'))
    out = []
    for f, w, h in m[kind]:
        a = np.memmap(Path(d) / f, np.uint8, 'r', shape=(h, w, 4))
        # skia borrows the memory without owning it, so the array is kept alongside for as long as the image
        out.append((w, h, skia.Image.fromarray(a, colorType=skia.kRGBA_8888_ColorType, copy=False), a))
    return out


class Mapped:
    def __init__(self, d):
        self.d = str(d)

    def get(self, p, kind, px):
        """The smallest level at least as wide as the pixels it will cover."""
        try:
            ls = _levels(self.d, p['n'], kind)
        except KeyError:
            return None, None
        return next((im for w, h, im, _ in reversed(ls) if w >= px * .98), ls[0][2]), skia.SamplingOptions(skia.FilterMode.kLinear)
