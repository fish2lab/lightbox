"""Frames go from memory straight into the encoder; no frame ever touches the disk."""
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from . import pixels, sound

_film = None


def ffmpeg():
    found = shutil.which('ffmpeg')
    if found:
        return found
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


@lru_cache(None)
def encoder():
    """Hardware if a test encode really works, else x264, which every build has."""
    for name, args in (('h264_videotoolbox', []), ('h264_nvenc', ['-preset', 'p6'])):
        r = subprocess.run([ffmpeg(), '-v', 'error', '-f', 'lavfi', '-i', 'color=s=640x360:d=0.1', '-pix_fmt', 'yuv420p', '-c:v', name, *args, '-f', 'null', '-'], capture_output=True)
        if r.returncode == 0:
            return name, args
    return 'libx264', ['-preset', 'medium']


def _init(args, cache):
    global _film
    from .cpu import Cpu
    cv2.setNumThreads(1)
    _film = Cpu(args, cache)


def _frame(n):
    return _film.frame(n)


def gpu(film, folder):
    """The GPU renderer, or None where there is none worth using. LIGHTBOX_CPU=1 forces the fallback."""
    if os.environ.get('LIGHTBOX_CPU'):
        return None
    try:
        from .gpu import Gpu
        return Gpu(film, folder)
    except Exception as e:                       # no driver, no context, a headless box: all mean the same to the user
        print(f'  no usable GPU ({e}); using the CPU', file=sys.stderr)
        return None


def _memory_gb():
    try:
        return os.sysconf('SC_PAGE_SIZE') * os.sysconf('SC_PHYS_PAGES') / 2 ** 30
    except (ValueError, OSError, AttributeError):
        return 8


def workers(film):
    """Bounded by memory as well as cores: a 4K worker peaks near 0.8 GB."""
    each = .35 + .45 * film.W * film.H / (3840 * 2160)
    return int(max(1, min((os.cpu_count() or 4) - 2, (_memory_gb() * .4) / each, 12)))


def _mix(film, d):
    """The film's own sound and its music, at -16 LUFS; the lamp alone is left at the level it has in a room."""
    heard = film.plan['sound'] is True or film.plan['sound'] and film.strike
    if not heard and not film.plan['music']:
        return None
    x = sound.score(film) if heard else np.zeros((2, int(film.duration * sound.SR)), np.float32)
    if film.plan['music']:
        m = sound.decode(ffmpeg(), film.plan['music'])[:, :x.shape[1]]
        m = np.pad(m, ((0, 0), (0, x.shape[1] - m.shape[1]))) * np.clip((film.duration - np.arange(x.shape[1]) / sound.SR) / 1.5, 0, 1)
        x = m * .8 + x * .5
    if film.plan['music'] or film.plan['sound'] is True:
        x *= .89 / max(1e-6, np.abs(x).max())
    return _wav(x, d)


def _wav(x, d):
    f = Path(d) / 'mix.wav'
    with wave.open(str(f), 'wb') as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(sound.SR)
        w.writeframes((np.clip(x.T, -1, 1) * 32767).astype('<i2').tobytes())
    return f


class _Cores:
    """A pool of CPU workers over a shared, temporary copy of the photographs."""

    def __init__(self, film, args, folder, d):
        shot = {f for s in film.shots for f in [s.spec.get('photo'), *s.spec.get('photos', [])] if f}
        used = [p for p in film.by.values() if p['file'] in film.files]
        sides = {p['file']: min(max(p['width'], p['height']), int(max(film.W, film.H) * 1.35) if p['file'] in shot else 1280) for p in used}
        cache = pixels.prepare(used, folder, Path(d), sides)
        self.jobs = workers(film)
        self.pool = ProcessPoolExecutor(self.jobs, initializer=_init, initargs=(args, cache))

    def frames(self, numbers):
        window, numbers = deque(), iter(numbers)
        for n in numbers:
            window.append(self.pool.submit(_frame, n))
            if len(window) >= self.jobs + 4:                 # a short window: a raw 4K frame is 25 MB
                yield window.popleft().result()
        while window:
            yield window.popleft().result()


def rgb(film, args, folder, numbers):
    """Single frames as RGB arrays, for storyboards and stills."""
    g = gpu(film, folder)
    if g:
        return [g.frame(n) for n in numbers]
    with tempfile.TemporaryDirectory() as d:
        cores = _Cores(film, args, folder, d)
        with cores.pool:
            return list(cores.frames(numbers))


def _pump(pipe, q, errors):
    """Writes to the encoder on its own thread, so drawing never waits for the pipe."""
    while (item := q.get()) is not None:
        if not errors:
            try:
                for plane in item:
                    pipe.write(memoryview(plane).cast('B'))
            except (BrokenPipeError, OSError) as e:
                errors.append(e)


