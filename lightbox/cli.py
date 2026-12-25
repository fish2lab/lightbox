"""lightbox: a folder of photographs in, a film out. `make` does everything; the other commands are its steps."""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from . import negative, plan as P, render as R, scan as SC, sound, style as S
from .film import Film

OUT = Path(__file__).resolve().parents[1] / 'out'


def _dir(a, folder):
    name = re.sub(r'[^\w.-]+', '-', Path(folder).expanduser().resolve().name) or 'film'
    return Path(a.out).expanduser() if getattr(a, 'out', None) else OUT / name


def _scan(a):
    folder = Path(a.photos).expanduser()
    if not folder.is_dir():
        raise SystemExit(f'{folder} is not a folder.')
    out = _dir(a, folder)
    photos = SC.scan(folder, out, a.negatives)
    return folder, out, photos


def _draft(a, folder, out, photos):
    p = P.draft(photos, folder, a.format, a.medium, a.surface, a.arrange, a.seconds, a.title or '', a.credit or '', a.music, a.subtitle or '', a.edge_text or '')
    f = out / 'plan.json'
    if f.exists():
        shutil.copy(f, out / 'plan.previous.json')
    f.write_text(json.dumps(p, ensure_ascii=False, indent=1), encoding='utf-8')
    return f


def _open(path, height, final=False):
    path = Path(path)
    raw, out = P.read(path), path.parent
    folder = Path(raw.get('photos_dir', '')).expanduser()
    if not folder.is_dir():
        raise SystemExit(f'photos_dir {folder} is not a folder.')
    scan = out / 'photos.json'
    photos = json.loads(scan.read_text(encoding='utf-8')) if scan.exists() else SC.scan(folder, out)
    plan = P.check(raw, photos)
    grid = None
    if plan['music']:
        plan['music'] = str(Path(plan['music']).expanduser())
        grid = sound.beats(R.ffmpeg(), plan['music'])
        plan['bpm'] = 60 / grid[1]
    args = (plan, photos, height, grid)
    film = Film(*args)
    return film, args, out, folder


