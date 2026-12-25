"""Everything the lamp shines through, drawn as vectors in millimetres so it stays sharp at any distance."""
import math
import random
from functools import lru_cache

import skia

from . import mount as M, negative, style as S
from .motion import smoother
from .table import EDGE, FILLET, HOLE, PERF



def rgba(c, a=1.0):
    return skia.Color(*[int(max(0, min(255, v))) for v in c[:3]], int(255 * max(0, min(1, a))))


def ink(c, a=1.0, **k):
    return skia.Paint(Color=rgba(c, a), AntiAlias=True, **k)


# --- type -----------------------------------------------------------------------------------------------------------
@lru_cache(None)
def face(name):
    return skia.Typeface.MakeFromFile(str(S.FONTS / f'{name}.ttf'))


@lru_cache(None)
def _fallback(ch, serif):
    """The bundled faces are Latin; other scripts borrow the system's best match."""
    m = skia.FontMgr()
    if serif:
        for fam in ('Songti SC', 'Noto Serif CJK SC', 'Source Han Serif SC', 'SimSun'):
            t = m.matchFamilyStyle(fam, skia.FontStyle.Normal())
            if t and skia.Font(t, 10).unicharToGlyph(ord(ch)):
                return t
    return m.matchFamilyStyleCharacter('', skia.FontStyle.Normal(), ['zh-Hans'], ord(ch))


SANS = 'IBMPlexMono-400 sans'
SERIF, MONO, BOLD = 'CormorantGaramond-600', 'IBMPlexMono-400', 'IBMPlexMono-600'


@lru_cache(None)
def _sans():
    return skia.Typeface.MakeFromName('PingFang SC', skia.FontStyle.Normal()) or face('IBMPlexMono-400')


def _runs(s, name, size):
    base, out = _sans() if name == SANS else face(name), []
    probe = skia.Font(base, 10)
    for ch in s:
        t = base if probe.unicharToGlyph(ord(ch)) else (_fallback(ch, name == SERIF) or base)
        if out and out[-1][0] is t:
            out[-1][1] += ch
        else:
            out.append([t, ch])
    res = []
    for t, r in out:
        f = skia.Font(t, size * 100 * (1 if t is base or name != SERIF else 0.82))
        f.setSubpixel(True)
        f.setHinting(skia.FontHinting.kNone)
        res.append((f, r))
    return res


def text(c, s, x, y, size, color, name=MONO, align='l', alpha=1.0, track=0.0):
    """Baseline at y; size in mm; track in ems. Returns the width."""
    runs = _runs(s, name, size)
    k = track * size * 100
    width = sum(f.measureText(r) + k * len(r) for f, r in runs) - k
    x0 = {'l': 0, 'c': -width / 2, 'r': -width}[align]
    c.save()
    c.translate(x, y)
    c.scale(0.01, 0.01)
    p = ink(color, alpha)
    for f, r in runs:
        if track:
            for ch in r:
                c.drawString(ch, x0, 0, f, p)
                x0 += f.measureText(ch) + k
        else:
            c.drawString(r, x0, 0, f, p)
            x0 += f.measureText(r)
    c.restore()
    return width / 100


# --- light ----------------------------------------------------------------------------------------------------------
def radial(x, y, r, stops):
    return skia.GradientShader.MakeRadial((x, y), r, [rgba(c) for _, c in stops], [t for t, _ in stops])


def linear(a, b, cols, pos=None):
    return skia.GradientShader.MakeLinear([a, b], cols, pos)


def mul(c, k):
    return tuple(v * k for v in c)


def at(c, z, lean=(0, 0)):
    """Everything drawn next stands z millimetres above the glass."""
    c.concat(skia.M44.Translate(0, 0, z))
    for a, axis in zip(lean, ((1, 0, 0), (0, 1, 0))):
        if a:
            c.concat(skia.M44.Rotate(skia.V3(*map(float, axis)), math.radians(a)))


def _baked(draw, w, h, px, *args):
    s = skia.Surface.MakeRasterN32Premul(max(1, math.ceil(w * px)), max(1, math.ceil(h * px)))
    c = s.getCanvas()
    c.scale(px, px)
    c.translate(w / 2, h / 2)
    draw(c, *args)
    return s.makeImageSnapshot().withDefaultMipmaps()


