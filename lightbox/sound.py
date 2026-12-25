"""Sound: computed from the film's own cue list, so it cannot drift from the picture. No recordings.

With --music the user's track leads: its beat sets the edit, and the table's own sounds sit quietly under it.
"""
import subprocess

import numpy as np
from scipy import signal

SR = 48000


def _t(d):
    return np.arange(int(d * SR)) / SR


def _band(x, lo, hi):
    return signal.sosfilt(signal.butter(2, [lo, hi], 'band', fs=SR, output='sos'), x)


def celesta(f, r, dur=2.6):
    t = _t(dur)
    tau = .55 * (523.25 / f) ** .4
    x = np.sin(2 * np.pi * f * t + .7 * np.exp(-t / .035) * np.sin(2 * np.pi * f * t)) * np.exp(-t / tau)
    x += .14 * np.sin(4 * np.pi * f * t) * np.exp(-t / (tau * .35))
    return x * np.minimum(1, t / .003) * np.clip((dur - t) / .1, 0, 1)


def pad(f, dur):
    t = _t(dur)
    x = sum(np.sin(2 * np.pi * f * k * (1 + d) * t + k) / k ** 1.8 for k in (1, 2, 3) for d in (-.0012, .0011))
    return x * np.minimum(1, t / 1.4) * np.clip((dur - t) / 1.6, 0, 1)


def effect(name, sec, r):
    if name == 'click':                       # a detent: two small parts meeting
        t = _t(.07)
        n = r.standard_normal(len(t))
        return _band(n * (np.exp(-t / .0025) + .5 * np.exp(-np.abs(t - .016) / .002)), 1400, 5200) + .25 * np.sin(2 * np.pi * 240 * t) * np.exp(-t / .012)
    if name == 'switch':
        t = _t(.16)
        return _band(r.standard_normal(len(t)) * np.exp(-t / .006), 500, 3000) + .7 * np.sin(2 * np.pi * 120 * t) * np.exp(-t / .03)
    if name == 'lamp':                        # mains into a transformer: a relay, the thump of the core, a hum that settles
        t = _t(2.4)
        n = r.standard_normal(len(t))
        relay = _band(n * (np.exp(-t / .0018) + .55 * np.exp(-np.abs(t - .011) / .0014)), 900, 4800)
        core = np.sin(2 * np.pi * np.cumsum(46 + 52 * np.exp(-t / .035)) / SR) * np.exp(-t / .13) * np.minimum(1, t / .002)
        hum = sum(a * np.sin(2 * np.pi * f * t + p) for f, a, p in ((100, 1, 0), (200, .42, 1.1), (300, .20, .4), (400, .10, 2), (600, .05, .7)))
        hum *= np.minimum(1, t / .05) * (.75 * np.exp(-t / .22) + .25 * np.exp(-t / .75))
        tube = _band(n, 3000, 7000) * np.exp(-np.abs(t - .07) / .012) * .10
        return (.55 * relay + .95 * core + .17 * hum + tube) * np.clip((2.4 - t) / .5, 0, 1)
    if name == 'film':                        # acetate sliding on glass, then a tap
        t = _t(.5)
        x = _band(r.standard_normal(len(t)), 1800, 8500) * np.sin(np.pi * np.clip(t / .42, 0, 1)) ** 2 * .35
        return x + _band(r.standard_normal(len(t)), 700, 3500) * np.exp(-np.abs(t - .4) / .006) * .9
    if name == 'rail':                        # a servo: pitch follows speed
        t = _t(sec)
        v = np.sin(np.pi * np.clip(t / sec, 0, 1) ** .72) ** 2
        ph = 2 * np.pi * np.cumsum(70 + 150 * v) / SR
        return (.4 * np.sin(ph) + .16 * np.sin(2 * ph) + .06 * np.sin(5 * ph) + .5 * _band(r.standard_normal(len(t)), 250, 1400)) * v * .5
    if name == 'wax':
        t = _t(sec)
        return _band(r.standard_normal(len(t)), 900, 4200) * (.5 + .5 * np.sin(2 * np.pi * 7 * t) ** 2) * np.sin(np.pi * t / sec) ** .5 * .4
    if name == 'sweep':
        t = _t(sec)
        return (_band(r.standard_normal(len(t)), 2500, 9000) * .3 + .2 * np.sin(2 * np.pi * np.cumsum(500 + 700 * t / sec) / SR)) * np.sin(np.pi * t / sec) ** 2
    if name == 'glass':
        return celesta(2093, r, .8) * .5
    raise KeyError(name)


