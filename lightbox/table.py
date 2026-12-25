"""What lies on the table, in millimetres.

Every photograph is on a format of its own, and all of them lie on the table at one scale: a 4x5 sheet really is eleven times
the area of a 35 mm frame. Left alone, a photograph gets the format of its shape and stays whole. The one exception is 35 mm,
which has a single gate, 24x36: squarer photographs put there are cropped to 3:2 round what matters in them. A format asked
for by name crops to its own proportions the same way.
"""
import math
import random
import zlib
from dataclasses import dataclass, field
from itertools import groupby

# Perforated 35 mm film as cut and punched: SMPTE ST 139, table 1 (KS perforation, long pitch).
WIDE, PERF, HOLE, EDGE, FILLET = 34.975, 4.75, (1.981, 2.794), 2.01, .51
ROLL = 61.5                                          # 120 film
SHEET = 125.3, 99.5                                  # a 4x5 inch sheet as cut: measured ones are a little under nominal
# name -> kind of film, image across it, image along it. Roll-film gates differ by a millimetre or two between cameras.
FORMATS = {'135': ('135', 24, 36), '645': ('120', 56, 42), '66': ('120', 56, 56), '67': ('120', 56, 69), '69': ('120', 56, 84), '4x5': ('4x5', 94, 119)}


@dataclass
class Frame:
    photo: dict
    x: float             # gate centre in the item's own coordinates, where film always runs along x
    y: float
    w: float             # as the photograph is seen upright
    h: float
    crop: tuple = (0.0, 0.0, 1.0, 1.0)      # the part of the photograph the gate took: left, top, width, height
    turn: int = 0        # -90 when the camera held the film the other way: a 6x4.5 landscape, a 35 mm portrait

    @property
    def gate(self):
        """Size along and across the film."""
        return (self.h, self.w) if self.turn else (self.w, self.h)


@dataclass
class Item:
    kind: str            # 135 | 120 | 4x5 | slide | print
    w: float
    h: float
    frames: list
    x: float = 0.0
    y: float = 0.0
    rot: float = 0.0
    seed: int = 0
    lift: float = 0.0    # film is springy: it never lies quite on the glass
    lean: tuple = (0.0, 0.0)

    @property
    def box(self):
        """Width and height on the table, before the small random turn."""
        return (self.h, self.w) if any(f.turn for f in self.frames) else (self.w, self.h)


@dataclass
class Table:
    items: list
    w: float
    h: float
    where: dict = field(default_factory=dict)        # file -> (item, frame)

    def spot(self, file):
        """World centre, size and roll of a photograph."""
        it, f = self.where[file]
        a = math.radians(it.rot)
        return (it.x + f.x * math.cos(a) - f.y * math.sin(a), it.y + f.x * math.sin(a) + f.y * math.cos(a), f.w, f.h, it.rot + f.turn)


    def within(self, file, x, y):
        """A point of the photograph as a point of its frame, 0 to 1."""
        l, t, w, h = self.where[file][1].crop
        return min(1, max(0, (x - l) / w)), min(1, max(0, (y - t) / h))


def native(p):
    """The format a photograph would have been shot on, going by its shape."""
    a = p['width'] / p['height']
    long = max(a, 1 / a)
    return '135' if long >= 1.42 else '645' if long >= 1.28 else '67' if long >= 1.12 else '66'


def _roll(p):
    f = native(p)
    return f if f != '135' else '69'


def _crop(p, kind):
    """The part of the photograph inside the gate: centred, then moved only as far as faces and focus need."""
    a = p['width'] / p['height']
    long, fmt = max(a, 1 / a), p.get('format', '135')
    if kind == 'slide':
        want = 1.5 if 1.12 <= long < 2 else long
    elif kind == 'print' or fmt == '135' and long >= 2:              # XPan and wider run on along the film
        want = long
    else:
        _, across, along = FORMATS[fmt]
        want = max(along / across, across / along)
        if fmt != '135' and (abs(want / long - 1) < .045 or not p.get('asked')):
            want = long
    if abs(want / long - 1) < .007:
        return 0.0, 0.0, 1.0, 1.0
    want = want if a >= 1 else 1 / want
    w, h = min(1, want / a), min(1, a / want)
    i, size = (0, w) if w < 1 else (1, h)
    f = p.get('focus') or (.5, .5)
    marks = [(f[i] - .06, f[i] + .06)] + [(q[i] - .3 * q[i + 2], q[i] + 1.2 * q[i + 2]) for q in (() if p.get('aim') else p.get('faces') or ())]
    lo, hi = min(m[0] for m in marks), max(m[1] for m in marks)
    at = (1 - size) / 2
    at = (lo + hi - size) / 2 if hi - lo > size else min(max(at, hi - size), lo)
    at = min(max(at, 0.0), 1 - size)
    return (at, 0.0, w, 1.0) if i == 0 else (0.0, at, 1.0, h)


def _shape(p, kind):
    *_, w, h = _crop(p, kind)
    return p['width'] * w / (p['height'] * h)