SMOOTH = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)


def shadow(c, w, h, radius, sigma, alpha, tone=(16, 22, 21)):
    """A contact shadow under a rounded rectangle centred here."""
    sigma, m = round(sigma, 1), 3 * round(sigma, 1)
    img = _shadow(w, h, radius, sigma, m)
    c.drawImageRect(img, skia.Rect.MakeXYWH(-w / 2 - m, -h / 2 - m, w + 2 * m, h + 2 * m), SMOOTH,
                    skia.Paint(Alphaf=alpha, ColorFilter=skia.ColorFilters.Blend(rgba(tone), skia.BlendMode.kSrcIn)))


@lru_cache(None)                                                    # blurring again for every shutter sample cost more than the photographs
def _shadow(w, h, radius, sigma, m):
    return _baked(_blurred, w + 2 * m, h + 2 * m, 2.5 / sigma, w, h, radius, sigma)


def _blurred(c, w, h, radius, sigma):
    c.drawRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(-w / 2, -h / 2, w, h), radius, radius),
                skia.Paint(Color=skia.ColorBLACK, AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, sigma)))


def surface(c, sf, t):
    """The table top. A lamp is never even: it falls off a few percent toward the bezel."""
    if not sf.lamp:
        c.clear(rgba(sf.base))
        return
    c.clear(rgba(sf.room))
    w, h = t.w, t.h
    b = 0.028 * max(min(w, 2 * h), h)
    top = skia.Rect.MakeXYWH(-w / 2, -h / 2, w, h)
    rim = top.makeOutset(b, b)
    shadow(c, w + 4 * b, h + 4 * b, 0, b, .55, (0, 0, 0))
    c.drawRect(rim, skia.Paint(Shader=linear((-w / 2, -h / 2 - b), (w / 2, h / 2 + b), [rgba((70, 71, 72)), rgba((38, 39, 41)), rgba((60, 61, 62))]), AntiAlias=True))
    shadow(c, w + .84 * b, h + .84 * b, 0, b * .3, .5, sf.base)      # not a shadow at all: lamplight on the bezel
    r = math.hypot(w, h) / 2
    fall = linear((0, -h / 2), (0, h / 2), [rgba(mul(sf.base, k)) for k in (.90, 1, 1.01, .985, .88)], [0, .3, .47, .7, 1]) if w > 3 * h else None      # a long lamp only falls off across
    c.drawRect(top, skia.Paint(Shader=fall or radial(-w * .04, -h * .05, r, [(0, mul(sf.base, 1.012)), (.55, sf.base), (1, mul(sf.base, .915))]), AntiAlias=True, Dither=True))
    c.drawRect(top, ink((20, 24, 22), .5, Style=skia.Paint.kStroke_Style, StrokeWidth=b * .05))


# --- photographs ----------------------------------------------------------------------------------------------------
@lru_cache(None)
def _effect(source):
    e = skia.RuntimeEffect.MakeForShader(source)
    return getattr(e, 'effect', e)


WHOLE = (0.0, 0.0, 1.0, 1.0)