GAIN = {'lamp': .38, 'click': .16, 'switch': .4, 'film': .17, 'rail': .13, 'wax': .14, 'sweep': .10, 'glass': .10}
CHORDS = ((146.83, 220.0, 277.18, 329.63), (123.47, 185.0, 293.66, 369.99), (98.0, 196.0, 246.94, 369.99), (110.0, 164.81, 246.94, 329.63))


def score(film):
    r = np.random.default_rng(11)
    n = int((film.duration + .1) * SR)
    dry, fx = np.zeros((2, n)), np.zeros((2, n))

    def put(bus, t, x, g, pan=0.0):
        i = max(0, int(t * SR))
        x = x[:max(0, n - i)] * g
        bus[0, i:i + len(x)] += x * np.sqrt((1 - pan) / 2)
        bus[1, i:i + len(x)] += x * np.sqrt((1 + pan) / 2)
    k = 0
    table = film.plan['sound'] is True
    for t, name, g, sec in film.cues:
        if not table and name != 'lamp':
            continue
        if name == 'note':
            if film.plan['music']:
                continue
            chord = CHORDS[(k // 4) % 4]
            f = chord[(k * 3 + k // 4) % 4] * (4 if k % 3 else 2)
            put(dry, t, celesta(f, r), .15 * g, .3 * (-1) ** k)
            put(dry, t + .18, celesta(chord[(k * 3 + 2) % 4] * 4, r), .06 * g, -.3 * (-1) ** k)
            k += 1
        else:
            put(fx, t, effect(name, sec, r), GAIN[name] * g, r.uniform(-.25, .25))
    if table and not film.plan['music']:
        bar = 8 * 60 / film.plan['bpm']
        for i in range(int(film.duration / bar) + 1):
            for f in CHORDS[i % 4][:3]:
                put(dry, i * bar - .6, pad(f, bar + 1.8), .035)
    t = np.arange(int(1.5 * SR)) / SR                                # one computed room for everything
    ir = signal.sosfilt(signal.butter(2, 4200, fs=SR, output='sos'), r.standard_normal((2, len(t))) * np.exp(-6.9 * t / 1.4), axis=1)
    ir /= np.sqrt((ir ** 2).sum(1, keepdims=True))
    mix = dry + fx
    mix = mix + .22 * signal.fftconvolve(mix, ir, axes=1)[:, :n]
    end = np.clip((film.duration - np.arange(n) / SR) / .5, 0, 1)
    return (mix * end).astype(np.float32)


def decode(ffmpeg, path, rate=SR, ch=2):
    raw = subprocess.run([ffmpeg, '-v', 'error', '-i', str(path), '-f', 'f32le', '-ac', str(ch), '-ar', str(rate), '-'], capture_output=True)
    if raw.returncode or not raw.stdout:
        raise SystemExit(f'Could not read the music file {path}: {raw.stderr.decode()[-300:]}')
    return np.frombuffer(raw.stdout, np.float32).reshape(-1, ch).T


def beats(ffmpeg, path):
    """(first beat in s, beat length in s) of a track with a steady tempo, from its onset strength."""
    x = decode(ffmpeg, path, 22050, 1)[0][:22050 * 90]
    hop = 256
    mag = np.abs(signal.stft(x, nperseg=1024, noverlap=1024 - hop, padded=False)[2])
    on = np.maximum(np.diff(np.log1p(300 * mag), axis=1), 0).mean(0)
    on = np.maximum(on - signal.oaconvolve(on, np.ones(43) / 43, 'same'), 0)
    fps = 22050 / hop
    best = None
    for bpm in np.arange(66, 132, .25):                              # a comb of pulses at each tempo and phase
        step = 60 / bpm * fps
        idx = np.arange(0, len(on) - step - 2, step)
        for ph in np.linspace(0, step, 24, endpoint=False):
            j = (idx + ph).astype(int)
            s = np.maximum(on[j], np.maximum(on[j + 1], on[np.maximum(j - 1, 0)])).mean() * np.exp(-.5 * (np.log2(bpm / 92) / .7) ** 2)
            if best is None or s > best[0]:
                best = (s, ph / fps, 60 / bpm)
    return best[1], best[2]
