"""The fast path: Skia on the GPU, one process, nothing on disk.

    photographs --decoder processes--> textures, loaded just before the camera needs them and dropped after
    each frame: shutter samples averaged in half float -> halation, grain, RGB to YUV in one shader -> read back Y and UV

Only 12 MB a 4K frame crosses back to the CPU, already in the encoder's own format.
"""
import sys
from collections import OrderedDict
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache, partial
from multiprocessing import get_context

import numpy as np
import skia

from . import negative, style as S
from .scan import load

FINISH = '''
uniform shader img; uniform shader halo; uniform shader noise;
uniform float bloom; uniform float2 at;
float3 done(float2 p) {
    float3 c = img.eval(p).rgb, h = halo.eval(p).rgb;
    c += bloom * max(h - c, 0.0);
    return clamp(c + (noise.eval(p + at).r - 0.50196) * %f, 0.0, 1.0);
}
float luma(float3 c) { return dot(c, float3(0.2126, 0.7152, 0.0722)); }
''' % (1 / S.NOISE_SCALE)
RGB = FINISH + 'half4 main(float2 p) { return half4(half3(done(p)), 1); }'
# No single-channel surface is available everywhere, so four bytes of a plane ride in one RGBA pixel.
Y = FINISH + '''
float y(float x, float r) { return (16.0 + 219.0 * luma(done(float2(x, r)))) / 255.0; }
half4 main(float2 p) {
    float x = floor(p.x) * 4.0 + 0.5;
    return half4(half(y(x, p.y)), half(y(x + 1.0, p.y)), half(y(x + 2.0, p.y)), half(y(x + 3.0, p.y)));
}'''
UV = FINISH + '''
float2 uv(float x, float r) {
    float3 c = done(float2(x, r));                  // on the corner of four pixels: linear sampling averages them
    float y = luma(c);
    return (128.0 + 224.0 * float2((c.b - y) / 1.8556, (c.r - y) / 1.5748)) / 255.0;
}
half4 main(float2 p) {
    float x = floor(p.x) * 4.0 + 1.0, r = floor(p.y) * 2.0 + 1.0;
    return half4(half2(uv(x, r)), half2(uv(x + 2.0, r)));
}'''
# Depth of field in one pass: a disc of taps whose radius grows away from the line in focus; squares stand in for linear light,
# so highlights stay bright. Wide discs read a quarter-size copy, which keeps 40 taps free of noise.
FOCUS = '''
uniform shader img; uniform shader soft; uniform float slope; uniform float dead; uniform float mid;
half4 main(float2 p) {
    float r = min(abs(p.y - mid) * slope - dead, 160.0);
    if (r < 0.6) return img.eval(p);
    float turn = 6.2831853 * fract(52.9829189 * fract(dot(p, float2(0.06711056, 0.00583715))));
    float w = smoothstep(5.0, 11.0, r);
    float3 a = float3(0.0);
    for (int i = 0; i < 40; ++i) {
        float t = float(i) * 2.3999632 + turn;
        float2 q = p + r * sqrt((float(i) + 0.5) / 40.0) * float2(cos(t), sin(t));
        float3 c = mix(img.eval(q).rgb, soft.eval(q).rgb, w);
        a += c * c;
    }
    return half4(half3(sqrt(a / 40.0)), 1);
}'''
LINEAR = skia.SamplingOptions(skia.FilterMode.kLinear)
TRILINEAR = skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kLinear)
AHEAD = (0, 1.5, 3, 4.5, 6, 8)      # seconds of film; a hold renders in a fraction of the second that decoding 100 MP takes
GRAZING = skia.SamplingOptions.Aniso(8)
THUMB = 1280
MSAA = 4                         # where Skia allows it; without it Skia rasterises every perforated outline on the CPU and uploads a mask


def _decode(path, side, scan):
    a = load(path, side)
    out = {'pos': negative.invert(a), 'neg': a} if scan else {'pos': a}
    return {k: np.dstack([v, np.full(v.shape[:2], 255, np.uint8)]) for k, v in out.items()}


