"""Colour negatives, both ways, in density space.

A negative stores log exposure as dye density on top of an orange base: D = Dbase + gamma * logE. Inverting pixel values
subtracts light; the mask is a *density* offset, so it only cancels per channel after a logarithm. That is all "removing the
orange mask" is: find each channel's clearest point (base) and densest point, stretch between them, go back to light.
"""
import cv2
import numpy as np

GAMMA = np.array([0.58, 0.64, 0.70], np.float32)
BASE = np.array([0.03, 0.45, 0.82], np.float32)          # density of clear film, measured on a photographed light box: blue is held back most
FLOOR = 10 ** -2.2


def to_linear(x):
    x = np.asarray(x, np.float32) / (65535 if x.dtype == np.uint16 else 255)
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4).astype(np.float32)


def to_srgb8(x):
    x = np.clip(x, 0, 1)
    return (np.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - 0.055) * 255 + 0.5).astype(np.uint8)


def expose(rgb):
    """A positive photograph -> how its negative would look on the lamp (simulation)."""
    log_e = np.log10(np.maximum(to_linear(rgb), FLOOR)) - np.log10(FLOOR)
    return to_srgb8(10 ** -(BASE + GAMMA * log_e))


def invert(rgb, clip=0.15, strength=0.6):
    """A scanned negative -> positive. Works from the frame alone; include a sliver of clear rebate for a true base.

    clip: percent of pixels ignored at either end (dust, light leaks). strength: how far to pull a leftover cast to grey.
    """
    density = -np.log10(np.maximum(to_linear(rgb), 1e-4))
    small = cv2.resize(density, (512, max(1, 512 * rgb.shape[0] // rgb.shape[1])), interpolation=cv2.INTER_AREA).reshape(-1, 3)
    lo, hi = np.percentile(small, clip, axis=0), np.percentile(small, 100 - clip, axis=0)
    span = np.maximum(hi - lo, 0.05)
    x = (density - lo.astype(np.float32)) / span.astype(np.float32)              # 0 = unexposed, 1 = brightest highlight
    mid = np.median((small - lo) / span, axis=0)
    gamma = np.log(np.clip(mid.mean(), .05, .95)) / np.log(np.clip(mid, .05, .95))   # line up the channels' midtones
    x = np.clip(x, 0, 1) ** (1 + strength * (gamma - 1)).astype(np.float32)
    lin = 10 ** ((x - 1) * 2.2) - FLOOR
    return to_srgb8(lin / (1 - FLOOR))


# The whole way from negative to positive, frame by frame, as it happens in density: `mask` takes the orange base away, which
# leaves a pale, still inverted picture; `turn` then swings the slope of the tone curve from minus to plus, through grey.
# It is one operation on every pixel at once, so nothing sweeps across the picture.
# With no scan at hand the negative is worked out from the photograph, plus what real dyes do and an inversion need not know:
# each layer also absorbs its neighbours' light, so a negative stays amber to brown, never blue
DEVELOP = '''
uniform shader photo;
uniform shader film;
uniform float scanned;
uniform float mask;
uniform float turn;
float3 lin(float3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, float3(2.4)), step(0.04045, c)); }
float3 srgb(float3 c) { return mix(c * 12.92, 1.055 * pow(c, float3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
half4 main(float2 p) {
    float3 good = log2(max(lin(photo.eval(p).rgb), float3(%f))) / 3.3219281;
    float3 e = good + 2.2;
    e = mix(e, float3(dot(e, float3(0.3, 0.5, 0.2))), 0.68) + 0.12;
    float3 base = float3(%f, %f, %f);
    float3 l = -base - float3(%f, %f, %f) * e;
    if (scanned > 0.5) { l = log2(max(lin(film.eval(p).rgb), float3(0.0001))) / 3.3219281; }
    l = mix(l + mask * base, good, turn);
    return half4(half3(srgb(clamp(exp2(3.3219281 * l), 0.0, 1.0))), 1);
}''' % (FLOOR, *BASE, *GAMMA)


# A transparency on a lamp is dye, not numbers: its whites are the lamp seen through a little fog, so they are never as bright as
# the bare glass beside them; its slope is steeper than the scene's; its grain belongs to the film, not to the screen. In a
# mount the walls of the window keep slanting light from the edge of the picture. `body` 0 is the photograph as a file.
TRANSMIT = '''
uniform shader photo;
uniform float3 lamp;
uniform float4 window;              // left, top, right, bottom
uniform float wall;
uniform float body;
uniform float fine;                 // pixels per millimetre
float3 lin(float3 c) { return mix(c / 12.92, pow((c + 0.055) / 1.055, float3(2.4)), step(0.04045, c)); }
float3 srgb(float3 c) { return mix(c * 12.92, 1.055 * pow(c, float3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
float hash(float2 p) { float3 q = fract(float3(p.xyx) * 0.1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
float clump(float2 p) {
    float2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + float2(1, 0)), f.x), mix(hash(i + float2(0, 1)), hash(i + float2(1, 1)), f.x), f.y) - 0.5;
}
half4 main(float2 p) {
    float3 c = photo.eval(p).rgb;
    float3 d = -log2(max(lin(c), float3(0.0008))) / 3.3219281;
    float2 q = p - window.xy + 7.0;
    float g = (clump(q * 21.0) + 0.7 * clump(q * 43.0)) * clamp((fine - 12.0) / 24.0, 0.0, 1.0);
    d = float3(0.065, 0.074, 0.108) + 1.09 * d;
    d += 0.11 * g * d / (0.35 + d * d);
    float2 e = min(p - window.xy, window.zw - p);
    float3 t = 0.994 * exp2(-3.3219281 * d) + 0.0035;
    t *= (1.0 - wall * 0.50 * exp(-max(e.x, 0.0) / 0.75)) * (1.0 - wall * 0.50 * exp(-max(e.y, 0.0) / 0.75));
    return half4(half3(mix(c, srgb(clamp(t * lin(lamp), 0.0, 1.0)), body)), 1);
}'''


def rebate(mask, turn):
    """What the same treatment makes of the clear film round the picture: orange, then clear, then black."""
    return tuple(int(v) for v in to_srgb8(10 ** ((-BASE * (1 - mask)) * (1 - turn) - 2.6 * turn)))


def looks_negative(rgb):
    """Two things only a masked negative does at once: its clearest areas are orange, and its red never gets near black
    (even the densest highlight passes some). A warm, dim photograph has the first without the second."""
    p = np.asarray(rgb, np.float32).reshape(-1, 3)
    top = p[p.sum(1) >= np.percentile(p.sum(1), 90)].mean(0)
    return bool(top[0] > 1.3 * top[2] and top[0] > top[1] > top[2] and np.percentile(p[:, 0], 2) > 42
                and np.mean(p[:, 2] < p[:, 0] * .85) > .5)