def picture(c, env, p, r, develop=(1, 1), lamp=0.0, crop=WHOLE, body=0.0, wall=0.0):
    """The photograph, or the part of it the camera gate took. `develop` is how far a negative has come, (mask removed, curve turned over); (0, 0) is the film itself.
    `lamp` tints it with the light it lies on, which a scan, being numbers, no longer needs.
    `body` is how much it is a transparency rather than a file, `wall` whether a mount stands round it."""
    px = r.width() * env.scale / crop[2]
    part = lambda img: skia.Rect.MakeXYWH(crop[0] * img.width(), crop[1] * img.height(), crop[2] * img.width(), crop[3] * img.height())
    pos, how = env.images.get(p, 'pos', px)
    if develop[1] >= 1 and body > 0:
        b, fit = skia.RuntimeShaderBuilder(_effect(negative.TRANSMIT)), skia.Matrix()
        fit.setRectToRect(part(pos), r, skia.Matrix.kFill_ScaleToFit)
        b.setChild('photo', pos.makeShader(skia.TileMode.kClamp, skia.TileMode.kClamp, how, fit))
        for k, v in (('lamp', [v / 255 for v in env.surface.base]), ('window', [r.left(), r.top(), r.right(), r.bottom()]), ('wall', float(wall)), ('body', float(body)), ('fine', float(env.scale))):
            b.setUniform(k, v)
        c.drawRect(r, skia.Paint(Shader=b.makeShader(), AntiAlias=True))
        return
    if develop[1] >= 1:
        c.drawImageRect(pos, part(pos), r, how, skia.Paint(AntiAlias=True))
        return
    neg, _ = env.images.get(p, 'neg', px)
    b = skia.RuntimeShaderBuilder(_effect(negative.DEVELOP))

    def laid(img):
        fit = skia.Matrix()
        fit.setRectToRect(part(img), r, skia.Matrix.kFill_ScaleToFit)
        return img.makeShader(skia.TileMode.kClamp, skia.TileMode.kClamp, how, fit)
    b.setChild('photo', laid(pos))
    b.setChild('film', laid(neg or pos))
    for k, v in (('scanned', neg is not None), ('mask', develop[0]), ('turn', develop[1])):
        b.setUniform(k, float(v))
    c.drawRect(r, skia.Paint(Shader=b.makeShader(), AntiAlias=True, ColorFilter=skia.ColorFilters.Blend(_tint(env, lamp), skia.BlendMode.kModulate)))


def _tint(env, lamp):
    return rgba(tuple(255 + (v - 255) * lamp for v in env.surface.base))


def stages(u):
    return smoother((u - .24) / .34), smoother((u - .58) / .42)


def scan(c, env, f, u):
    """A scan leaves its negative: it lifts off as it is, orange and inverted, with a sliver of clear film round it, and only
    then becomes a picture. The film underneath stays a negative, as film does."""
    lift, (mask, turn) = smoother(u / .30), stages(u)
    rim = 1.1
    c.save()
    c.translate(f.x, f.y)
    c.rotate(f.turn)
    shadow(c, f.w + 2 * rim, f.h + 2 * rim, .2, .3 + 1.3 * lift, .42 * lift)
    at(c, 2.6 * lift)
    lamp = 1 - mask
    r = skia.Rect.MakeXYWH(-f.w / 2, -f.h / 2, f.w, f.h)
    c.drawRect(r.makeOutset(rim, rim), skia.Paint(Color=rgba(negative.rebate(mask, turn)), AntiAlias=True, ColorFilter=skia.ColorFilters.Blend(_tint(env, lamp), skia.BlendMode.kModulate)))
    picture(c, env, f.photo, r, (mask, turn), lamp, f.crop)
    c.restore()


def _exif_line(p):
    out = [p['camera'] or '']
    if p['focal']:
        out.append(f"{p['focal']:g}mm")
    if p['aperture']:
        out.append(f"f/{p['aperture']:g}")
    if p['shutter']:
        out.append(p['shutter'])
    return '  '.join(v for v in out if v)


def _edge(env, p):
    return '' if env.plan['edge_text'] is False else env.plan['edge_text'] or _exif_line(p)


def _date(p):
    return (p['time'] or '')[:10].replace(':', '.').replace('-', '.')


@lru_cache(None)
def _holes(w, h):
    path = skia.Path()
    for i in range(int(round(w / PERF))):
        x = -w / 2 + (i + .5) * PERF - HOLE[0] / 2
        for y in (-h / 2 + EDGE, h / 2 - EDGE - HOLE[1]):
            path.addRoundRect(skia.Rect.MakeXYWH(x, y, *HOLE), FILLET, FILLET)
    return path


