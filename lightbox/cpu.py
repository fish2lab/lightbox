"""The fallback where there is no usable GPU: the same drawing on every core, photographs shared through memory-mapped files."""
import cv2
import numpy as np
import skia

from . import pixels, style as S
from .film import Film


class Cpu:
    def __init__(self, args, cache):
        self.film = Film(*args)
        self.film.images = pixels.Mapped(cache)
        self.noise = S.noise(self.film.H + 256, self.film.W + 256, min(self.film.W, self.film.H), S.GRAIN if self.film.surface.lamp else 0).astype(np.float32)

    def _focus(self, img, v):
        """Blur depends on the row alone, so a few whole-frame blurs, mixed row by row, stand in for the GPU's disc."""
        slope, dead = self.film.focus(v)
        H = self.film.H
        r = np.clip(np.abs(np.arange(H) + .5 - H / 2) * slope - dead, 0, None).astype(np.float32)
        if r.max() < .6:
            return img
        out, lo = img.copy(), 0.0
        for hi in r.max() * np.array([.12, .3, .6, 1]):
            blur = cv2.sqrt(cv2.GaussianBlur(img * img, (0, 0), float(hi) / 2))
            k = np.clip((r - lo) / (hi - lo), 0, 1)[:, None, None]
            out, lo = out * (1 - k) + blur * k, hi
        return out

    def frame(self, n):
        film = self.film
        W, H = film.W, film.H
        times, smear = film.shutter(n, finest=4, most=18)
        w, h = (W // 2, H // 2) if smear > 7 and min(W, H) > 1200 else (W, H)          # smeared anyway: half size is plenty
        w, h = w - w % 2, h - h % 2
        buf, acc = np.zeros((h, w, 4), np.uint8), np.zeros((h, w, 3), np.float32)
        page = skia.Surface(buf, colorType=skia.kRGBA_8888_ColorType)
        for t in times:
            v = film.paint(page.getCanvas(), t, w, h)
            cv2.accumulate(cv2.cvtColor(buf, cv2.COLOR_RGBA2RGB), acc)
        img = acc / len(times)
        if (w, h) != (W, H):
            img = cv2.resize(img, (W, H), interpolation=cv2.INTER_CUBIC)
        img = self._focus(img, v)
        if film.words(n / film.fps):
            page = np.dstack([np.clip(img + .5, 0, 255).astype(np.uint8), np.full((H, W), 255, np.uint8)]).copy()
            film.overlay(skia.Canvas(page, colorType=skia.kRGBA_8888_ColorType), n / film.fps)
            img = page[..., :3].astype(np.float32)
        m = film.bloom(v)
        if m:
            small = cv2.resize(img, (W // 8, H // 8), interpolation=cv2.INTER_AREA)
            halo = cv2.resize(cv2.GaussianBlur(small, (0, 0), min(W, H) / 8 * .011), (W, H), interpolation=cv2.INTER_LINEAR)
            img = img + m * np.maximum(halo - img, 0)
        y, x = np.random.default_rng(n).integers(0, 256, 2)
        g = (self.noise[y:y + H, x:x + W] - 128) / S.NOISE_SCALE
        return np.clip(img + g[..., None] + .5, 0, 255).astype(np.uint8)