def _sheet(film, args, out, folder, per=3):
    """What the viewer sees, shot by shot: arrival, middle, last moment. For the agent's eyes, before any long render."""
    times = [(i, s.t0 + (s.t1 - s.t0) * k) for i, s in enumerate(film.shots) for k in ((.14, .5, .86) if per == 3 else (.5,))]
    ims = R.rgb(film, args, folder, [min(film.frames - 1, int(t * film.fps)) for _, t in times])
    import cv2
    cols, w, h = per * (2 if film.asp >= 1 else 4), film.W, film.H
    pages, size = [], cols * (5 if film.asp >= 1 else 2)
    for k in range(0, len(ims), size):
        part = ims[k:k + size]
        page = np.full((-(-len(part) // cols) * (h + 26), cols * (w + 6), 3), 20, np.uint8)
        for j, b in enumerate(part):
            y, x = j // cols * (h + 26), j % cols * (w + 6)
            page[y + 24:y + 24 + h, x:x + w] = b
            i, t = times[k + j]
            s = film.shots[i]
            cv2.putText(page, f'[{i}] {s.do} {s.move}  {t:.1f}s', (x + 4, y + 17), cv2.FONT_HERSHEY_SIMPLEX, .45, (235, 235, 230), 1, cv2.LINE_AA)
        f = out / f'sheet-{len(pages) + 1}.jpg'
        Image.fromarray(page).save(f, quality=88)
        pages.append(f)
    return pages


def cmd_look(a):
    folder, out, photos = _scan(a)
    for f in SC.contact(photos, folder, out):
        print(f'contact sheet: {f}')
    print(f'plan: {_draft(a, folder, out, photos)}')
    print(f'{len(photos)} photos, {photos[-1]["scene"] + 1} scenes, {sum(bool(p["similar_to"]) for p in photos)} near-duplicates, '
          f'{sum(p["negative"] for p in photos)} negatives')


def cmd_grid(a):
    """The chosen photographs with a ruled grid in tenths, so eyes can give a place or a box in numbers."""
    import cv2
    _, (_, photos, *_), out, folder = _open(a.plan, 270)
    for p in photos:
        if p['n'] in a.numbers:
            im = SC.load(folder / p['file'], 1400).copy()
            h, w = im.shape[:2]
            for i in range(1, 10):
                x, y = w * i // 10, h * i // 10
                for col, wide in (((0, 0, 0), 3), ((255, 230, 60), 1)):
                    cv2.line(im, (x, 0), (x, h), col, wide), cv2.line(im, (0, y), (w, y), col, wide)
                for at in ((x + 4, 20), (4, y - 6)):
                    for col, wide in (((0, 0, 0), 4), ((255, 230, 60), 1)):
                        cv2.putText(im, f'.{i}', at, cv2.FONT_HERSHEY_SIMPLEX, .6, col, wide, cv2.LINE_AA)
            f = out / f"grid-{p['n']}.jpg"
            Image.fromarray(im).save(f, quality=88)
            print(f'grid: {f}')


def cmd_sheet(a):
    film, args, out, folder = _open(a.plan, 270)
    for f in _sheet(film, args, out, folder):
        print(f'sheet: {f}')
    print(f'{film.duration:.1f}s, {len(film.shots)} shots')


def cmd_still(a):
    film, args, out, folder = _open(a.plan, a.size)
    for t, im in zip(a.at, R.rgb(film, args, folder, [int(min(max(0, t), film.duration - 1 / film.fps) * film.fps) for t in a.at])):
        f = out / f'still-{t:g}.jpg'
        Image.fromarray(im).save(f, quality=93)
        print(f'still: {f}')


def cmd_render(a, name=None):
    size = 540 if a.draft else a.size
    film, args, out, folder = _open(a.plan, size)
    dest = out / (f'{name or out.name}-draft.mp4' if a.draft else f'{name or out.name}.mp4')
    print(f'{film.W}x{film.H} {film.fps} fps, {film.duration:.1f}s, {R.encoder()[0]}', file=sys.stderr)
    took = R.video(film, args, folder, dest)
    print(f'film: {dest}  ({film.duration:.1f}s, rendered in {took:.0f}s)')


def cmd_reel(a):
    """Every plan is a chapter, filmed on its own table; cuts between them are hard."""
    dest, clips, strikes, at = Path(a.out).expanduser(), [], [], 0.0
    for f in a.plans:
        film, args, out, folder = _open(f, 540 if a.draft else a.size)
        clips.append(out / f'{Path(f).stem}-{film.H}.mp4')
        took = R.video(film, args, folder, clips[-1])
        if film.strike and film.plan['sound']:
            strikes.append(at + film.strike)
        at += film.frames / film.fps
        print(f'chapter: {clips[-1]}  ({film.duration:.1f}s, rendered in {took:.0f}s)')
    long = R.join(clips, a.music and Path(a.music).expanduser(), dest, strikes)
    print(f'film: {dest}  ({long:.1f}s)')


def cmd_make(a):
    folder, out, photos = _scan(a)
    a.plan = _draft(a, folder, out, photos)
    cmd_render(a)


def cmd_invert(a):
    src = Path(a.scans).expanduser()
    paths = SC.files(src) if src.is_dir() else [src]
    out = Path(a.out).expanduser() if a.out else OUT / 'positives'
    out.mkdir(parents=True, exist_ok=True)
    for p in paths:
        f = out / f'{p.stem}.jpg'
        if f.resolve() == p.resolve():
            raise SystemExit(f'{f} would overwrite the scan; choose another --out.')
        Image.fromarray(negative.invert(SC.load(p, a.size), strength=a.balance)).save(f, quality=95)
        print(f'positive: {f}')


def cmd_doctor(a):
    print(f'ffmpeg   {R.ffmpeg()}\nencoder  {R.encoder()[0]}')
    try:
        from . import gpu
        name = gpu.probe()
        print(f'renderer {name}')
        if R.encoder()[0] == 'h264_nvenc' and 'nvidia' not in name.lower():
            print(f'         {gpu.idle_nvidia()}')
    except Exception as e:
        print(f'renderer CPU, slower ({e})')
    print(f'faces    {len(SC._faces(np.zeros((320, 320, 3), np.uint8)))} in a black square (0 is right)')
    print(f'disk     {shutil.disk_usage(OUT.parent).free / 1e9:.0f} GB free\nmemory   {R._memory_gb():.0f} GB\nready')


def main():
    ap = argparse.ArgumentParser(prog='lightbox', description=__doc__)
    sub = ap.add_subparsers(dest='cmd', required=True)

    def cmd(name, fn, help):
        q = sub.add_parser(name, help=help)
        q.set_defaults(fn=fn)
        return q

    def taste(q):
        q.add_argument('photos', help='folder of photographs')
        q.add_argument('--format', choices=S.ASPECTS, default='16:9')
        q.add_argument('--medium', choices=P.MEDIA, help='default: chosen from the photographs')
        q.add_argument('--surface', choices=S.SURFACES)
        q.add_argument('--arrange', choices=P.ARRANGE)
        q.add_argument('--negatives', choices=('auto', 'yes', 'no'), default='auto', help='treat the files as colour-negative scans')
        q.add_argument('--seconds', type=float, default=42)
        q.add_argument('--title'), q.add_argument('--subtitle'), q.add_argument('--edge-text', help='a line printed along the film, such as the stock the user really shot'), q.add_argument('--credit'), q.add_argument('--music', help='audio file; cuts follow its beat')
        q.add_argument('--out', help='working folder, default out/<folder name>')
    q = cmd('make', cmd_make, 'photos to film in one go')
    taste(q)
    r = cmd('render', cmd_render, 'film a plan')
    r.add_argument('plan')
    e = cmd('reel', cmd_reel, 'several plans, one after another, as one film')
    e.add_argument('plans', nargs='+'), e.add_argument('--music'), e.add_argument('--out', required=True, help='the mp4 to write')
    for z in (q, r, e):
        z.add_argument('--draft', action='store_true', help='540p, for checking motion')
        z.add_argument('--size', type=int, default=2160, help='short side in pixels: 2160, 1440, 1080')
    taste(cmd('look', cmd_look, 'scan, write contact sheets and a first plan'))
    cmd('sheet', cmd_sheet, 'storyboard of a plan: three frames a shot').add_argument('plan')
    q = cmd('grid', cmd_grid, 'photographs under a grid in tenths, for reading off "focus" and "subject"')
    q.add_argument('plan'), q.add_argument('numbers', type=int, nargs='+', help='numbers on the contact sheet')
    q = cmd('still', cmd_still, 'single frames')
    q.add_argument('plan'), q.add_argument('at', type=float, nargs='+', help='seconds'), q.add_argument('--size', type=int, default=1080)
    q = cmd('invert', cmd_invert, 'colour-negative scans to positives')
    q.add_argument('scans'), q.add_argument('--out'), q.add_argument('--size', type=int, default=12000)
    q.add_argument('--balance', type=float, default=.6, help='0 keeps the cast, 1 forces grey')
    cmd('doctor', cmd_doctor, 'check the installation')
    a = ap.parse_args()
    a.fn(a)


if __name__ == '__main__':
    main()