@lru_cache(None)
def _snip(h, seed):
    """One cut across roll film with scissors, as (y, how far it strays along the film): a little askew, a slow wander of the
    hand, and where the blades were opened again, a small step. The long edges come from the factory and stay straight."""
    r = random.Random(seed)
    skew, bow = r.uniform(-.55, .55), r.uniform(-.22, .22)
    waves = [(r.uniform(.09, .18) / k, k * r.uniform(1.5, 2.2), r.uniform(0, 6.3)) for k in (1, 2, 4)]
    bite, step = r.uniform(-.25, .3), r.choice((-1, 1)) * r.uniform(.12, .28)
    out = []
    for i in range(81):
        v = i / 40 - 1
        x = skew * v + bow * (1 - v * v) + sum(a * math.sin(k * math.pi * v + q) for a, k, q in waves)
        out.append((v * h / 2, x + step * (smoother((v - bite) / .035) - .5) * math.exp(-max(0, v - bite) * 2.2)))
    return out


@lru_cache(None)
def _sheet_path(w, h):
    """Machine cut, so straight, with notches a hand can find in the dark. Real notches spell out the emulsion; these spell none."""
    path, r = skia.Path(), 1.2
    path.moveTo(-w / 2 + r, -h / 2)
    for x in (w / 2 - 19, w / 2 - 14.2, w / 2 - 9.4):
        path.lineTo(x, -h / 2)
        path.arcTo(skia.Rect.MakeXYWH(x, -h / 2 - 1.15, 2.6, 2.3), 180, -180, False)
    path.arcTo(skia.Rect.MakeXYWH(w / 2 - 2 * r, -h / 2, 2 * r, 2 * r), -90, 90, False)
    path.arcTo(skia.Rect.MakeXYWH(w / 2 - 2 * r, h / 2 - 2 * r, 2 * r, 2 * r), 0, 90, False)
    path.arcTo(skia.Rect.MakeXYWH(-w / 2, h / 2 - 2 * r, 2 * r, 2 * r), 90, 90, False)
    path.arcTo(skia.Rect.MakeXYWH(-w / 2, -h / 2, 2 * r, 2 * r), 180, 90, False)
    path.close()
    return path


@lru_cache(None)
def _strip_path(w, h, perfs, seed=0):
    path = skia.Path()
    if perfs:
        path.addRoundRect(skia.Rect.MakeXYWH(-w / 2, -h / 2, w, h), .35, .35)
    else:
        path.addPoly([skia.Point(w / 2 + x, y) for y, x in _snip(h, seed)] + [skia.Point(-w / 2 + x, y) for y, x in reversed(_snip(h, seed + 1))], True)
    if perfs:
        path.setFillType(skia.PathFillType.kEvenOdd)
        path.addPath(_holes(w, h))
    return path


def strip(c, env, it):
    """Bare film, floating a millimetre or two over the lamp on its own curl."""
    neg = env.negative
    base, print_ = (S.MASK, S.MASK_PRINT) if neg else (S.REBATE, S.EDGE_PRINT)
    path = _sheet_path(it.w, it.h) if it.kind == '4x5' else _strip_path(it.w, it.h, it.kind == '135', it.seed)
    c.save()
    if it.kind == '135':                                             # through a perforation one sees the bare lamp
        c.clipPath(_holes(it.w, it.h), skia.ClipOp.kDifference, True)
    shadow(c, it.w, it.h, .5, .5 + it.lift * .45, .07 if neg else .30)
    c.restore()
    at(c, it.lift, it.lean)
    c.drawPath(path, ink(base, 1 if neg else .985, BlendMode=skia.BlendMode.kMultiply if neg else skia.BlendMode.kSrcOver))
    for f in it.frames:
        a, b = f.gate
        g = skia.Rect.MakeXYWH(f.x - a / 2, f.y - b / 2, a, b)
        r = skia.Rect.MakeXYWH(-f.w / 2, -f.h / 2, f.w, f.h)
        c.save()
        c.translate(f.x, f.y)
        c.rotate(f.turn)
        picture(c, env, f.photo, r, (0, 0) if neg else (1, 1), 1.0, f.crop, env.body)
        if not neg:
            _unlit(c, env, f, r)
        c.restore()
        c.drawRect(g, ink((0, 0, 0), .45 if not neg else .15, Style=skia.Paint.kStroke_Style, StrokeWidth=.09))
    _sheen(c, env, it, path)
    c.drawPath(path, ink((255, 255, 255), .16 if not neg else .3, Style=skia.Paint.kStroke_Style, StrokeWidth=.07))      # the cut edge pipes light
    if env.scale >= 2.2:                                            # under 3 px tall: lettering would only shimmer
        _lettering(c, env, it, print_)
    for f in it.frames if neg else ():
        u = env.reveal(f.photo['file'])
        if u > 0:
            scan(c, env, f, u)