class Textures:
    """Small copies of every photograph, and full ones only around the shots that need them."""

    def __init__(self, film, folder, ctx):
        self.ctx, self.folder, self.film = ctx, folder, film
        # processes, not threads: Skia keeps the interpreter lock while it waits for the GPU, and a decoder thread would starve
        self.pool, self.big, self.jobs = ProcessPoolExecutor(4, get_context('spawn')), OrderedDict(), {}
        used = [p for p in film.by.values() if p['file'] in film.files]
        self.small = {n: self._upload(a) for n, a in [(p['n'], j.result()) for p, j in [(p, self._decode(p, THUMB)) for p in used]]}
        self.windows = {}
        for i, s in enumerate(film.shots):
            for f in [s.spec.get('photo'), *s.spec.get('photos', [])]:
                if f:
                    end = film.shots[i + 1].t0 + 1 if i + 1 < len(film.shots) else s.t1
                    zoom = max(1.35, s.spec.get('zoom') or (2.2 if s.do in ('detail', 'loupe') else 1))
                    start = s.t0 - 1.2
                    if film.line:                                    # the neighbours are in view all along, not only while moving
                        start, end = film.shots[max(0, i - 1)].t0 - 1.2, film.shots[min(len(film.shots) - 1, i + 1)].t1
                    self.windows.setdefault(f, []).append((start, end, min(8192, int(max(film.W, film.H) * zoom))))

    def _decode(self, p, side):
        return self.pool.submit(_decode, self.folder / p['file'], side, p['negative'])

    def _upload(self, arrays):
        return {k: skia.Image.fromarray(a, colorType=skia.kRGBA_8888_ColorType, copy=False)
                .makeTextureImage(self.ctx, skia.GrMipmapped.kYes, skia.Budgeted.kNo) for k, a in arrays.items()}

    def close(self):
        self.pool.shutdown(cancel_futures=True)
        self.small, self.big, self.jobs = {}, OrderedDict(), {}

    def _want(self, p, t):
        """The size needed around time t, or None when no shot is near."""
        sides = [side for a, b, side in self.windows.get(p['file'], ()) if a <= t <= b]
        return max(sides) if sides else None

    def advance(self, t):
        for f in self.windows:
            p = self.film.by[f]
            for ahead in AHEAD:
                side = self._want(p, t + ahead)
                if side and (f, side) not in self.jobs and (f, side) not in self.big:
                    self.jobs[f, side] = self._decode(p, side)
        for store in (self.jobs, self.big):
            for f, side in list(store):
                if not any(self._want(self.film.by[f], t + a) == side for a in (-.1, *AHEAD)):
                    del store[f, side]

    def get(self, p, kind, px):
        small = self.small[p['n']]
        img = small.get(kind)
        side = px > THUMB * .9 and self._want(p, self.film.now)
        if side and img:
            key = p['file'], side
            if key not in self.big:
                self.big[key] = self._upload((self.jobs.pop(key, None) or self._decode(p, side)).result())
            img = self.big[key].get(kind)
        return img, GRAZING if self.film.eye.tilt > 12 else TRILINEAR


@lru_cache(None)
def _context():
    """One per process and never torn down: textures freed after their context is gone take the process with them."""
    import moderngl
    gl = moderngl.create_standalone_context()
    if gl.info['GL_RENDERER'].lower().startswith(('llvmpipe', 'softpipe', 'gdi')):
        raise RuntimeError('software OpenGL')
    ctx = skia.GrDirectContext.MakeGL()
    if ctx is None:
        raise RuntimeError('Skia could not use this OpenGL')
    return gl, ctx


def _target(ctx, w, h, color, samples=0):
    """Skia refuses multisampling on every Intel GPU, on purpose; its own antialiasing on that GPU still beats leaving it."""
    for n in dict.fromkeys((samples, 0)):
        s = skia.Surface.MakeRenderTarget(ctx, skia.Budgeted.kNo, skia.ImageInfo.Make(w, h, color, skia.kPremul_AlphaType), n)
        if s is not None:
            return s
    raise RuntimeError(f'no {color} surface')


def probe():
    """The name of the GPU that will draw, once it has given up the surfaces a film needs: a context alone proves little."""
    gl, ctx = _context()
    for color, samples in ((skia.kRGBA_8888_ColorType, MSAA), (skia.kRGBA_F16_ColorType, 0)):
        _target(ctx, 64, 64, color, samples)
    return f"{gl.info['GL_RENDERER']} ({gl.info['GL_VENDOR']})"


def idle_nvidia():
    """On a laptop with two GPUs the driver picks one by executable, and nothing Python can call changes its mind."""
    if sys.platform == 'win32':
        exe = getattr(sys, '_base_executable', None) or sys.executable      # the one in .venv only launches this one
        return f'the NVIDIA GPU only encodes. To draw on it too: NVIDIA Control Panel > Manage 3D settings > Program Settings, add {exe}, choose "High-performance NVIDIA processor"'
    return 'the NVIDIA GPU only encodes. To draw on it too, set __NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia'


