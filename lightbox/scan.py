"""Look at a folder: decode, colour-manage, read EXIF, find faces and points of interest, split into scenes.

This is the part a program does better than a model (every pixel, every timestamp). What the pictures *mean* is left to the
agent, who gets a contact sheet and may overrule any of it in the plan.
"""
import io
import json
import re
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageCms, ImageOps

from . import negative
from .style import ASSETS

Image.MAX_IMAGE_PIXELS = 400_000_000
EXT = {'.jpg', '.jpeg', '.png', '.tif', '.tiff', '.webp', '.heic', '.heif'}
_SRGB = ImageCms.createProfile('sRGB')
try:
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:
    pass


def natural(p):
    return [int(s) if s.isdigit() else s.lower() for s in re.split(r'(\d+)', p.name)]


def files(folder):
    found = sorted((p for p in Path(folder).iterdir() if p.suffix.lower() in EXT and p.name[0] != '.'), key=natural)
    if not found:
        raise SystemExit(f'No photos in {folder} (looked for {", ".join(sorted(EXT))}).')
    return found


def load(path, side):
    """Upright sRGB array whose long side is at most `side`. JPEG is decoded at reduced size, so 100 MP stays cheap."""
    im = Image.open(path)
    icc = im.info.get('icc_profile')
    im.draft('RGB', (side, side))
    im = ImageOps.exif_transpose(im)
    if im.mode.startswith('I;16') or im.mode in ('I', 'F'):
        a = np.asarray(im, np.float32)
        im = Image.fromarray((a / max(1.0, 65535 if a.max() > 255 else 255) * 255).astype(np.uint8))
    im.thumbnail((side, side), Image.LANCZOS, reducing_gap=3)
    if icc:
        try:
            im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), _SRGB, outputMode='RGB')
        except (ImageCms.PyCMSError, OSError, ValueError):
            pass
    if im.mode in ('RGBA', 'LA', 'P'):
        im = im.convert('RGBA')
        im = Image.alpha_composite(Image.new('RGBA', im.size, 'white'), im)
    return np.asarray(im.convert('RGB'))


def _exif(path):
    ex = Image.open(path).getexif()
    sub = ex.get_ifd(0x8769)
    num = lambda v: None if v in (None, 0) else round(float(v), 4)
    shutter = num(sub.get(0x829A))
    return {
        'time': str(sub.get(0x9003) or ex.get(0x0132) or '').strip('\0 ') or None,
        'camera': str(ex.get(0x0110) or '').strip('\0 ') or None,
        'focal': num(sub.get(0x920A)), 'aperture': num(sub.get(0x829D)), 'iso': (lambda v: v[0] if isinstance(v, tuple) else v)(sub.get(0x8827)),
        'shutter': None if not shutter else f'1/{round(1 / shutter)}' if shutter < 0.4 else f'{shutter:g}s',
    }


def _saliency(gray):
    """Spectral residual: what breaks the picture's own statistics."""
    f = np.fft.fft2(cv2.resize(gray, (96, 96), interpolation=cv2.INTER_AREA).astype(np.float32))
    log = np.log(np.abs(f) + 1e-6).astype(np.float32)
    s = np.abs(np.fft.ifft2(np.exp(log - cv2.blur(log, (3, 3)) + 1j * np.angle(f)))) ** 2
    s = cv2.GaussianBlur(s.astype(np.float32), (0, 0), 5)
    yy, xx = np.mgrid[0:96, 0:96] / 95 - 0.5
    s *= np.exp(-(xx ** 2 + yy ** 2) / 0.22)
    w = np.where(s >= np.percentile(s, 94), s, 0)
    return [float((w * (xx + .5)).sum() / w.sum()), float((w * (yy + .5)).sum() / w.sum())]


def _faces(rgb):
    h, w = rgb.shape[:2]
    det = cv2.FaceDetectorYN.create(str(ASSETS / 'models' / 'yunet.onnx'), '', (w, h), 0.72)
    found = det.detect(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))[1]
    return [] if found is None else [[round(float(v), 4) for v in (f[0] / w, f[1] / h, f[2] / w, f[3] / h)] for f in found]


def analyse(path, neg=None):
    path = Path(path)
    with Image.open(path) as im:
        size = ImageOps.exif_transpose(im).size if im.getexif().get(0x0112, 1) > 4 else im.size
    rgb = load(path, 1280)
    neg = negative.looks_negative(rgb) if neg is None else neg
    if neg:
        rgb = negative.invert(rgb)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    faces = sorted(_faces(rgb), key=lambda f: -f[2] * f[3])
    if faces:
        big = [f for f in faces if f[2] * f[3] > 0.3 * faces[0][2] * faces[0][3]]
        a = np.array([f[2] * f[3] for f in big])
        focus = [float(sum(a * [f[0] + f[2] / 2 for f in big]) / a.sum()), float(sum(a * [f[1] + f[3] / 2 for f in big]) / a.sum())]
    else:
        focus = _saliency(gray)
    lab = cv2.cvtColor(cv2.resize(rgb, (64, 64), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2LAB)
    hist = cv2.calcHist([lab], [0, 1, 2], None, [6, 12, 12], [0, 256, 0, 256, 0, 256]).ravel()
    d = cv2.resize(gray, (9, 8), interpolation=cv2.INTER_AREA)
    return {'file': path.name, 'width': size[0], 'height': size[1], 'negative': neg, **_exif(path), 'faces': faces[:40],
            'focus': [round(v, 3) for v in focus], 'sharp': round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 1),
            'light': round(float(gray.mean() / 255), 3),
            '_hist': np.sqrt(hist / hist.sum()).round(4).tolist(), '_hash': ''.join('01'[int(b)] for b in (d[:, 1:] > d[:, :-1]).ravel())}