def _gain(music):
    """One gain for the whole piece, so its quiet stays quiet: -16 LUFS, or as near as its peaks allow."""
    r = subprocess.run([ffmpeg(), '-hide_banner', '-i', str(music), '-af', 'loudnorm=print_format=json', '-f', 'null', '-'], capture_output=True, text=True).stderr
    m = json.loads(r[r.rindex('{'):r.rindex('}') + 1])
    return min(-16 - float(m['input_i']), -1.5 - float(m['input_tp']))


def join(clips, music, path, strikes=()):
    """Films end to end under one piece of music, with the lamp switched on at `strikes` seconds. The pictures are not encoded again."""
    path = Path(path)
    part = path.with_suffix('.part.mp4')
    probe = lambda f: subprocess.run([ffmpeg(), '-i', str(f)], capture_output=True, text=True).stderr
    long = 0.0
    for f in clips:
        h, m, s = re.search(r'Duration: (\d+):(\d+):([\d.]+)', probe(f)).groups()
        long += int(h) * 3600 + int(m) * 60 + float(s)
    with tempfile.TemporaryDirectory() as d:
        names = Path(d) / 'clips.txt'
        names.write_text(''.join("file '" + str(Path(f).resolve()).replace("'", "'\\''") + "'\n" for f in clips), encoding='utf-8')
        x = np.zeros((2, int(long * sound.SR)), np.float32)
        for t in strikes:
            a, i = sound.effect('lamp', 0, np.random.default_rng(11)) * sound.GAIN['lamp'], int(t * sound.SR)
            x[:, i:i + len(a)] += a[:x.shape[1] - i]
        if music:
            m = sound.decode(ffmpeg(), music)[:, :x.shape[1]] * 10 ** (_gain(music) / 20)
            m = m * np.clip((long - np.arange(m.shape[1]) / sound.SR) / 2, 0, 1)
            x[:, :m.shape[1]] += m
        sound_ = ['-i', str(_wav(x, d)), '-map', '0:v', '-map', '1:a', '-c:a', 'aac', '-b:a', '256k'] if music or strikes else ['-map', '0:v']
        r = subprocess.run([ffmpeg(), '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(names), *sound_, '-c:v', 'copy', '-movflags', '+faststart', '-t', f'{long:.3f}', str(part)])
    if r.returncode:
        part.unlink(missing_ok=True)
        raise SystemExit('ffmpeg could not join the clips.')
    part.replace(path)
    return long


def video(film, args, folder, path):
    path, t = Path(path), time.time()
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix('.part.mp4')
    mbps = max(4, 62 * film.W * film.H / (3840 * 2160) * (film.fps / 30) ** .5)
    name, extra = encoder()
    tags = 'setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv'
    with tempfile.TemporaryDirectory() as d:
        g = gpu(film, folder)
        cores = None if g else _Cores(film, args, folder, d)
        wav = _mix(film, d)
        convert = '' if g else 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,'
        cmd = [ffmpeg(), '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'nv12' if g else 'rgb24', '-s', f'{film.W}x{film.H}', '-r', str(film.fps), '-i', '-',
               *(['-i', str(wav)] if wav else []), '-map', '0:v', *(['-map', '1:a', *(['-af', 'loudnorm=I=-16:TP=-1.5:LRA=11'] if film.plan['music'] or film.plan['sound'] is True else []), '-ar', '48000', '-c:a', 'aac', '-b:a', '256k'] if wav else []),
               '-vf', convert + tags + ('' if name == 'h264_videotoolbox' else ',format=yuv420p'),
               '-c:v', name, *extra, '-b:v', f'{mbps:.0f}M', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv',
               '-movflags', '+faststart', '-t', f'{film.frames / film.fps:.4f}', str(part)]
        enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        q, errors = queue.Queue(3), []
        pump = threading.Thread(target=_pump, args=(enc.stdin, q, errors), daemon=True)
        pump.start()
        try:
            source = (g.nv12(n) for n in range(film.frames)) if g else ((f,) for f in cores.frames(range(film.frames)))
            for done, planes in enumerate(source, 1):
                q.put(planes)
                if errors:
                    break
                if done % (film.fps * 10) == 0 or done == film.frames:
                    el = time.time() - t
                    print(f'  {done}/{film.frames} frames, {el:.0f}s, about {el / done * (film.frames - done):.0f}s left', file=sys.stderr, flush=True)
            q.put(None)
            pump.join()
            if not errors:
                enc.stdin.close()
            if enc.wait() or errors:
                raise SystemExit('ffmpeg failed; the previous film, if any, was left alone.')
        except BaseException:
            enc.kill()
            enc.wait()
            part.unlink(missing_ok=True)
            raise
        finally:
            if g:
                film.images.close()
            if cores:
                cores.pool.shutdown(cancel_futures=True)
    part.replace(path)
    return time.time() - t