def _gate(p):
    """Size along and across the film, and whether the film ran up and down behind the picture.

    35 mm: the short side spans the 24 mm between the perforations. 120: 56 mm across; 6x6, 6x7 and 6x9 lie along the
    film, but 6x4.5 (4:3, also the shape of a 44x33 sensor) stands across it, so its landscapes come on upright strips."""
    kind, across, _ = FORMATS[p['format']]
    a = _shape(p, kind)
    long = max(a, 1 / a)
    if p['format'] == '645':
        return across / long, across, a > 1
    return min(across * long, across * 3.2), across, a < 1


def _strip(photos):
    kind = FORMATS[photos[0]['format']][0]
    if kind == '4x5':
        return _sheet(photos[0])
    frames, x = [], 0.0
    lead = 0 if kind == '135' else 1.5
    x += lead
    for p in photos:
        along, across, turned = _gate(p)
        pitch = math.ceil((along + 1.2) / PERF) * PERF if kind == '135' else along + 4
        w, h = (across, along) if turned else (along, across)
        frames.append(Frame(p, x + pitch / 2, 0, w, h, _crop(p, kind), -90 if turned else 0))
        x += pitch
    x += lead
    for f in frames:
        f.x -= x / 2
    seed = zlib.crc32(photos[0]['file'].encode())
    r = random.Random(seed)
    lean = (r.uniform(-1.6, 1.6), r.uniform(-1.6, 1.6)) if len(photos) == 1 else (r.uniform(-.5, .5), 0)
    return Item(kind, x, WIDE if kind == '135' else ROLL, frames, seed=seed, lift=r.uniform(1.0, 2.4), lean=lean)


def _sheet(p):
    """Sheet film: one picture, a narrow rebate, notches in the edge."""
    along, across, turned = _gate(p)
    w, h = (across, along) if turned else (along, across)
    seed = zlib.crc32(p['file'].encode())
    r = random.Random(seed)
    return Item('4x5', *SHEET, [Frame(p, 0, 0, w, h, _crop(p, '4x5'), -90 if turned else 0)], seed=seed, lift=r.uniform(.8, 1.4), lean=(r.uniform(-.6, .6), r.uniform(-.6, .6)))


def _strips(photos, most):
    """Cut the rolls into strips; a strip holds pictures of one format, taken with the camera held one way."""
    runs = {}
    for p in photos:
        runs.setdefault((p['format'], _gate(p)[2]), []).append(p)
    return [_strip(r[i:i + most(f)]) for (f, _), r in runs.items() for i in range(0, len(r), most(f))]


def _window(a):
    """Openings that mounts are really sold with, each about 1 mm inside its film gate: 24x36, square, panorama."""
    long = max(a, 1 / a)
    w, h = (37, 37) if long < 1.12 else (23 * long, 23) if long <= 34.2 / 23 else (34.2, 34.2 / long)
    return (w, h) if a >= 1 else (h, w)


def _single(p, kind):
    a = _shape(p, kind)
    if kind == 'slide':
        w, h = _window(a)
        k = min(w / a, h)                                            # the photograph's own shape, inside that opening
        return Item('slide', 50, 50, [Frame(p, 0, 0, k * a, k, _crop(p, kind))], seed=zlib.crc32(p['file'].encode()))
    area = 78 * 104                                                # prints share an area, so none shouts
    w = math.sqrt(area * a)
    w, h = w, w / a
    return Item('print', w, h, [Frame(p, 0, 0, w, h)], seed=zlib.crc32(p['file'].encode()))


def _rows(items, per, gap):
    rows = [items[i:i + per] for i in range(0, len(items), per)]
    span = lambda r: sum(i.box[0] for i in r) + gap[0] * (len(r) - 1)
    y, wide = 0.0, max(map(span, rows))
    for r in rows:
        h, x = max(i.box[1] for i in r), -span(r) / 2
        for it in r:
            it.x, it.y = x + it.box[0] / 2, y + h / 2
            x += it.box[0] + gap[0]
        y += h + gap[1]
    y -= gap[1]
    for it in items:
        it.y -= y / 2
    return wide, y


def _pack(items, width, gap):
    """Mixed sizes: big pieces first, in rows no wider than `width`; small ones stand on each other beside a tall one."""
    rows = []
    for it in sorted(items, key=lambda i: -i.box[1]):
        w, h = it.box
        for r in rows:
            col = next((c for c in r['cols'] if c['h'] + gap[1] + h <= r['h'] and w <= c['w'] + 1), None)
            if col or r['w'] + gap[0] + w <= width:
                if not col:
                    col = {'w': w, 'h': -gap[1], 'its': []}
                    r['cols'].append(col)
                    r['w'] += gap[0] + w
                col['its'].append(it)
                col['h'] += gap[1] + h
                break
        else:
            rows.append({'w': w, 'h': h, 'cols': [{'w': w, 'h': h, 'its': [it]}]})
    wide, y = max(r['w'] for r in rows), 0.0
    for r in rows:
        x = -r['w'] / 2
        for c in r['cols']:
            top = y + (r['h'] - c['h']) / 2
            for it in c['its']:
                it.x, it.y = x + c['w'] / 2, top + it.box[1] / 2
                top += it.box[1] + gap[1]
            x += c['w'] + gap[0]
        y += r['h'] + gap[1]
    y -= gap[1]
    for it in items:
        it.y -= y / 2
    return wide, y