def _unlit(c, env, f, r):
    """With the lamp off a transparency is seen by room light that went down through it, off the opal glass and up again: the
    picture times itself. Dark and dense, but there."""
    if env.glow < 1:
        c.saveLayer(r, skia.Paint(BlendMode=skia.BlendMode.kMultiply, Alphaf=1 - env.glow))
        picture(c, env, f.photo, r, crop=f.crop)
        c.restore()
        c.drawRect(r, ink((150, 160, 172), .10 * (1 - env.glow), BlendMode=skia.BlendMode.kScreen))      # and the gloss of the film itself


def _lettering(c, env, it, print_):
    small = it.kind == '135'
    size, up, dn = (1.5, -it.h / 2 + 1.52, it.h / 2 - .52) if small else (1.75, -it.h / 2 + 2.12, it.h / 2 - .82) if it.kind == '4x5' else (1.75, -it.h / 2 + 1.98, it.h / 2 - .72)
    for f in it.frames:
        a, p = f.gate[0], f.photo
        l, rr = f.x - a / 2, f.x + a / 2
        if env.plan['edge_number']:
            text(c, f"{p['n']}", l + 1.2, dn, size * 1.12, print_, BOLD)
            text(c, f"\u25b8 {p['n']}A", rr - .6, dn, size, print_, BOLD, 'r')
        if a > 26:
            if env.plan['edge_date']:
                text(c, _date(p), f.x, dn, size * .86, print_, MONO, 'c', .9)
            text(c, _edge(env, p), l + 1.2, up, size * .9, print_, BOLD, track=.04)
        elif it.frames.index(f) % 2 == 0:
            text(c, _edge(env, p) if env.plan['edge_text'] is False or env.plan['edge_text'] else p['camera'] or '', l, up, size * .9, print_, BOLD, track=.04)


def _sheen(c, env, it, path):
    """Acetate mirrors a dim window at the far side of the room: nothing from overhead, a sliding band once the camera leans."""
    k = math.sin(math.radians(env.eye.tilt)) ** 2
    if k < .02:
        return
    v, h, a = env.eye, math.radians(env.eye.rot), math.radians(it.rot)
    ux, uy = math.sin(h), -math.cos(h)                               # away from the camera, on the table
    lx, ly = ux * math.cos(a) + uy * math.sin(a), -ux * math.sin(a) + uy * math.cos(a)
    far = (v.x - it.x) * ux + (v.y - it.y) * uy + v.w * .16 + it.lean[0] * 9 + it.lean[1] * 9          # each piece leans its own way, so bands never line up
    span = v.w * .20
    p, q = far - span, far + span
    c.drawPath(path, skia.Paint(AntiAlias=True, BlendMode=skia.BlendMode.kScreen, Shader=linear(
        (lx * p, ly * p), (lx * q, ly * q), [rgba((226, 236, 240), t * k) for t in (.04, .10, .34, .12, .05)], [0, .3, .52, .7, 1])))


