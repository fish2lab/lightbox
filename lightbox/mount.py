"""A plastic slide mount, lit rather than coloured in: its relief is a height field, and light does the rest.

Taken from photographs of Gepe-style and lab mounts: two halves 2.3 mm thick together, a rounded raised border, a shallow
field, a step down to the window, locating pins in the corners, a slot at either side, and the fine tooth of the mould. Over a
lamp it is translucent: thin parts glow, the walls of the window catch the light, and the room only grazes its relief.
"""
from functools import lru_cache

import skia

SIDE, THICK, ROUND = 50.0, 2.3, 2.2

RELIEF = '''
uniform float2 win;                 // half the opening
uniform float2 eye;                 // which way the camera leans, times the sine of how far
uniform float fine;                 // pixels per millimetre
uniform float glow;                 // the lamp
uniform float seed;
float box(float2 p, float2 b, float r) { float2 q = abs(p) - b + r; return length(max(q, float2(0))) + min(max(q.x, q.y), 0.0) - r; }
float hash(float2 p) { float3 q = fract(float3(p.xyx) * 0.1031); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
float tooth(float2 p) {
    float2 i = floor(p), f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + float2(1, 0)), f.x), mix(hash(i + float2(0, 1)), hash(i + float2(1, 1)), f.x), f.y);
}
float relief(float2 p) {
    float o = -box(p, float2(25.0), 2.2), w = box(p, win, 0.25);
    float h = 0.60 * sqrt(clamp(o / 0.9, 0.0, 1.0) * (2.0 - clamp(o / 0.9, 0.0, 1.0)));
    h -= 0.16 * smoothstep(1.7, 2.0, o);
    h -= 0.34 * (1.0 - smoothstep(1.25, 1.6, w));
    h -= 0.45 * (1.0 - smoothstep(0.0, 0.4, w));
    float pin = length(abs(p) - float2(21.0));
    h -= 0.30 * (1.0 - smoothstep(0.95, 1.12, pin));
    h += 0.34 * (1.0 - smoothstep(0.50, 0.72, pin));
    h -= 0.42 * (1.0 - smoothstep(-0.05, 0.16, box(float2(abs(p.x) - 21.4, p.y), float2(0.42, 1.7), 0.42)));
    float k = clamp((fine - 6.0) / 20.0, 0.0, 1.0);
    return h + k * (0.020 * tooth(p * 6.0 + seed) + 0.011 * tooth(p * 15.0 + seed));
}
half4 main(float2 p) {
    float e = max(0.03, 0.6 / fine);
    float h = relief(p);
    float2 d = float2(relief(p + float2(e, 0)) - relief(p - float2(e, 0)), relief(p + float2(0, e)) - relief(p - float2(0, e))) / (2.0 * e);
    float3 n = normalize(float3(-d, 1.0)), l = normalize(float3(-0.50, -0.68, 0.60)), v = normalize(float3(eye, 1.0));
    float w = box(p, win, 0.25);
    float lit = max(0.0, dot(n, l)), gloss = pow(max(0.0, dot(n, normalize(l + v))), 26.0);
    float3 room = float3(0.262, 0.264, 0.272) * (0.30 + 0.95 * lit) + 0.10 * gloss;
    float3 lamp = float3(0.158, 0.148, 0.138) * (1.35 - 0.75 * h);                      // through the plastic, warmer for the trip
    float wall = exp(-max(w, 0.0) / 0.34) * clamp(dot(n.xy, -normalize(p)) * 1.3 + 0.25, 0.0, 1.0);
    lamp += float3(0.42, 0.42, 0.39) * wall + float3(0.050, 0.052, 0.048) * exp(-max(w, 0.0) / 2.4);
    float tint = 0.97 + 0.06 * hash(float2(seed, 3.0));
    float shade = 1.0 - 0.10 * (p.y + p.x * 0.5) / 25.0;
    return half4(half3((room * mix(2.1, 1.0, glow) * shade + lamp * glow) * tint), 1);
}'''


@lru_cache(None)
def _relief():
    e = skia.RuntimeEffect.MakeForShader(RELIEF)
    return getattr(e, 'effect', e)


def face(win, eye, fine, glow, seed):
    b = skia.RuntimeShaderBuilder(_relief())
    for k, v in (('win', [float(x) for x in win]), ('eye', [float(x) for x in eye]), ('fine', float(fine)), ('glow', float(glow)), ('seed', float(seed % 97))):
        b.setUniform(k, v)
    return b.makeShader()
