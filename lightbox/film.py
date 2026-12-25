"""The film: a plan and a table become a camera path and a cue list; any frame can be drawn on its own, in any process."""
import math
from bisect import bisect_right
from dataclasses import dataclass

import skia

from . import draw as D
from . import loupe
from . import style as S
from .motion import MOVES, Lens, View, clamp, glide, lerp, mix, smoother, spring
from .table import lay





@dataclass
class Shot:
    do: str
    t0: float
    t1: float
    a: View              # the hold drifts from a to b, so nothing ever quite stops
    b: View
    move: str
    spec: dict

    def drift(self, t):
        u = clamp((t - self.t0 + .8) / (self.t1 - self.t0 + 1.6))
        return mix(self.a, self.b, u)


def _middle(box):
    return [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]


def _turn(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def mosaic(aspects, W, H, g):
    """Two to four pictures, uncropped, in the arrangement that shows them largest."""
    def rows(rs):
        # justified rows of a common width w, height = sum((w - gaps) / sum(aspect))
        k = sum(1 / sum(aspects[i] for i in r) for r in rs)
        fixed = g * (len(rs) - 1) - sum(g * (len(r) - 1) / sum(aspects[i] for i in r) for r in rs)
        w = min(W, (H - fixed) / k)
        y, out = 0, {}
        for r in rs:
            h = (w - g * (len(r) - 1)) / sum(aspects[i] for i in r)
            x = 0
            for i in r:
                out[i] = [x, y, h * aspects[i], h]
                x += h * aspects[i] + g
            y += h + g
        return out, w, y - g

    def cols(cs):
        k = sum(1 / sum(1 / aspects[i] for i in q) for q in cs)
        fixed = g * (len(cs) - 1) - sum(g * (len(q) - 1) / sum(1 / aspects[i] for i in q) for q in cs)
        h = min(H, (W - fixed) / k)
        x, out = 0, {}
        for q in cs:
            w = (h - g * (len(q) - 1)) / sum(1 / aspects[i] for i in q)
            y = 0
            for i in q:
                out[i] = [x, y, w, w / aspects[i]]
                y += w / aspects[i] + g
            x += w + g
        return out, x - g, h
    n = list(range(len(aspects)))
    splits = [[n], [[i] for i in n]] + ([[n[:1], n[1:]], [n[:-1], n[-1:]]] if len(n) > 2 else []) + ([[n[:2], n[2:]]] if len(n) == 4 else [])
    best, w, h = max((f(s) for f in (rows, cols) for s in splits), key=lambda r: sum(b[2] * b[3] for b in r[0].values()))
    return [(b[0] - w / 2 + b[2] / 2, b[1] - h / 2 + b[3] / 2, b[2], b[3]) for b in (best[i] for i in n)]


class Film:
    def __init__(self, plan, photos, height, beats=None):
        self.plan, self.images = plan, None          # a renderer supplies the images
        aimed = {}
        for s in plan['shots']:                                      # a stated focus outranks what the scan guessed, also for the crop
            if s.get('photo') and (s.get('focus') or s.get('subject')):
                aimed.setdefault(s['photo'], s.get('focus') or _middle(s['subject']))
        self.by = {p['file']: {**p, 'focus': aimed[p['file']], 'aim': True} if p['file'] in aimed else p for p in photos}
        ax, ay = S.ASPECTS[plan['format']]
        self.asp = ax / ay
        short = height
        self.W, self.H = (round(short * self.asp / 2) * 2, short) if self.asp >= 1 else (short, round(short / self.asp / 2) * 2)
        self.fps = plan['fps']
        self.surface = S.SURFACES[plan['surface']]
        self.negative = plan['medium'].endswith('negative')
        self.line = plan['arrange'] == 'line'                      # one row, one rail
        shown = list(dict.fromkeys(f for s in plan['shots'] for f in [s.get('photo'), *s.get('photos', [])] if f))
        order = plan['order'] or self.line and shown or [p['file'] for p in photos]
        self.table = lay([self.by[f] for f in order], plan['medium'], plan['arrange'], self.asp, plan['formats'])
        missing = {f for s in plan['shots'] for f in [s.get('photo'), *s.get('photos', [])] if f} - set(self.table.where)
        if missing:
            raise SystemExit(f'Shots use photos left out of "order": {", ".join(sorted(missing))}')
        self.scale, self.eye, self.now, self.glow, self.body = 1.0, View(0, 0, 1), 0.0, 1.0, 0.0
        self.fine = 4                                                # rays per pixel through the loupe; a moving shutter needs fewer
        self.depth = 1.0 if self.surface.lamp else 0.0             # on paper the camera stays square to the page
        self.row = self.table                                      # `light` in a row shows every picture first, laid out as a sheet
        self.sheet = lay([self.by[f] for f in plan['order'] or [p['file'] for p in photos]], plan['medium'], 'sheet', self.asp, plan['formats']) if self.line and any(s['do'] == 'light' for s in plan['shots']) else self.table
        self.files = {*self.table.where, *self.sheet.where}
        if self.line:
            self._rail()
        self._compile(beats)

    # --- time ---------------------------------------------------------------------------------------------------------
    def _compile(self, grid):
        beat = 60 / self.plan['bpm']
        at = (lambda b: grid[0] + b * grid[1]) if grid else (lambda b: b * beat)
        self.shots, self.cues, b, prev = [], [], 0.0, None
        self.developed, self.marked = {}, {}
        for s in self.plan['shots']:
            n = s['beats']
            if s['do'] in ('open', 'close') and not self._words(s['do']):
                n = min(n, 5)
            t0, t1 = (0.0 if b == 0 else at(b)), at(b + n)
            a, z = self._gantry(s, prev) if self.line else self._frame(s)
            shot = Shot(s['do'], t0, t1, a, z, 'cut' if self.line and prev and 'light' in (prev['do'], s['do']) else self._move(prev, s), s)
            self.shots.append(shot)
            for f in [s.get('photo'), *s.get('photos', [])]:
                if f and f not in self.developed:
                    self.developed[f] = t0 + .25
            if s.get('mark') and s['photo'] not in self.marked:
                self.marked[s['photo']] = t0 + (2.7 if self.negative else .55)
            b, prev = b + n, s
        self.starts = [s.t0 for s in self.shots]
        self.matched = {j: self._match(self.shots[j - 1], s) for j, s in enumerate(self.shots) if s.move == 'match'}
        self.strike = None                                           # the moment the lamp comes on, all at once
        if self.surface.lamp and not self.negative:
            self.strike = next((s.t0 + .46 * (s.t1 - s.t0) for s in self.shots if s.do == 'light'), .7 if self.shots[0].do == 'open' else None)
        self.duration = self.shots[-1].t1
        self.frames = math.ceil(self.duration * self.fps)
        n = len(self.table.items)
        gap = min(.16, 1.5 / n)
        self.land = [(1.75 if self._words('open') else .45) + i * gap for i in range(n)] if self.shots[0].do == 'open' and not self.line else [-9.0] * n
        last = self.shots[-1]
        leave = last.t0 + .42 * (last.t1 - last.t0)
        self.leave = [leave + i * min(.07, .6 / n) for i in range(n)] if last.do == 'close' and self._words('close') and not self.line else [1e9] * n
        self._sounds()

    def _words(self, do):
        p = self.plan
        return bool(p['title'] or (do == 'close' and p['credit']))

    def _move(self, prev, s):
        if s['move'] != 'auto' or prev is None:
            return s['move']
        if s.get('subject') and prev.get('subject') and s['photo'] != prev['photo']:
            return 'match'
        if self.line:
            return 'track'
        f, g = (q.get('photo') or (q.get('photos') or [None])[0] for q in (prev, s))
        if not f or not g:
            return 'arc'
        if f == g:
            return 'push'
        if self.table.where[f][0] is self.table.where[g][0]:
            return 'slide'
        return 'rail' if self.by[f]['scene'] == self.by[g]['scene'] else 'arc'

    def _sounds(self):
        """Sound belongs to things that move. (time, name, level, seconds)"""
        q = self.cues
        if self.strike:
            q.append((self.strike, 'lamp', 1, 0))
        elif self.surface.lamp and self.shots[0].do == 'open':
            q.append((.12, 'switch', 1, 0))
        if self.shots[0].do == 'open':
            q += [(t + .12, 'film', .8, 0) for t in self.land if t > 0]
        for i, s in enumerate(self.shots):
            if i and s.move not in ('cut', 'match'):
                d = MOVES[s.move][1]
                q.append((s.t0 - .62 * d, 'rail', {'track': .5, 'slide': .7, 'rail': 1, 'arc': .85, 'push': .45}[s.move], d))
            if s.do in ('look', 'low', 'fill', 'detail'):
                q.append((s.t0, 'click', .8 if s.do == 'look' else .5, 0))
            if s.do == 'spread':
                q += [(s.t0 + .11 * k, 'film', .6, 0) for k in range(len(s.spec['photos']))]
            if s.do == 'loupe':
                q.append((s.t0 + .5, 'glass', .7, 0))
            q.append((s.t0, 'note', 1.0 if s.do in ('open', 'close', 'spread') else .7, 0))
        q += [(t, 'wax', .8, .75) for t in self.marked.values()]
        if self.negative:
            q += [(t, 'sweep', .8, 2.6) for t in self.developed.values()]
        if self.shots[-1].do == 'close' and self.surface.lamp:
            q.append((self.duration - .34, 'switch', .9, 0))
        q.sort()

    # --- one rail over one row ----------------------------------------------------------------------------------------
    def _rail(self):
        """The camera hangs as high as the film under it needs, with room below for labels. One stock, one height; between
        formats the column moves, but only part of the way, so a large sheet still looks larger than a small frame."""
        t = self.table
        air = {'135': 1.22, '120': 1.12, '4x5': 1.10, 'slide': 1.3, 'print': 1.34}
        self.note = .085 if any(s.get('caption') for s in self.plan['shots']) else 0.0       # share of the picture's width
        if self.asp < 1:
            self.note *= 1.7
        need = [max(i.box[1] * air[i.kind] * self.asp / (1 - self.note * self.asp), max(f.w for f in i.frames) * 1.14) for i in t.items]
        self.beam = max(need)
        mixed = self.beam / min(need) > 1.35
        self.high = {id(i): n ** .68 * self.beam ** .32 if mixed else self.beam for i, n in zip(t.items, need)}
        self.ends = min(i.x - i.box[0] / 2 for i in t.items), max(i.x + i.box[0] / 2 for i in t.items)
        t.w, t.h = self.ends[1] - self.ends[0] + 3.6 * self.beam, 2.8 * max(self.beam, self.beam / self.asp)

    def _gantry(self, s, prev):
        """Same height, same heading, always sideways; a hold keeps creeping the way the rail runs."""
        do, k = s['do'], self.depth
        W = self._over(s, prev)
        if do == 'light':
            return self._frame(s)
        creep = lambda x, y, w, tilt, by=.018: (View(x - by * w, y, w, 0, tilt * k), View(x + by * w, y, w, 0, tilt * k))
        if do in ('open', 'close'):
            side = -1 if do == 'open' else 1
            edge = self.ends[side > 0] + side * W * (.40 if self._words(do) else -.12)
            return creep(edge, self.note * W / 2, W, 12)
        if do == 'table':
            f = prev and (prev.get('photo') or (prev.get('photos') or [None])[0])
            return creep(self.table.spot(f)[0] if f else 0, 0, W * 2, 20)
        file = s.get('photo') or s['photos'][len(s['photos']) // 2]
        x, y, w, h, _ = self.table.spot(file)
        y = self.note * W / 2
        if do == 'look' and s.get('zoom'):
            fx, fy = self._aim(s, file)
            a, b = creep(x + (fx - .5) * w, (fy - .5) * h, W / s['zoom'], 0, .02)
            return a, View(b.x, b.y, b.w, 0, 14 * k)                 # square on at first, then it turns out to be a thing
        if do == 'low':                                              # the arm swings down but never turns: the row stays level
            return creep(x, y * .6, W * .94 / (s.get('zoom') or 1), 50, .03)
        if do in ('fill', 'detail'):
            return self._frame(s)
        return creep(x, y, W, {'look': 12, 'loupe': 30}.get(do, 12))

    def _over(self, s, prev):
        """The width in view from the rail, for the piece of film this shot is about."""
        f = s.get('photo') or (s.get('photos') or [None])[0] or s['do'] in ('table', 'close') and prev and (prev.get('photo') or (prev.get('photos') or [None])[0])
        return self.high[id(self.table.where[f][0] if f else self.table.items[-1 if s['do'] == 'close' else 0])]

    # --- framing ------------------------------------------------------------------------------------------------------
    def _frame(self, s):
        t, asp, do = self.table, self.asp, s['do']
        if do == 'light':                                            # the whole table, frame and all, from straight above
            t = self.sheet
            return View(0, 0, t.w * 1.13), View(0, 0, t.w * 1.02, 0, 4 * self.depth)
        if do in ('open', 'close', 'table'):
            k = self.depth
            low = View(0, t.h * .10 * k, t.w * lerp(1.05, .80, k), -9 * k, 50 * k)
            near, far = View(0, 0, t.w * .97, 0, 9 * k), View(0, 0, t.w * 1.05, 3 * k, 30 * k)
            return {'open': (low, near), 'close': (near, far)}.get(do, (View(0, 0, t.w * lerp(.97, .88, k), 7 * k, 40 * k), View(0, 0, t.w * .9, 2 * k, 24 * k)))
        file = s.get('photo') or s['photos'][len(s['photos']) // 2]
        x, y, w, h, rot = t.spot(file)
        fx, fy = self._aim(s, file)
        cover, whole = min(w, h * asp), max(w, h * asp)
        kind = t.where[file][0].kind

        def at(width, toward, inside=False):
            """Lean from the centre toward the focus; never show past the picture's edge when `inside`."""
            dx, dy = (fx - .5) * w * toward, (fy - .5) * h * toward
            if inside:
                mx, my = max(0, (w - width) / 2), max(0, (h - width / asp) / 2)
                dx, dy = clamp(dx, -mx, mx), clamp(dy, -my, my)
            ox, oy = _turn(dx, dy, rot)
            return View(x + ox, y + oy, width, rot)
        if do == 'look':
            pad = {'135': 1.64, '120': 1.24, '4x5': 1.18, 'slide': 1.72, 'print': 1.3}[kind]
            wide = max(w * (1.18 if asp < 1.2 else 1.05), h * asp * pad)
            k = s.get('zoom') or 1
            a, b = at(wide / k, 0), at(wide / k * .9, .06)
            side, z = 1 if self.by[file]['n'] % 2 else -1, self.depth
            a, b = View(a.x, a.y, a.w, a.rot + 3 * side * z, 19 * z), View(b.x, b.y, b.w, b.rot, 5 * z)
            return a, b
        if do == 'low':                                              # down at the glass, looking across the film
            side = 1 if self.by[file]['n'] % 2 else -1
            wide = max(w * 1.12, h * asp * .86) * (1.35 if kind == 'slide' else 1) / (s.get('zoom') or 1)
            a, b = at(wide, .1), at(wide * .84, .3)
            return View(a.x, a.y, a.w, a.rot + 26 * side, 57), View(b.x, b.y, b.w, b.rot + 13 * side, 49)
        if do == 'loupe':
            wide, z = max(w * 1.3, h * asp * 1.5), self.depth
            a, b = at(wide, 0), at(wide * .95, .05)
            return View(a.x, a.y, a.w, a.rot, 32 * z), View(b.x, b.y, b.w, b.rot - 5 * z, 27 * z)
        if do == 'fill':
            k = s.get('zoom') or 1
            a, b = at(cover * .97 / k, 1, True), at(cover * .88 / k, 1, True)
            return (b, a) if self.by[file]['n'] % 2 and not s.get('zoom') else (a, b)
        if do == 'detail':
            k = s.get('zoom') or 2.2
            return at(cover / k, 1, True), at(cover / k * .88, 1, True)
        return at(whole * 1.5, 0), at(whole * 1.46, 0)               # spread

    def _aim(self, s, file):
        f = s.get('focus') or s.get('subject') and _middle(s['subject']) or self.by[file]['focus']
        return self.table.within(file, *f)

    def _match(self, p, s):
        """The two views on either side of a match cut: in both, the subject stands at the same place in the same size, and
        neither shows past the edge of its photograph."""
        got = []
        for q in (p.spec, s.spec):
            x, y, w, h, rot = self.table.spot(q['photo'])
            l, t = self.table.within(q['photo'], *q['subject'][:2])
            r, b = self.table.within(q['photo'], *q['subject'][2:])
            got.append(((l + r - 1) / 2 * w, (t + b - 1) / 2 * h, max(.1, math.sqrt((r - l) * w * (b - t) * h)), min(w, h * self.asp), w, h, x, y, rot))
        # as large as reads at a glance; no closer than the files are sharp, no wider than the pictures are
        k = max(max(g[2] / g[3] for g in got), min(.36, *(4.5 * g[2] / g[3] for g in got)))
        views, wide = [], [min(g[3], g[2] / k) for g in got]

        def place(i, ratio):                                         # where on the screen, in picture widths, both can put it
            room = [((g[i] - (g[4 + i] - v / ratio) / 2) / v, (g[i] + (g[4 + i] - v / ratio) / 2) / v) for g, v in zip(got, wide)]
            lo, hi = max(r[0] for r in room), min(r[1] for r in room)
            return clamp(0, lo, hi) if lo <= hi else (lo + hi) / 2
        ox, oy = place(0, 1), place(1, self.asp)
        for g, v in zip(got, wide):
            dx, dy = _turn(g[0] - ox * v, g[1] - oy * v, g[8])
            views.append(View(g[6] + dx, g[7] + dy, v, g[8]))
        return views

    def view(self, t):
        i = max(0, bisect_right(self.starts, t) - 1)
        for j in (i, i + 1):
            if j in self.matched:                                    # in on the subject, cut, and out again round the same subject
                s, near = self.shots[j], self.matched[j][j == i]
                d = min(1.5, .55 * (self.shots[i].t1 - self.shots[i].t0))
                u = 1 - abs(t - s.t0) / d
                if u > 0:
                    v, k = self.shots[i].drift(t), smoother(.06 + .94 * u) if u < 1 else 1.0
                    w = v.w * (near.w / v.w) ** k
                    z = (w - v.w) / (near.w - v.w) if abs(near.w - v.w) > 1e-6 * v.w else k      # a zoom round a fixed point, never past the edge
                    return View(lerp(v.x, near.x, z), lerp(v.y, near.y, z), w, lerp(v.rot, near.rot, z), v.tilt * (1 - k))
        for j in (i, i + 1):                                         # a move straddles the beat: it leaves before, settles after
            if 0 < j < len(self.shots) and self.shots[j].move not in ('cut', 'match'):
                s, p = self.shots[j], self.shots[j - 1]
                f, d, lean = MOVES[s.move]
                d = min(d, .9 * (s.t1 - s.t0), .9 * (p.t1 - p.t0))
                u = (t - s.t0) / d + .62
                if 0 <= u < 1:
                    v = f(p.drift(t), s.drift(t), u)
                    z = math.sin(math.pi * glide(u)) ** 2 * lean * self.depth
                    return View(v.x, v.y, v.w, v.rot, min(60, v.tilt + z) if lean else v.tilt)
        return self.shots[i].drift(t)

    # --- state --------------------------------------------------------------------------------------------------------
    def reveal(self, file):
        if not self.negative:
            return 1.0
        t = self.developed.get(file)
        return 0.0 if t is None else clamp((self.now - t) / 2.6)

    def pose(self, i, t):
        """Film comes in from the nearest side of the table and lands on a spring."""
        it = self.table.items[i]
        if self.line:                                                # it was already lying there
            return it.x, it.y, it.rot, 0.0
        side = (1 if it.x > 0 else -1) if abs(it.x) > 1 else (1 if i % 2 else -1)
        k = 1 - spring(t - self.land[i], 1.05, .86)
        out = clamp((t - self.leave[i]) / .75) ** 2.6
        reach = self.table.w / 2 + it.w
        return it.x + side * reach * (k + out), it.y, it.rot + side * 9 * (k + out), max(0, k + out) * 46 * self.depth

    def lamp(self, t):
        if not self.surface.lamp:
            return min(clamp(t / .5) if self.shots[0].do == 'open' else 1, clamp((self.duration - t) / .5) if self.shots[-1].do == 'close' else 1)
        up = 1.0 if self.strike or self.shots[0].do != 'open' else smoother(t / 1.1)
        down = 1.0 if self.shots[-1].do != 'close' else smoother((self.duration - t) / 1.3)
        return min(up, down)

    def glowing(self, t):
        """0 while the lamp is still off and only the room lights the glass, 1 a tenth of a second after the switch."""
        return 1.0 if self.strike is None else clamp((t - self.strike) / .1)

    def busy(self, t):
        moving = any(0 <= t - a < 1.1 for a in self.land) or any(0 <= t - a < .8 for a in self.leave)
        return moving or any(s.do == 'spread' and (0 <= t - s.t0 + .2 < 1.1 or 0 <= t - s.t1 + .55 < .9) for s in self.shots)

    # --- drawing ------------------------------------------------------------------------------------------------------
    def _camera(self, c, v, W, H):
        c.concat(skia.M44.Rows(*(skia.V4(*r) for r in zip(*[iter(map(float, Lens(v, W, H).rows()))] * 4))))
        c.rotate(-v.rot)
        c.translate(-v.x, -v.y)

    def _table(self, c, t, v, near=None):
        D.surface(c, self.surface, self.table)
        if self.table is self.row:
            self._titles(c, t)
            self._labels(c)
        ground = Lens(v, self.W, self.H).footprint()
        mx, my = (sum(p[i] for p in ground) / 4 for i in (0, 1))
        reach = max(math.hypot(x - mx, y - my) for x, y in ground)
        for i, it in enumerate(self.table.items):
            x, y, rot, z = self.pose(i, t)
            if math.hypot(x - mx, y - my) > reach + math.hypot(it.w, it.h + 20) / 2:
                continue
            c.save()
            c.translate(x, y)
            c.rotate(rot)
            if z:
                D.at(c, z)
            D.KIND[it.kind](c, self, it)
            for f in it.frames:
                m = self.marked.get(f.photo['file'])
                seen = clamp((max(v.w / f.w, v.w / self.asp / f.h) - 1) / .08)      # gone once the photograph fills the screen
                if m is not None and t > m and seen > 0:
                    c.saveLayerAlpha(None, int(255 * seen)) if seen < 1 else c.save()
                    c.translate(f.x, f.y)
                    c.rotate(f.turn)
                    big = it.kind == 'slide'
                    D.wax(c, it.w * .9 if big else f.w, it.h * .9 if big else f.h, it.seed + f.photo['n'], smoother((t - m) / .75), 1.3 if it.kind == '120' else .55)
                    c.restore()
            c.restore()

    def _printed(self, s):
        """In a row there is room under every picture; a leaning camera would throw the lettering out of focus, a close one would miss it."""
        return self.line and s.do == 'look' and bool(s.spec.get('caption')) and not s.spec.get('zoom')

    def _behind(self, s):
        """What a caption on the screen has behind it: a photograph, the bare table, or a bit of everything."""
        if s.do in ('fill', 'detail') or s.do == 'look' and (s.spec.get('zoom') or 1) > 1.6 or s.do == 'spread' and self.surface.lamp:
            return 'photo'
        return 'table' if self.line or s.do == 'spread' else 'mixed'

    def _labels(self, c):
        """Printed on the table, so the camera travels past them."""
        for s in self.shots if self.line else ():
            if self._printed(s):
                it, _ = self.table.where[s.spec['photo']]
                x, _, w, *_ = self.table.spot(s.spec['photo'])
                size = self.high[id(it)] * (.026 if self.asp >= 1 else .044)
                D.label(c, s.spec['caption'], x - w / 2, it.y + it.box[1] / 2 + size * .75, size, self.surface.ink, self.surface.muted)

    def _titles(self, c, t):
        p, w = self.plan, self.table.w
        k = min(w, self.table.h * 1.5) * (1.55 if self.asp < 1 else 1)
        ink, muted = self.surface.ink, self.surface.muted
        fade = lambda a, b=1e9: smoother((t - a) / .7) * (1 - smoother((t - b) / .5))
        first, last = next((s for s in self.shots if s.do == 'open'), self.shots[0]), self.shots[-1]
        if self.line:                                                # lettering on the glass at either end of the row
            for s, small in ((first, p['subtitle']), (last, p['credit'])):
                if s.do not in ('open', 'close') or not self._words(s.do):
                    continue
                k = s.a.w * (1 if self.asp >= 1 else 1.5)
                x, a = (s.a.x + s.b.x) / 2 + (-.04 if s.do == 'open' else .04) * s.a.w, fade(s.t0 + .3) if s.do == 'open' and not self.strike else 1
                if p['title']:
                    D.text(c, p['title'], x, k * .006, k * .062, ink, D.SERIF, 'c', a)
                for i, row in enumerate(small.split('\n') if small else ()):
                    D.text(c, row, x, k * ((.05 if p['title'] else 0) + .026 * i), k * .0145, muted, D.MONO, 'c', a, .05)
            return
        if first.do == 'open' and p['title'] and t < self.land[-1] + 1:
            a = fade(.45, self.land[len(self.land) // 2] + .1)
            D.text(c, p['title'], 0, k * .012 + (1 - spring(t - .45, .9, .9)) * k * .012, k * .062, ink, D.SERIF, 'c', a)
            if p['subtitle']:
                D.text(c, p['subtitle'], 0, k * .064, k * .02, muted, D.MONO, 'c', a, .08)
        if last.do == 'close' and self._words('close') and t > self.leave[0]:
            a = fade(self.leave[-1] + .35)
            if p['title']:
                D.text(c, p['title'], 0, k * .006, k * .046, ink, D.SERIF, 'c', a)
            if p['credit']:
                D.text(c, p['credit'], 0, k * (.052 if p['title'] else .006), k * .02, muted, D.MONO, 'c', a, .08)

    def _spread(self, c, s, t, W, H):
        """Pictures of one scene leave the film and settle side by side, then go home."""
        n = len(s.spec['photos'])
        on = lambda i: spring(t - s.t0 + .15 - i * .11, 1.15, .8) * (1 - smoother((t - s.t1 + .6 - i * .05) / .55))
        veil = clamp(on(0)) * .74
        c.drawRect(skia.Rect.MakeWH(W, H), D.ink((14, 15, 15), veil) if self.surface.lamp else D.ink(self.surface.base, clamp(on(0))))
        ph = [self.by[f] for f in s.spec['photos']]
        room = 1 + .025 * clamp((t - s.t0) / (s.t1 - s.t0))
        crop = [self.table.where[p['file']][1].crop for p in ph]
        goal = mosaic([p['width'] * k[2] / (p['height'] * k[3]) for p, k in zip(ph, crop)], W * .88, H * .86, H * .022)
        v = self.view(t)
        lens = Lens(v, W, H)
        for i in range(n):
            u = on(i)
            if u < .004:
                continue
            x, y, w, h, rot = self.table.spot(ph[i]['file'])
            sx, sy, k = lens.project(x, y)
            sx, sy = sx - W / 2, sy - H / 2
            gx, gy, gw, gh = (q * room for q in goal[i])
            cx, cy, cw, ch = lerp(sx, gx, u), lerp(sy, gy, u), max(1, lerp(w * k, gw, u)), max(1, lerp(h * k, gh, u))
            c.save()
            c.translate(W / 2 + cx, H / 2 + cy)
            c.rotate(lerp(rot - v.rot, 0, u) + 5 * math.sin(math.pi * clamp(u)) * (1 if i % 2 else -1) * .5)
            r = skia.Rect.MakeXYWH(-cw / 2, -ch / 2, cw, ch)
            lift = clamp(u)
            if self.surface.lamp:
                c.drawRect(r.makeOffset(0, H * .012 * lift), skia.Paint(Color=D.rgba((0, 0, 0), .55 * lift), AntiAlias=True,
                           MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, max(.5, H * .018 * lift))))
            keep, self.scale = self.scale, 1.0
            D.picture(c, self, ph[i], r, D.stages(self.reveal(ph[i]['file'])), crop=crop[i])
            self.scale = keep
            c.restore()

    def _loupe(self, c, s, t, v, W, H):
        x, y, w, h, rot = self.table.spot(s.spec['photo'])
        p = self.by[s.spec['photo']]
        pts = [s.spec['focus']] if s.spec.get('focus') else []
        for f in sorted(p['faces'], key=lambda f: -f[2] * f[3]) or []:
            q = [f[0] + f[2] / 2, f[1] + f[3] / 2]
            if len(pts) < 2 and all(abs(q[0] - a[0]) > .25 and abs(q[1] - a[1]) < .15 for a in pts):
                pts.append(q)
        pts = [self.table.within(p['file'], *q) for q in pts or [p['focus']]]
        r = .165 * min(v.w, v.w / self.asp)
        # a hand slides it in along one level line, stops to look, moves on once at most, and takes it out the same side
        off = .5 + (v.w * .5 + r * 2.4) / w
        row = pts[0][1]
        long, go = s.t1 - s.t0, 1.25
        stops = pts if long - 3 * go > 2.4 else pts[:1]              # a second face only if there is time to look at both
        path = [off, *sorted((q[0] for q in stops), reverse=True), off]
        rest = (long - go * (len(path) - 1)) / (len(path) - 2)
        at, k = path[0], t - s.t0
        for i, q in enumerate(path[1:]):
            at = lerp(at, q, smoother((k - i * (go + rest)) / go))
        dx, dy = _turn((at - .5) * w, (row - .5) * h, rot)
        if not 0 <= (t - s.t0) <= (s.t1 - s.t0):
            return
        mag, lens = s.spec.get('zoom') or 2.4, Lens(v, W, H)
        aim = lens.turned(x + dx, y + dy)

        def patch(cc, side, half):
            keep, k = self.scale, side / (2 * half)
            self.scale = k
            cc.scale(k, k)
            cc.translate(half - aim[0], half - aim[1])
            cc.rotate(-v.rot)
            cc.translate(-v.x, -v.y)
            self._table(cc, t, View(x + dx, y + dy, 2 * half, v.rot))
            self.scale = keep
        loupe.draw(c, lens, aim, r, mag, patch, self.surface.base, self.fine)

    def paint(self, c, t, W, H):
        """One instant, no shutter."""
        self.now, self.glow = t, self.glowing(t)
        self.table = self.sheet if self.shots[max(0, bisect_right(self.starts, t) - 1)].do == 'light' else self.row
        v = self.eye = self.view(t)
        self.body = 1 - smoother((self._cover(v) - .72) / .25) if self.surface.lamp else 0.0       # filling the screen, it is a photograph again
        self.scale = W / v.w * (1 + .4 * math.sin(math.radians(v.tilt)))
        c.save()
        self._camera(c, v, W, H)
        self._table(c, t, v)
        for s in self.shots:
            if s.do == 'loupe' and s.t0 <= t <= s.t1:
                self._loupe(c, s, t, v, W, H)
        c.restore()
        for s in self.shots:
            if s.do == 'spread' and s.t0 - .2 < t < s.t1 + .4:
                self._spread(c, s, t, W, H)
        k, g = self.lamp(t), self.glow
        if k < 1 or g < 1:
            c.drawColor(D.rgba([255 * k * (dim + (1 - dim) * g) for dim in S.UNLIT]), skia.BlendMode.kModulate)
        return v

    def caption(self, t):
        """The shot whose caption stands on the screen at t. It is lettering, not an object: the lens never blurs it."""
        return next((s for s in self.shots if s.spec.get('caption') and s.t0 + .35 < t < s.t1 - .1 and not self._printed(s)), None)

    def words(self, t):
        return self.caption(t) or self._asking(t)

    def _asking(self, t):
        """A request being typed: (text, typed, sent, presence). It is sent just before what it asks for happens."""
        s = self.shots[max(0, bisect_right(self.starts, t) - 1)]
        if not s.spec.get('prompt'):
            return None
        q, send = s.spec['prompt'], self.strike - .16 if s.do == 'light' and self.strike else s.t1 - .3
        long = min(.11 * len(q), send - s.t0 - 1.1)
        u = smoother((t - send + 1.1 + long) / .4) * (1 - smoother((t - send - .5) / .35))
        return (q, clamp((t - send + .4 + long) / long), clamp((t - send) / .18), u) if u > 0 else None

    def overlay(self, c, t):
        if self.caption(t):
            self._subtitle(c, t)
        if a := self._asking(t):
            D.ask(c, a[0], self.W, self.H, *a[1:], self.surface)

    def _subtitle(self, c, t):
        s, m = self.caption(t), min(self.W, self.H)
        u = smoother((t - s.t0 - .35) / .6) * (1 - smoother((t - s.t1 + .5) / .4))
        D.card(c, s.spec['caption'], m * .06, self.H - m * .065, m * .04, u, self._behind(s), self.surface)

    def _cover(self, v):
        """How much of the screen one photograph takes up: with all of it, the film look steps back."""
        best = 0
        for f in self.table.where:
            x, y, w, h, _ = self.table.spot(f)
            ox = min(x + w / 2, v.x + v.w / 2) - max(x - w / 2, v.x - v.w / 2)
            hh = v.w / self.asp
            oy = min(y + h / 2, v.y + hh / 2) - max(y - h / 2, v.y - hh / 2)
            best = max(best, max(0, ox) * max(0, oy) / (v.w * hh))
        return min(1.0, best)

    def shutter(self, n, finest, most):
        """The instants that make up frame n, `finest` px apart at 1080p, and how far even the slowest corner moves meanwhile."""
        t, half = n / self.fps, S.SHUTTER / self.fps / 2
        a, b = self.view(t - half), self.view(t + half)
        la, lb = Lens(a, self.W, self.H), Lens(b, self.W, self.H)
        go = [1080 / min(self.W, self.H) * math.dist(la.project(*p)[:2], lb.project(*p)[:2]) for p in [(a.x, a.y), *la.footprint()]]
        px, still = max(go), min(go)
        if self.busy(t):
            px, still = max(px, 45), 0
        k = int(clamp(math.ceil(px / finest), 1, most))
        self.fine = 4 if k < 3 else 1
        return ([t] if k == 1 else [t - half + 2 * half * (i + .5) / k for i in range(k)]), still

    def focus(self, v):
        """Depth of field: (blur radius per pixel from the centre line, the radius below which nothing shows)."""
        return S.IRIS * clamp((v.tilt - 12) / 34) * self.W * Lens(v, self.W, self.H).defocus(), .0012 * self.W

    def bloom(self, v):
        m = S.BLOOM * (1 - self._cover(v)) ** .7 if self.surface.lamp else 0
        if self.strike and self.now > self.strike:
            m += .5 * math.exp((self.strike - self.now) / .28)       # the eye needs a moment
        return m if m > .01 else 0