class Gpu:
    def __init__(self, film, folder):
        self.gl, self.ctx = _context()
        self.film = film
        W, H = film.W, film.H

        target = partial(_target, self.ctx)
        self.one = target(W, H, skia.kRGBA_8888_ColorType, MSAA)
        self.sum, self.sharp = target(W, H, skia.kRGBA_F16_ColorType), target(W, H, skia.kRGBA_F16_ColorType)
        self.one2, self.sum2 = target(W // 2, H // 2, skia.kRGBA_8888_ColorType, MSAA), target(W // 2, H // 2, skia.kRGBA_F16_ColorType)
        self.half, self.quarter = (target(W // k, H // k, skia.kRGBA_F16_ColorType) for k in (2, 4))
        self.tiny, self.rgb = target(W // 8, H // 8, skia.kRGBA_8888_ColorType), target(W, H, skia.kRGBA_8888_ColorType)
        self.y, self.uv = target((W + 3) // 4, H, skia.kRGBA_8888_ColorType), target((W + 3) // 4, H // 2, skia.kRGBA_8888_ColorType)
        self.fx = {k: skia.RuntimeEffect.MakeForShader(v) for k, v in (('focus', FOCUS), ('rgb', RGB), ('y', Y), ('uv', UV))}
        self.fx = {k: getattr(v, 'effect', v) for k, v in self.fx.items()}
        n = S.noise(1024, 1024, min(W, H), S.GRAIN if film.surface.lamp else 0)
        self.noise = skia.Image.fromarray(np.dstack([n, n, n, np.full_like(n, 255)]).copy(), colorType=skia.kRGBA_8888_ColorType).makeTextureImage(self.ctx)
        film.images = Textures(film, folder, self.ctx)

    def _draw(self, n):
        film, W, H = self.film, self.film.W, self.film.H
        times, smear = film.shutter(n, finest=3.0, most=24)
        film.images.advance(n / film.fps)
        # the cost is pixels: where the whole picture smears across several of them, half size looks the same
        one, total = (self.one2, self.sum2) if smear > 5 and min(W, H) > 1200 else (self.one, self.sum)
        out = total.getCanvas()
        for i, t in enumerate(times):
            v = film.paint(one.getCanvas(), t, one.width(), one.height())
            out.drawImage(one.makeImageSnapshot(), 0, 0, skia.SamplingOptions(),
                          skia.Paint(Alphaf=1 / (i + 1), BlendMode=skia.BlendMode.kSrcOver if i else skia.BlendMode.kSrc))
        img = total.makeImageSnapshot()
        if total is not self.sum:
            self.sum.getCanvas().drawImageRect(img, skia.Rect.MakeWH(W, H), LINEAR, skia.Paint(BlendMode=skia.BlendMode.kSrc))
            img = self.sum.makeImageSnapshot()
        img, held = self._focus(img, v)
        if film.words(n / film.fps):
            film.overlay(held.getCanvas(), n / film.fps)
            img = held.makeImageSnapshot()
        bloom = film.bloom(v)
        if bloom:
            c = self.tiny.getCanvas()
            s = min(W, H) / 8 * .011
            c.drawImageRect(img, skia.Rect.MakeWH(W // 8, H // 8), TRILINEAR, skia.Paint(BlendMode=skia.BlendMode.kSrc, ImageFilter=skia.ImageFilters.Blur(s, s, skia.TileMode.kClamp)))
        halo = self.tiny.makeImageSnapshot()
        clamp, wrap = skia.TileMode.kClamp, skia.TileMode.kRepeat
        kids = {'img': img.makeShader(clamp, clamp, LINEAR), 'halo': halo.makeShader(clamp, clamp, LINEAR, skia.Matrix.Scale(W / (W // 8), H / (H // 8))),
                'noise': self.noise.makeShader(wrap, wrap, skia.SamplingOptions())}
        at = np.random.default_rng(n).integers(0, 1024, 2)
        return kids, bloom, [float(at[0]), float(at[1])]

    def _focus(self, img, v):
        slope, dead = self.film.focus(v)
        W, H = self.film.W, self.film.H
        if slope * H / 2 <= dead + .6:
            return img, self.sum
        small = img
        for s in (self.half, self.quarter):
            s.getCanvas().drawImageRect(small, skia.Rect.MakeWH(s.width(), s.height()), LINEAR, skia.Paint(BlendMode=skia.BlendMode.kSrc))
            small = s.makeImageSnapshot()
        b, clamp = skia.RuntimeShaderBuilder(self.fx['focus']), skia.TileMode.kClamp
        b.setChild('img', img.makeShader(clamp, clamp, LINEAR))
        b.setChild('soft', small.makeShader(clamp, clamp, LINEAR, skia.Matrix.Scale(W / small.width(), H / small.height())))
        for k, x in (('slope', slope), ('dead', dead), ('mid', H / 2)):
            b.setUniform(k, float(x))
        self.sharp.getCanvas().drawPaint(skia.Paint(Shader=b.makeShader(), BlendMode=skia.BlendMode.kSrc))
        return self.sharp.makeImageSnapshot(), self.sharp

    def _finish(self, surface, name, parts):
        kids, bloom, at = parts
        b = skia.RuntimeShaderBuilder(self.fx[name])
        for k, v in kids.items():
            b.setChild(k, v)
        b.setUniform('bloom', float(bloom))
        b.setUniform('at', at)
        surface.getCanvas().drawPaint(skia.Paint(Shader=b.makeShader(), BlendMode=skia.BlendMode.kSrc))

    def _read(self, surface):
        info = surface.imageInfo()
        a = np.empty((info.height(), info.width(), 4), np.uint8)
        if not surface.readPixels(info, a, info.width() * 4, 0, 0):
            raise RuntimeError('GPU read-back failed')
        return a

    def frame(self, n):
        self._finish(self.rgb, 'rgb', self._draw(n))
        return self._read(self.rgb)[..., :3].copy()

    def nv12(self, n):
        parts = self._draw(n)
        self._finish(self.y, 'y', parts)
        self._finish(self.uv, 'uv', parts)
        planes = [self._read(s) for s in (self.y, self.uv)]
        return [np.ascontiguousarray(a.reshape(a.shape[0], -1)[:, :self.film.W]) for a in planes]