def _line(photos, kind):
    """One row in viewing order, so the next picture is always the neighbour."""
    if kind != 'film':
        items = [_single(p, kind) for p in photos]
    else:
        items = []
        for (f, turned), run in groupby(photos, lambda p: (p['format'], _gate(p)[2])):
            run, most = list(run), 1 if turned or f == '4x5' else 5 if f == '135' else 3
            items += [_strip(run[i:i + most]) for i in range(0, len(run), most)]
    wide, high = _rows(items, len(items), ({'slide': 12, 'print': 40}.get(kind) or (8 if all(i.kind == '135' for i in items) else 10), 0))
    rng = random.Random(zlib.crc32(photos[0]['file'].encode()))
    for it in items:
        it.y = 0.0
        if kind != 'print':                                          # laid by hand, against a ruler
            it.y, it.rot = rng.uniform(-.6, .6), rng.uniform(-.5, .5)
    return items, wide, high


def lay(photos, medium, arrange, aspect, formats=None):
    """`line` is a single row, `sheet` everything at once, roll film cut into single frames. Otherwise try every way to cut
    and lay the photographs; keep the one whose outline is closest to the screen's. `formats`: file -> a name in FORMATS."""
    medium = medium.removesuffix('-negative').replace('negative', 'film')
    kind = {'slides': 'slide', 'print': 'print'}.get(medium, 'film')
    rule = {'135': lambda p: '135', '120': _roll}.get(medium, native)
    asked = formats or {}
    photos = [{**p, 'format': asked.get(p['file']) or rule(p), 'asked': p['file'] in asked} for p in photos]
    if arrange == 'line':
        items, w, h = _line(photos, kind)
        return _table(items, w, h)
    strips = kind == 'film'
    kinds = {FORMATS[p['format']][0] for p in photos} if strips else {kind}
    size = 'mixed' if len({p['format'] for p in photos}) > 1 and strips else kinds.pop()
    gap = {'135': (9, 7), '120': (11, 9), '4x5': (14, 12), 'mixed': (12, 10), 'slide': (9, 9), 'print': (46, 46)}[size]
    if arrange == 'loose':
        gap = tuple(g * 1.6 for g in gap)
    single = arrange in ('loose', 'sheet')
    cuts = [1] if not strips or size in ('120', '4x5') and single else range(1, (6 if size in ('135', 'mixed') else 4) + 1)

    def build(cut, per):
        items = _strips(photos, lambda f: cut if f == '135' else 1 if f == '4x5' or single else min(cut, 4)) if strips else [_single(p, kind) for p in photos]
        if size == 'mixed':
            whole = sum((i.box[0] + gap[0]) * (i.box[1] + gap[1]) for i in items)
            w, h = _pack(items, max(max(i.box[0] for i in items), math.sqrt(whole * aspect) * (.7 + .8 * per / len(photos))), gap)
        else:
            w, h = _rows(items, per, gap)
        fill = sum(i.w * i.h for i in items) / (w * h)
        return abs(math.log(w / h / aspect)) + .8 * (1 - fill) + .16 * (max(cuts) - cut), items, w, h
    tries = [build(c, n) for c in cuts for n in range(1, len(photos) + 1)]
    _, items, w, h = min(tries, key=lambda b: b[0])

    rng = random.Random(zlib.crc32(photos[0]['file'].encode()))
    for it in items:
        if strips and arrange != 'loose':
            it.x += rng.uniform(-0.8, 0.8)
            it.y += rng.uniform(-0.8, 0.8)
            it.rot = rng.uniform(-0.3, 0.3)
        elif arrange == 'loose':
            reach = 9.0 if len(it.frames) == 1 and kind != 'print' else 3.0
            it.rot = rng.uniform(-reach, reach)
            it.x += rng.uniform(-1, 1) * 4.5
            it.y += rng.uniform(-1, 1) * 4.5
        elif kind == 'slide':
            it.rot = rng.uniform(-0.5, 0.5)
    pad = {'135': 17, '120': 24, '4x5': 30, 'mixed': 19, 'slide': 22, 'print': 60}[size]
    w, h = w + 2 * pad, h + 2 * pad
    w, h = max(w, h * aspect), max(h, w / aspect)
    return _table(items, w, h)


def _table(items, w, h):
    t = Table(items, w, h)
    for it in items:
        if any(f.turn for f in it.frames):
            it.rot += 90
        for f in it.frames:
            t.where[f.photo['file']] = (it, f)
    return t