def mount(c, env, it):
    """A two-part plastic mount. Its window hides the film's edge; relief and light are in mount.py."""
    f = it.frames[0]
    box = skia.Rect.MakeXYWH(-it.w / 2, -it.h / 2, it.w, it.h)
    r = skia.Rect.MakeXYWH(-f.w / 2, -f.h / 2, f.w, f.h)
    outer, hole = skia.RRect.MakeRectXY(box, M.ROUND, M.ROUND), skia.RRect.MakeRectXY(r, .25, .25)
    c.save()
    c.clipRect(r, skia.ClipOp.kDifference, True)
    shadow(c, it.w + .8, it.h + .8, 2.2, .8, .45)
    c.restore()
    c.save()
    at(c, M.THICK * .45)
    big = r.makeOutset(f.w * .012, f.h * .012)
    picture(c, env, f.photo, big, crop=f.crop, body=env.body, wall=env.body)
    _unlit(c, env, f, big)
    gloss = skia.Path()
    gloss.addRect(big)
    _sheen(c, env, it, gloss)
    c.restore()
    if env.eye.tilt > 1:                                             # its side, as a stack: two halves and the seam between them
        for i in range(12):
            c.save()
            at(c, i / 12 * M.THICK)
            c.drawDRRect(outer, hole, ink(mul(S.MOUNT_RIM, .55 if i in (5, 6) else 1 + .03 * i)))
            c.restore()
    at(c, M.THICK)
    a, b, k = math.radians(env.eye.rot), math.radians(it.rot), math.sin(math.radians(env.eye.tilt))
    lean = (-math.sin(a - b) * k, math.cos(a - b) * k)
    c.drawDRRect(outer, hole, skia.Paint(Shader=M.face((f.w / 2, f.h / 2), lean, env.scale, env.glow, it.seed), AntiAlias=True, Dither=True))
    y = it.h / 2 - 3.7 if f.h < 36 else it.h / 2 - 2.6
    if env.plan['edge_text']:
        text(c, env.plan['edge_text'], -17.5, y, 1.9, S.MOUNT_PRINT, MONO, track=.04, alpha=.85)
    if env.scale > 4 and env.plan['edge_number']:                    # labs stamp a small counter number, nothing else
        text(c, f"{f.photo['n']:03d}", 17.5, y, 1.9, S.MOUNT_PRINT, MONO, 'r', .85, .12)


def sheet(c, env, it):
    """The photograph on rag paper. Nothing else."""
    f = it.frames[0]
    picture(c, env, f.photo, skia.Rect.MakeXYWH(-f.w / 2, -f.h / 2, f.w, f.h), crop=f.crop)


KIND = {'135': strip, '120': strip, '4x5': strip, 'slide': mount, 'print': sheet}


# --- the editor's hand ----------------------------------------------------------------------------------------------
def wax(c, w, h, seed, u, room=.55):
    """A wax-pencil loop round a chosen frame, drawn at the speed of a hand; `room` is how far outside the picture it runs."""
    if u <= 0:
        return
    rng = random.Random(seed)
    a0, wob = rng.uniform(-2.5, -2.0), [rng.uniform(-.016, .016) for _ in range(4)]
    path, n = skia.Path(), 120
    q = lambda v: math.copysign(abs(v) ** (.34 if room < 1 else .2), v)
    for i in range(int(n * u) + 1):
        a = a0 + 2 * math.pi * 1.06 * i / n
        e = 1 + sum(k * math.sin((j + 1) * a + j) for j, k in enumerate(wob)) + .022 * i / n
        x, y = (w / 2 + room) * q(math.cos(a)) * e, (h / 2 + room + .4) * q(math.sin(a)) * e
        path.lineTo(x, y) if i else path.moveTo(x, y)
    stroke = dict(Style=skia.Paint.kStroke_Style, StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join)
    # wax skips over acetate: a soft body and a few dry strands that wander on their own
    c.drawPath(path, ink(S.CHINAGRAPH, .62, StrokeWidth=.40, **stroke))
    for k in range(6):
        c.save()
        c.translate(rng.uniform(-.17, .17), rng.uniform(-.17, .17))
        c.drawPath(path, ink(S.CHINAGRAPH, rng.uniform(.5, .9), StrokeWidth=rng.uniform(.07, .15),
                             PathEffect=skia.DiscretePathEffect.Make(rng.uniform(.5, 1.1), .09, seed + k), **stroke))
        c.restore()


def _lines(s):
    return (s.split('\n', 1) + [''])[:2]


def label(c, s, x, y, size, color, muted, alpha=1.0):
    """A museum label: a name, and under it, if there is a second line, one small fact. (x, y) is its top left corner."""
    a, b = _lines(s)
    text(c, a, x, y + size * .8, size, color, SERIF, alpha=alpha)
    if b:
        text(c, b, x, y + size * 1.72, size * .48, muted, MONO, alpha=alpha, track=.03)


