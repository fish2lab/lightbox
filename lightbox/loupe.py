"""The stand loupe, traced ray by ray: a bell of clear acrylic, a ribbed black ring, a thin lens.

Drawn as shapes it always looked like a sticker, because everything that makes a loupe look like one is light being bent: the
film breaks at the rim of the skirt, the ring mirrors the lamp under it, the magnified picture swims against the frame when the
glass moves. So the shader follows each pixel's ray through the parts and asks the table, already drawn, what it lands on.
Lengths are in lens radii. Proportions follow photographs of the Agfa Lupe 8x and similar loupes on a light box.
"""
import math
from functools import lru_cache

import skia

HIGH = 1.5                                           # the lens above the film
REACH = 1.95                                         # nothing of it lies further out than this

CODE = '''
uniform shader scene;
uniform shader fine;
uniform float4 cam;        // centre x, y in px, px per mm, distance in mm
uniform float2 lean;       // sin, cos of the tilt
uniform float3 foot;       // where it stands (mm from the view centre) and the lens radius
uniform float4 near_;      // the finely drawn patch: centre in mm, px per mm, half size in mm
uniform float bend;        // lens height over focal length
uniform float aa;
uniform float3 lamp;

const float HIGH = 1.5;

float seg(float2 p, float2 a, float2 b) {
    float2 q = p - a, e = b - a;
    return length(q - e * clamp(dot(q, e) / dot(e, e), 0.0, 1.0));
}
float smin(float a, float b, float k) { float h = max(k - abs(a - b), 0.0) / k; return min(a, b) - h * h * k * 0.25; }
float shell(float3 p) {                                              // the bell
    float2 q = float2(length(p.xy), p.z);
    float d = seg(q, float2(1.30, 1.34), float2(1.35, 0.80));
    d = smin(d, seg(q, float2(1.35, 0.80), float2(1.56, 0.30)), 0.12);
    d = smin(d, seg(q, float2(1.56, 0.30), float2(1.80, 0.055)), 0.12);
    return d - 0.05;
}
float ring(float3 p) {
    float rho = length(p.xy);
    float band = smoothstep(1.37, 1.41, p.z) * (1.0 - smoothstep(1.76, 1.80, p.z));
    float rib = 0.5 + 0.5 * cos(atan(p.y, p.x) * 60.0);
    float outer = 1.47 - 0.034 * band * rib * rib;
    float2 half_ = float2((outer - 1.05) * 0.5, 0.35);
    float2 q = abs(float2(rho - (outer + 1.05) * 0.5, p.z - 1.61)) - half_ + 0.045;
    float d = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - 0.045;
    return max(d, (1.07 + (p.z - 1.62) * 0.62 - rho) * 0.85);         // the eyecup opens upward
}
float3 table(float2 mm) {
    float2 q = (mm - near_.xy);
    float3 c;
    if (max(abs(q.x), abs(q.y)) < near_.w) {
        c = fine.eval((q + near_.w) * near_.z).rgb;
    } else {
        float k = max(0.2, 1.0 - mm.y * lean.x / cam.w);
        c = scene.eval(clamp(cam.xy + cam.z * float2(mm.x, mm.y * lean.y) / k, float2(1.0), 2.0 * cam.xy - 1.0)).rgb;
    }
    return c * c;
}
float3 around(float3 p, float3 d, float soft) {                                  // the lit table below, a dim room with one window above
    if (d.z < -0.03) {
        float2 h = p.xy - d.xy * p.z / d.z;
        float far = smoothstep(3.0, 9.0, length(h));
        return mix(table(foot.xy + h * foot.z), lamp, far);
    }
    float3 w = normalize(float3(-0.42, -0.62, 0.70));
    float3 u = normalize(cross(w, float3(0.0, 0.0, 1.0))), v = cross(u, w);
    float2 q = float2(dot(d, u), dot(d, v)) / max(dot(d, w), 0.05);
    float pane = (1.0 - smoothstep(0.26 - soft, 0.26 + soft, abs(q.x))) * (1.0 - smoothstep(0.34 - soft, 0.34 + soft, abs(q.y))) * step(0.0, dot(d, w));
    return float3(0.035, 0.037, 0.04) * (1.0 + d.z) + pane * float3(1.0, 1.1, 1.2) + lamp * 0.25 * smoothstep(0.35, -0.03, d.z);
}
float fresnel(float c) { float m = 1.0 - clamp(c, 0.0, 1.0); float m2 = m * m; return 0.04 + 0.96 * m2 * m2 * m; }

float4 trace(float2 px) {
    float2 s = (px - cam.xy) / cam.z;
    float3 eye = float3(0.0, cam.w * lean.x, cam.w * lean.y);
    float3 d = normalize(float3(s.x, s.y * lean.y, -s.y * lean.x) - eye);
    float3 p = (eye - float3(foot.xy, 0.0)) / foot.z;
    p += d * max(0.0, (2.0 - p.z) / d.z);                            // start at the top of the thing
    float3 light = float3(0.0), pass = float3(1.0);
    float within = 0.0, met = 0.0;
    for (int hop = 0; hop < 7; hop++) {
        float t = 0.0, hit = 0.0;
        float ground = d.z < 0.0 ? -p.z / d.z : 1000.0;
        float glass = (HIGH - p.z) / d.z;
        float2 g = p.xy + d.xy * glass;
        if (glass < 0.002 || within > 0.5 || dot(g, g) > 1.12) { glass = 1000.0; }
        float stop = min(ground, glass);
        for (int i = 0; i < 44; i++) {
            float3 q = p + d * t;
            float a = shell(q), b = ring(q);
            float near = within > 0.5 ? min(-a, max(b, 0.0) + 0.002) : min(a, b);
            if (near < 0.0016) { hit = b < 0.004 ? 2.0 : 1.0; break; }
            t += near * 0.94;
            if (t > stop || t > 7.0) { break; }
        }
        if (hit < 0.5 || t > stop) {
            if (glass < ground && glass < 900.0) {                   // the lens
                met = 1.0;
                p = float3(g, HIGH);
                float rr = dot(g, g);
                float3 n = normalize(float3(g * 0.42, 1.0));
                if (d.z < 0.0) {
                    light += pass * fresnel(-dot(n, d)) * around(p, reflect(d, n), 0.10);
                    float3 n2 = normalize(float3(-g * 0.30, 1.0));   // and once more from its lower face
                    light += pass * 0.03 * around(p, reflect(d, n2), 0.16);
                    float2 way = d.xy / -d.z;
                    float k = bend * (1.0 + 0.10 * rr);
                    float2 to = g * (1.0 - k) + way * HIGH;
                    float2 fringe = g * bend * 0.005 * rr;           // colours part toward the rim
                    float rim = 1.0 - smoothstep(0.80, 1.06, sqrt(rr)) * 0.75;
                    float3 c = float3(table(foot.xy + (to + fringe) * foot.z).r, table(foot.xy + to * foot.z).g, table(foot.xy + (to - fringe) * foot.z).b);
                    light += pass * c * rim * 0.95;
                    return float4(light, 1.0);
                }
                d = normalize(float3(d.xy - g * bend / HIGH, d.z));
                p += d * 0.004;
                continue;
            }
            float3 land = p + d * ground;
            if (ground < 900.0) {
                float close = exp(-pow((length(land.xy) - 1.80) * 9.0, 2.0));
                light += pass * table(foot.xy + land.xy * foot.z) * (1.0 - 0.30 * close);
            } else { light += pass * around(p, d, 0.05); }
            return float4(light, met);
        }
        met = 1.0;
        p += d * t;
        float2 e = float2(0.0015, -0.0015);
        float3 n;
        if (hit > 1.5) {
            n = normalize(e.xyy * ring(p + e.xyy) + e.yyx * ring(p + e.yyx) + e.yxy * ring(p + e.yxy) + e.xxx * ring(p + e.xxx));
            float f = fresnel(-dot(n, d));
            float under = 0.5 - 0.5 * n.z;
            float3 c = float3(0.0065) + lamp * 0.020 * under * under + max(dot(n, normalize(float3(-0.4, -0.5, 0.75))), 0.0) * 0.016;
            float3 r = reflect(d, n);
            if (p.z > 1.60 && dot(r.xy, p.xy) < 0.0) { r.z = max(r.z, 0.25); }      // inside the eyecup one sees the eyecup
            float3 mirror = around(p, r, 0.30);
            light += pass * (c + f * 0.75 * min(mirror, float3(1.6)));
            return float4(light, 1.0);
        }
        n = normalize(e.xyy * shell(p + e.xyy) + e.yyx * shell(p + e.yyx) + e.yxy * shell(p + e.yxy) + e.xxx * shell(p + e.xxx));
        if (within > 0.5) {
            pass *= exp(-t * float3(0.34, 0.20, 0.24));               // acrylic is a little green along its length
            float3 o = refract(d, -n, 1.49);
            if (dot(o, o) < 0.5) { d = reflect(d, -n); p -= n * 0.005; }
            else { d = o; p += n * 0.006; within = 0.0; }
        } else {
            float f = fresnel(-dot(n, d));
            light += pass * f * around(p, reflect(d, n), 0.06);
            pass *= 1.0 - f;
            d = refract(d, n, 1.0 / 1.49);
            p -= n * 0.006;
            within = 1.0;
        }
    }
    return float4(light + pass * lamp * 0.5, 1.0);
}
half4 main(float2 p) {
    float3 sum = float3(0.0);
    float n = 0.0;
    for (int i = 0; i < 4; i++) {
        if (float(i) >= aa) { break; }
        float2 o = aa < 2.0 ? float2(0.0) : i == 0 ? float2(-0.125, -0.375) : i == 1 ? float2(0.375, -0.125) : i == 2 ? float2(0.125, 0.375) : float2(-0.375, 0.125);
        float4 c = trace(p + o);
        if (c.a < 0.5) { float3 b = scene.eval(p).rgb; c.rgb = b * b; }
        sum += c.rgb;
        n += 1.0;
    }
    return half4(half3(sqrt(clamp(sum / n, 0.0, 1.0))), 1.0);
}'''