def _seconds(p):
    m = re.match(r'(\d{4})\D(\d\d)\D(\d\d)\D(\d\d)\D(\d\d)\D(\d\d)', p['time'] or '')
    if not m:
        return None
    import datetime
    try:
        return datetime.datetime(*map(int, m.groups())).timestamp()
    except ValueError:
        return None


def _likeness(a, b):
    return float(np.dot(a['_hist'], b['_hist']))              # Bhattacharyya: 1 = same palette


def scenes(photos):
    """Shooting order, then a new scene when the clock jumps or the palette changes. Also flags near-duplicates."""
    if all(_seconds(p) is not None for p in photos):
        photos.sort(key=_seconds)
    n = 0
    for i, p in enumerate(photos):
        p['similar_to'] = None
        if i:
            q = photos[i - 1]
            like, a, b = _likeness(p, q), _seconds(q), _seconds(p)
            gap = (b - a) / 60 if a is not None and b is not None else 0
            if gap > 90 or like < 0.35 or (gap > 20 and like < 0.6) or (gap > 3 and like < 0.45):
                n += 1
            for r in photos[max(0, i - 6):i]:
                if sum(x != y for x, y in zip(p['_hash'], r['_hash'])) <= 9 and _likeness(p, r) > 0.8:
                    p['similar_to'] = r['file']
        p['scene'] = n
    return photos


def scan(folder, out, negatives='auto', jobs=6):
    paths = files(folder)
    with ProcessPoolExecutor(min(jobs, len(paths))) as ex:
        force = {'auto': None, 'yes': True, 'no': False}[negatives]
        photos = list(ex.map(analyse, paths, [force] * len(paths)))
        # a roll is negative or it is not: one orange sunset among photographs must never be inverted
        roll = sum(p['negative'] for p in photos) > len(photos) / 2
        odd = [i for i, p in enumerate(photos) if force is None and p['negative'] and not roll]
        for i, p in zip(odd, ex.map(analyse, [paths[i] for i in odd], [False] * len(odd))):
            photos[i] = p
        photos = scenes(photos)
    for i, p in enumerate(photos):
        p['n'] = i + 1
    out.mkdir(parents=True, exist_ok=True)
    (out / 'photos.json').write_text(json.dumps([{k: v for k, v in p.items() if k[0] != '_'} for p in photos], ensure_ascii=False, indent=1), encoding='utf-8')
    return photos


def _tile(a):
    p, folder, w = a
    rgb = load(Path(folder) / p['file'], w)
    rgb = negative.invert(rgb) if p['negative'] else rgb.copy()
    h, w = rgb.shape[:2]
    for x, y, fw, fh in p['faces']:
        cv2.rectangle(rgb, (int(x * w), int(y * h)), (int((x + fw) * w), int((y + fh) * h)), (255, 210, 60), 1)
    c = (int(p['focus'][0] * w), int(p['focus'][1] * h))
    cv2.drawMarker(rgb, c, (255, 60, 40), cv2.MARKER_CROSS, 22, 2)
    return rgb


def contact(photos, folder, out, cols=4, cell=480, rows=4):
    """Numbered sheets for the agent's eyes: red cross = focus, yellow = faces. 16 photos to a page stays legible."""
    pages = []
    with ProcessPoolExecutor(6) as ex:
        tiles = list(ex.map(_tile, [(p, str(folder), cell) for p in photos]))
    for k in range(0, len(photos), cols * rows):
        part = list(zip(photos, tiles))[k:k + cols * rows]
        n = -(-len(part) // cols)
        page = np.full((n * (cell + 34), cols * cell, 3), 24, np.uint8)
        for i, (p, t) in enumerate(part):
            y, x = i // cols * (cell + 34), i % cols * cell
            page[y + 30:y + 30 + t.shape[0], x:x + t.shape[1]] = t[:cell, :cell]
            tag = f"{p['n']}  {p['file'].encode('ascii', 'replace').decode()}  s{p['scene']}" + ('  ~dup' if p['similar_to'] else '')
            cv2.putText(page, tag, (x + 8, y + 21), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (240, 240, 235), 1, cv2.LINE_AA)
        f = out / f'contact-{len(pages) + 1}.jpg'
        Image.fromarray(page).save(f, quality=86)
        pages.append(f)
    return pages