def card(c, s, x, y, size, u, behind, sf):
    """The same label on the screen, standing on (x, y): bare where it can be read, on a slip of paper where it could not."""
    if u <= .01:
        return
    a, b = _lines(s)
    high = size * (1.95 if b else 1.05)
    if behind == 'table':
        label(c, s, x, y - high, size, sf.ink, sf.muted, u)
        return
    if behind == 'photo':
        for paint, dy in ((skia.Paint(ColorFilter=skia.ColorFilters.Blend(rgba((0, 0, 0)), skia.BlendMode.kSrcIn), ImageFilter=skia.ImageFilters.Blur(size * .22, size * .22), Alphaf=.7 * u), 0), (skia.Paint(Alphaf=u), 0)):
            c.saveLayer(None, paint)
            label(c, s, x, y - high + dy, size, (250, 249, 246), (232, 230, 224))
            c.restore()
        return
    wide = max(sum(f.measureText(r) for f, r in _runs(q, n, k)) / 100 + .03 * k * len(q) for q, n, k in ((a, SERIF, size), (b, MONO, size * .48)))
    m = size * .7
    r = skia.Rect.MakeXYWH(x - m * .2, y - high - 2 * m + m * .2, wide + 2 * m, high + 2 * m)
    c.saveLayerAlpha(None, int(255 * u))
    c.drawRect(r.makeOffset(0, size * .08), skia.Paint(Color=rgba((0, 0, 0), .28), AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, size * .2)))
    c.drawRect(r, ink(S.CARD))
    label(c, s, r.left() + m, r.top() + m, size, (33, 31, 27), (112, 106, 96))
    c.restore()


def ask(c, s, W, H, typed, sent, u, sf):
    """The request itself: a plain message box with the words going in, then the button going down. `typed`, `sent`, `u`: 0 to 1."""
    if u <= .01:
        return
    m = min(W, H)
    size, pad = m * .034, m * .032
    full = sum(f.measureText(q) for f, q in _runs(s, SANS, size)) / 100
    wide, high = min(W * .88, max(m * .62, full + 3 * pad + size * 2.2)), size * 1.35 + 2 * pad
    x, y = (W - wide) / 2, H * .86 - high / 2 + (1 - u) * m * .02
    r = skia.Rect.MakeXYWH(x, y, wide, high)
    c.saveLayerAlpha(None, int(255 * u))
    c.drawRRect(skia.RRect.MakeRectXY(r.makeOffset(0, m * .006), high * .32, high * .32), skia.Paint(Color=rgba((0, 0, 0), .22), AntiAlias=True, MaskFilter=skia.MaskFilter.MakeBlur(skia.kNormal_BlurStyle, m * .012)))
    c.drawRRect(skia.RRect.MakeRectXY(r, high * .32, high * .32), ink((253, 253, 251)))
    n = int(round(len(s) * typed))
    w = text(c, s[:n], x + pad * 1.2, y + high / 2 + size * .36, size, (28, 28, 27), SANS) if n else 0
    if not sent:
        c.drawRect(skia.Rect.MakeXYWH(x + pad * 1.2 + w + size * .08, y + high / 2 - size * .55, size * .07, size * 1.1), ink((28, 28, 27), .8))
    q = size * (.92 - .12 * math.sin(math.pi * min(1, sent)))
    cx, cy = x + wide - pad - size * .75, y + high / 2
    c.drawCircle(cx, cy, q, ink((24, 24, 24) if typed >= 1 else (196, 196, 192)))
    stroke = ink((255, 255, 255), Style=skia.Paint.kStroke_Style, StrokeWidth=size * .13, StrokeCap=skia.Paint.kRound_Cap, StrokeJoin=skia.Paint.kRound_Join)
    a = skia.Path()
    a.moveTo(cx, cy + q * .45), a.lineTo(cx, cy - q * .42), a.moveTo(cx - q * .38, cy - q * .05), a.lineTo(cx, cy - q * .42), a.lineTo(cx + q * .38, cy - q * .05)
    c.drawPath(a, stroke)
    c.restore()