@lru_cache(None)
def _effect():
    e = skia.RuntimeEffect.MakeForShader(CODE)
    return getattr(e, 'effect', e)


def stand(lens, aim, r):
    """Where to put it, in millimetres from the view centre, so that the eye finds `aim` through the middle of the lens."""
    ex, ey, ez = 0.0, lens.d * lens.sin, lens.d * lens.cos
    k = HIGH * r / ez
    return aim[0] + (ex - aim[0]) * k, aim[1] + (ey - aim[1]) * k


def draw(c, lens, aim, r, mag, patch, lamp, samples):
    """`aim` in millimetres from the view centre, already turned; `patch(canvas, side, half)` draws the table around it, flat."""
    x, y = stand(lens, aim, r)
    corner = [lens.at(x + i * REACH * r, y + j * REACH * r, z) for i in (-1, 1) for j in (-1, 1) for z in (0, 2 * r)]
    box = skia.Rect.MakeLTRB(min(p[0] for p in corner), min(p[1] for p in corner), max(p[0] for p in corner), max(p[1] for p in corner))
    if not box.intersect(skia.Rect.MakeWH(*lens.size)):
        return
    c.save()
    c.resetMatrix()
    scene = c.getSurface().makeImageSnapshot()
    half = 1.35 * r
    side = int(min(2600, max(64, 2 * half * lens.s * mag * 1.05)))
    s = c.makeSurface(skia.ImageInfo.Make(side, side, skia.kRGBA_8888_ColorType, skia.kPremul_AlphaType))
    patch(s.getCanvas(), side, half)
    b, edge = skia.RuntimeShaderBuilder(_effect()), skia.TileMode.kClamp
    how = skia.SamplingOptions(skia.FilterMode.kLinear)
    b.setChild('scene', scene.makeShader(edge, edge, how))
    b.setChild('fine', s.makeImageSnapshot().makeShader(edge, edge, how))
    for k, v in (('cam', [lens.cx, lens.cy, lens.s, lens.d]), ('lean', [lens.sin, lens.cos]), ('foot', [x, y, r]), ('near_', [*aim, side / (2 * half), half]),
                 ('bend', 1 - 1 / mag), ('aa', float(samples)), ('lamp', [(v / 255) ** 2 for v in lamp])):
        b.setUniform(k, [float(q) for q in v] if isinstance(v, list) else float(v))
    c.drawRect(box, skia.Paint(Shader=b.makeShader(), BlendMode=skia.BlendMode.kSrc))
    c.restore()
