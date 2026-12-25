"""The motion vocabulary: springs for things, rails for the camera. Everything is a pure function of time."""
import math
from dataclasses import dataclass


def clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def lerp(a, b, u):
    return a + (b - a) * u


def smoother(u):
    u = clamp(u)
    return u * u * u * (u * (6 * u - 15) + 10)


def glide(u):
    """A motorised rail: leaves briskly, spends most of its time settling. Zero speed at both ends."""
    return smoother(clamp(u) ** 0.72)


def spring(t, f=1.5, z=0.78):
    """Step response of a damped spring, t in seconds since release. Objects land; they do not fade in."""
    if t <= 0:
        return 0.0
    w = 2 * math.pi * f
    d = w * math.sqrt(1 - z * z)
    return 1 - math.exp(-z * w * t) * (math.cos(d * t) + z * w / d * math.sin(d * t))


@dataclass(frozen=True)
class View:
    """What the camera sees: the point it looks at and the width there in mm, heading in degrees, and how far it leans
    back from straight overhead toward the bottom of the picture."""
    x: float
    y: float
    w: float
    rot: float = 0.0
    tilt: float = 0.0


def mix(a, b, u):
    return View(*(lerp(p, q, u) for p, q in ((a.x, b.x), (a.y, b.y), (a.w, b.w), (a.rot, b.rot), (a.tilt, b.tilt))))


class Lens:
    """A real camera over the table, not a crop of a flat drawing. World z points up, out of the glass."""
    FAR = 1.6                                        # distance in picture widths: about a 58 mm lens on full frame

    def __init__(self, v, W, H):
        self.v, self.cx, self.cy, self.s = v, W / 2, H / 2, W / v.w
        self.d = self.FAR * max(v.w, v.w * H / W)
        a, r = math.radians(v.tilt), math.radians(-v.rot)
        self.sin, self.cos, self.rs, self.rc, self.size = math.sin(a), math.cos(a), math.sin(r), math.cos(r), (W, H)

    def rows(self):
        """Table millimetres (already turned and centred) to pixels, as a 4x4 matrix."""
        s, d, a, b, cx, cy = self.s, self.d, self.sin, self.cos, self.cx, self.cy
        return [s, -cx * a / d, -cx * b / d, cx,
                0, s * b - cy * a / d, -s * a - cy * b / d, cy,
                0, 0, 1, 0,
                0, -a / d, -b / d, 1]

    def turned(self, x, y):
        """A point of the table as the camera is turned: millimetres from the view centre, right and toward the viewer."""
        x, y = x - self.v.x, y - self.v.y
        return x * self.rc - y * self.rs, x * self.rs + y * self.rc

    def project(self, x, y, z=0.0):
        """Pixel position and local magnification of a point."""
        return self.at(*self.turned(x, y), z)

    def at(self, x, y, z=0.0):
        q = max(.05, 1 - (y * self.sin + z * self.cos) / self.d)
        return self.cx + self.s * x / q, self.cy + self.s * (y * self.cos - z * self.sin) / q, self.s / q

    def ground(self, px, py):
        """The point on the table behind a pixel."""
        sx, sy = (px - self.cx) / self.s, (py - self.cy) / self.s
        y = sy / max(.04, self.cos + sy * self.sin / self.d)
        x = sx * (1 - y * self.sin / self.d)
        return self.v.x + x * self.rc + y * self.rs, self.v.y - x * self.rs + y * self.rc

    def footprint(self):
        W, H = self.size
        return [self.ground(*p) for p in ((0, 0), (W, 0), (W, H), (0, H))]

    def defocus(self):
        """Blur radius in pixels per pixel above or below the centre line. The table is a plane, so 1/distance, and with it the
        circle of confusion, is exactly linear across the screen: depth of field needs no depth buffer."""
        return self.sin / self.cos / (self.s * self.d)


def arc(a, b, u, rho=1.15):
    """Van Wijk & Nuij's optimal zoom-pan: pull back just far enough to travel, then come down."""
    dx, dy = b.x - a.x, b.y - a.y
    d = math.hypot(dx, dy)
    rot, tilt = lerp(a.rot, b.rot, u), lerp(a.tilt, b.tilt, u)
    if d < 1e-3 * a.w:
        return View(lerp(a.x, b.x, u), lerp(a.y, b.y, u), a.w * (b.w / a.w) ** u, rot, tilt)
    r2 = rho * rho
    b0 = (b.w ** 2 - a.w ** 2 + r2 * r2 * d * d) / (2 * a.w * r2 * d)
    b1 = (b.w ** 2 - a.w ** 2 - r2 * r2 * d * d) / (2 * b.w * r2 * d)
    r0, r1 = -math.asinh(b0), -math.asinh(b1)
    s = u * (r1 - r0) / rho
    k = a.w / (r2 * d) * (math.cosh(r0) * math.tanh(rho * s + r0) - math.sinh(r0))
    return View(a.x + k * dx, a.y + k * dy, a.w * math.cosh(r0) / math.cosh(rho * s + r0), rot, tilt)


def rail(a, b, u):
    """Two motors on a gantry: the longer axis leaves first, the other follows; the lens backs off a little."""
    first, second = glide(clamp(u / 0.8)), glide(clamp((u - 0.2) / 0.8))
    ux, uy = (first, second) if abs(b.x - a.x) >= abs(b.y - a.y) else (second, first)
    z = glide(u)
    return View(lerp(a.x, b.x, ux), lerp(a.y, b.y, uy),
                a.w * (b.w / a.w) ** z * (1 + 0.16 * math.sin(math.pi * z)), lerp(a.rot, b.rot, z), lerp(a.tilt, b.tilt, z))


def slide(a, b, u):
    """Film pulled one frame along: a straight, flat move."""
    z = glide(u)
    return View(lerp(a.x, b.x, z), lerp(a.y, b.y, z), a.w * (b.w / a.w) ** z, lerp(a.rot, b.rot, z), lerp(a.tilt, b.tilt, z))


def track(a, b, u):
    """A camera hung on a rail over the table: one even, symmetric glide to the next frame. When the height changes too, the
    column rises before the carriage leaves and comes down after it arrives, so nothing is ever dragged diagonally."""
    k = clamp(math.log(b.w / a.w) / .5, -1, 1)
    part = 1 - .3 * abs(k)
    x, z = smoother((u - .3 * max(0, k)) / part), smoother((u - .3 * max(0, -k)) / part)
    return View(lerp(a.x, b.x, x), lerp(a.y, b.y, x), a.w * (b.w / a.w) ** z, lerp(a.rot, b.rot, z), lerp(a.tilt, b.tilt, z))


# how it travels, how long that takes, and how far the camera leans back on the way
MOVES = {'track': (track, 1.9, 0), 'slide': (slide, 0.95, 7), 'rail': (rail, 1.25, 17), 'arc': (lambda a, b, u: arc(a, b, glide(u)), 1.55, 27), 'push': (slide, 1.15, 9)}
