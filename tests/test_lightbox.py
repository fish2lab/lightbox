"""What must hold however the design changes: any folder becomes a film, true to its photographs, and mistakes explain themselves."""
import subprocess

import numpy as np
import pytest
from PIL import Image

from lightbox import cli, negative, plan as P, render as R, sound
from lightbox.motion import MOVES, Lens, View
from lightbox.table import lay


def photo(w, h, seed):
    r = np.random.default_rng(seed)
    base = np.asarray(Image.fromarray(r.integers(0, 255, (6, 8, 3), np.uint8)).resize((w, h), Image.BICUBIC))
    return Image.fromarray(base)


@pytest.fixture
def folder(tmp_path):
    d = tmp_path / '我的 照片'
    d.mkdir()
    for i, (w, h, ext) in enumerate([(900, 600, 'jpg'), (600, 900, 'png'), (2400, 700, 'jpg'), (700, 700, 'webp'), (800, 600, 'JPG')]):
        photo(w, h, i).save(d / f'图 {i}.{ext}')
    Image.new('L', (640, 480), 90).save(d / 'gray.jpg')
    Image.new('RGBA', (640, 480), (200, 30, 30, 120)).save(d / 'alpha.png')
    return d


def film_of(folder, tmp_path, monkeypatch, *args):
    out = tmp_path / 'out'
    monkeypatch.setattr('sys.argv', ['lightbox', 'look', str(folder), '--out', str(out), '--seconds', '14', *args])
    cli.main()
    film, args, _, photos = cli._open(out / 'plan.json', 180)
    film.shoot = lambda numbers: R.rgb(film, args, photos, numbers)
    return film, out


@pytest.fixture(params=['gpu', 'cpu'])
def either(request, monkeypatch):
    """Both renderers must hold the same promises."""
    if request.param == 'cpu':
        monkeypatch.setenv('LIGHTBOX_CPU', '1')


@pytest.mark.parametrize('args', [('--medium', m) for m in P.MEDIA] + [('--format', '9:16', '--title', '标题 Title'), ('--surface', 'darkroom')])
def test_any_folder_any_look(folder, tmp_path, monkeypatch, args):
    film, _ = film_of(folder, tmp_path, monkeypatch, *args)
    ims = film.shoot([int(t * film.fps) for t in np.linspace(0, film.duration - .05, 9)])
    assert all(im.shape == (film.H, film.W, 3) for im in ims)
    assert ims[4].std() > 2


def test_one_photo_renders_a_playable_file(tmp_path, monkeypatch, either):
    d = tmp_path / 'one'
    d.mkdir()
    photo(640, 480, 1).save(d / 'a.jpg')
    out = tmp_path / 'out'
    monkeypatch.setattr('sys.argv', ['lightbox', 'make', str(d), '--out', str(out), '--seconds', '8', '--size', '180'])
    cli.main()
    r = subprocess.run([R.ffmpeg(), '-v', 'error', '-i', str(out / 'out.mp4'), '-f', 'null', '-'], capture_output=True)
    assert r.returncode == 0 and not r.stderr


def test_a_full_screen_photograph_keeps_its_colours(tmp_path, monkeypatch, either):
    d = tmp_path / 'c'
    d.mkdir()
    Image.new('RGB', (1600, 900), (60, 120, 170)).save(d / 'a.png')
    film, _ = film_of(d, tmp_path, monkeypatch)
    s = next(s for s in film.shots if s.do == 'fill')
    im, = film.shoot([int((s.t0 + s.t1) / 2 * film.fps)])
    assert np.abs(im.mean((0, 1)) - (60, 120, 170)).max() < 2.5


def test_moves_start_and_end_where_they_say():
    a, b = View(0, 0, 40, 2, 30), View(300, 120, 25, -3, 5)
    for f, *_ in MOVES.values():
        for u, v in ((0, a), (1, b)):
            g = f(a, b, u)
            assert np.allclose((g.x, g.y, g.w, g.rot, g.tilt), (v.x, v.y, v.w, v.rot, v.tilt), atol=1e-6)


def test_plan_mistakes_are_all_named(folder, tmp_path, monkeypatch):
    _, out = film_of(folder, tmp_path, monkeypatch)
    import json
    photos = json.loads((out / 'photos.json').read_text(encoding='utf-8'))
    with pytest.raises(SystemExit) as e:
        P.check({'photos_dir': '.', 'shots': [{'do': 'zoom'}, {'do': 'fill', 'photo': 99}, {'do': 'look', 'photo': 1, 'focus': [4, 2]}]}, photos)
    assert all(w in str(e.value) for w in ('zoom', '99', 'shots[2].focus'))


def test_a_number_is_a_place_and_a_string_is_a_name():
    photos = [{'n': 1, 'file': '2.jpg'}, {'n': 2, 'file': '1.jpg'}]
    got = P.check({'photos_dir': '.', 'shots': [{'do': 'look', 'photo': v} for v in (1, '1', '1.jpg')]}, photos)
    assert [s['photo'] for s in got['shots']] == ['2.jpg', '1.jpg', '1.jpg']


def test_a_negative_is_developed_everywhere_at_once(tmp_path, monkeypatch):
    """Orange first, then colourless and still inverted, then the photograph; left and right never differ."""
    d = tmp_path / 'c'
    d.mkdir()
    a = np.full((900, 1600, 3), 40, np.uint8)
    a[300:600] = 210
    Image.fromarray(a).save(d / 'a.png')
    film, _ = film_of(d, tmp_path, monkeypatch, '--medium', 'negative')
    s = film.shots[1]
    x, y, w, h, _ = film.table.spot(s.spec['photo'])
    seen = []
    for t in (.1, .55, 1):
        now = film.developed[s.spec['photo']] + 2.6 * t + .05
        im, = film.shoot([int(now * film.fps)])
        lens = Lens(film.view(now), film.W, film.H)
        at = lambda u, v: im[int(lens.project(x + u * w, y + v * h)[1]), int(lens.project(x + u * w, y + v * h)[0])].astype(int)
        assert np.abs(at(-.35, 0) - at(.35, 0)).max() < 14
        seen.append((at(0, 0), at(0, -.4)))
    (film_mid, film_edge), (clear_mid, clear_edge), (mid, edge) = seen
    assert film_edge[0] > film_edge[2] + 50 and np.ptp(clear_edge) < 30
    assert film_edge.sum() > film_mid.sum() and clear_edge.sum() > clear_mid.sum() and edge.sum() < mid.sum()


def test_the_lamp_comes_on_at_once(folder, tmp_path, monkeypatch):
    film, _ = film_of(folder, tmp_path, monkeypatch, '--medium', '135')
    n = int(film.strike * film.fps)
    before, after = (im.mean() for im in film.shoot([n - 2, n + 5]))
    assert after > 2.5 * before


def test_negative_round_trip():
    a = np.asarray(photo(400, 300, 5))
    n = negative.expose(a)
    assert negative.looks_negative(n) and not negative.looks_negative(a)
    assert np.corrcoef(negative.invert(n, strength=0).ravel(), a.ravel())[0, 1] > .95


def test_a_sunset_is_not_a_negative(folder, tmp_path, monkeypatch):
    Image.new('RGB', (800, 600), (200, 110, 60)).save(folder / 'sunset.jpg')
    film, _ = film_of(folder, tmp_path, monkeypatch)
    assert not any(p['negative'] for p in film.by.values())


@pytest.mark.parametrize('bpm', [76, 100, 124])
def test_beat_is_found(tmp_path, bpm):
    t = np.arange(sound.SR * 30) / sound.SR
    x = np.exp(-((t - .4) % (60 / bpm)) * 40) * np.sin(2 * np.pi * 180 * t) * (t >= .4)
    import wave
    f = tmp_path / 'm.wav'
    with wave.open(str(f), 'wb') as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(sound.SR)
        w.writeframes((x * 30000).astype('<i2').tobytes())
    first, step = sound.beats(R.ffmpeg(), f)
    assert abs(60 / step - bpm) < 1
    off = (first - .4) % step
    assert min(off, step - off) < .06


def test_the_lens_sees_what_it_is_pointed_at():
    for v in (View(10, 20, 80), View(-5, 9, 60, 25, 57)):
        lens = Lens(v, 1600, 900)
        assert np.allclose(lens.project(v.x, v.y)[:2], (800, 450))
        for p in ((100, 80), (1500, 850)):
            assert np.allclose(lens.project(*lens.ground(*p))[:2], p)
    assert lens.project(*lens.ground(800, 850))[2] > lens.project(*lens.ground(800, 50))[2]      # nearer is larger


def test_the_camera_never_jumps(folder, tmp_path, monkeypatch):
    film, _ = film_of(folder, tmp_path, monkeypatch)
    step = 1 / 240
    for t in np.arange(0, film.duration - step, step):
        a, b = film.view(t), film.view(t + step)
        assert np.hypot(a.x - b.x, a.y - b.y) < .1 * a.w and abs(a.tilt - b.tilt) < 2 and abs(np.log(a.w / b.w)) < .1


def test_35_mm_is_always_three_to_two_and_keeps_the_subject():
    face = [.02, .4, .08, .1, .9]
    for size, focus, faces in (((4000, 3000), [.5, .95], []), ((3000, 4000), [.05, .5], [face]), ((3000, 3000), [.5, .1], []), ((3000, 2000), [.5, .5], [])):
        p = {'n': 1, 'file': 'a.jpg', 'width': size[0], 'height': size[1], 'focus': focus, 'faces': faces}
        for medium in ('135', 'slides'):
            if medium == 'slides' and size[0] == size[1]:            # square mounts exist
                continue
            t = lay([p], medium, 'line', 16 / 9)
            _, _, w, h, _ = t.spot('a.jpg')
            assert abs(max(w, h) / min(w, h) - 1.5) < 1e-3 and (w >= h) == (size[0] >= size[1])
            l, u, cw, ch = t.where['a.jpg'][1].crop
            assert abs(size[0] * cw / (size[1] * ch) - w / h) < 1e-3                          # cut, never squeezed
            assert l <= focus[0] <= l + cw and u <= focus[1] <= u + ch


def test_formats_lie_side_by_side_at_one_scale():
    from lightbox.table import FORMATS
    photos = [{'n': i, 'file': f'{i}.jpg', 'width': 4000, 'height': 3000} for i in range(len(FORMATS))]
    asked = {p['file']: f for p, f in zip(photos, FORMATS)}
    for arrange in ('line', 'sheet', 'tidy', 'loose'):
        t = lay(photos, 'film', arrange, 16 / 9, asked)
        for file, f in asked.items():
            _, across, along = FORMATS[f]
            _, _, w, h, _ = t.spot(file)
            assert sorted((w, h)) == pytest.approx(sorted((across, along)), rel=.05)
        boxes = [(i.x, i.y, *i.box) for i in t.items]
        if arrange != 'loose':
            assert not any(abs(a[0] - b[0]) < (a[2] + b[2]) / 2 - 1 and abs(a[1] - b[1]) < (a[3] + b[3]) / 2 - 1 for i, a in enumerate(boxes) for b in boxes[:i])


@pytest.mark.parametrize('medium', ['120', 'slides'])
def test_a_transparency_is_never_brighter_than_its_lamp(tmp_path, monkeypatch, either, medium):
    d = tmp_path / 'c'
    d.mkdir()
    Image.new('RGB', (1600, 1200), (255, 255, 255)).save(d / 'a.png')
    film, _ = film_of(d, tmp_path, monkeypatch, '--medium', medium)
    s = next(s for s in film.shots if s.do == 'look')
    t = (s.t0 + s.t1) / 2
    im, = film.shoot([int(t * film.fps)])
    x, y, w, h, _ = film.table.spot(s.spec['photo'])
    px, py, _ = Lens(film.view(t), film.W, film.H).project(x, y)
    white = im[int(py) - 3:int(py) + 3, int(px) - 3:int(px) + 3].mean((0, 1))
    assert (white < np.array(film.surface.base) - 2).all() and white.min() > 150


def test_a_match_cut_leaves_the_subject_where_it_was(folder, tmp_path, monkeypatch):
    import json
    _, out = film_of(folder, tmp_path, monkeypatch, '--medium', '120')
    boxes = [.1, .6, .3, .9], [.7, .1, .8, .4]
    (out / 'plan.json').write_text(json.dumps({'photos_dir': str(folder), 'medium': 'print', 'shots': [
        {'do': 'fill', 'photo': n, 'subject': b} for n, b in zip((1, 5), boxes)]}), encoding='utf-8')
    film, *_ = cli._open(out / 'plan.json', 720)
    seen = []
    for s, b, t in zip(film.shots, boxes, (film.shots[1].t0 - 1e-4, film.shots[1].t0)):
        lens, (x, y, w, h, _) = Lens(film.view(t), film.W, film.H), film.table.spot(s.spec['photo'])
        (l, u, _), (r, d, _) = (lens.project(x + (b[i] - .5) * w, y + (b[i + 1] - .5) * h) for i in (0, 2))
        seen.append(((l + r) / 2, (u + d) / 2, ((r - l) * (d - u)) ** .5))
        v = film.view(t)
        assert abs(v.x - x) + v.w / 2 <= w / 2 + 1e-3 and abs(v.y - y) + v.w / film.asp / 2 <= h / 2 + 1e-3      # nor past the edge
    assert np.allclose(*seen, atol=3)


def test_the_lamp_is_heard_when_it_strikes(folder, tmp_path, monkeypatch):
    film, _ = film_of(folder, tmp_path, monkeypatch, '--medium', '120')
    x = np.abs(sound.score(film)).max(0)
    assert np.argmax(x > .02) / sound.SR == pytest.approx(film.strike, abs=.05)
    assert x[:int((film.strike - .05) * sound.SR)].max() < 1e-3


def test_film_fits_the_photograph():
    """4:3 landscapes stand across 120 film (6x4.5), 3:2 landscapes lie along 35 mm; every photograph is upright and whole."""
    for size, kind, wide in (((4000, 3000), '120', 56), ((3000, 2000), '135', 36), ((2000, 3000), '135', 24), ((3000, 3000), '120', 56)):
        photos = [{'n': i, 'file': f'{i}.jpg', 'width': size[0], 'height': size[1]} for i in range(1, 6)]
        t = lay(photos, 'film', 'tidy', 16 / 9)
        for p in photos:
            x, y, w, h, rot = t.spot(p['file'])
            assert t.where[p['file']][0].kind == kind and abs(w - wide) < .1 and abs(w / h - size[0] / size[1]) < 1e-6 and abs(rot) < 5


def test_the_default_camera_stays_on_its_rail(folder, tmp_path, monkeypatch):
    """One direction, level, from each picture to its neighbour."""
    film, _ = film_of(folder, tmp_path, monkeypatch, '--title', 'x')
    vs = [film.view(t) for t in np.arange(0, film.duration, 1 / 30)]
    far = max(abs(b.x - a.x) for a, b in zip(vs, vs[1:]))
    assert all(b.x - a.x > -.05 * a.w / 30 for a, b in zip(vs, vs[1:]) if a.w > .9 * film.beam) and far < .1 * film.beam
    assert all(abs(v.rot) < 1.5 for v in vs)
    xs = [film.table.spot(s.spec['photo'])[0] for s in film.shots if s.spec.get('photo')]
    assert xs == sorted(xs)


def test_every_word_on_the_film_can_be_changed_or_removed(folder, tmp_path, monkeypatch):
    import json
    film, out = film_of(folder, tmp_path, monkeypatch, '--medium', '135')
    raw = json.loads((out / 'plan.json').read_text(encoding='utf-8'))
    t = next(s.t0 + 1 for s in film.shots if s.do == 'look')

    def shot(**k):
        (out / 'plan.json').write_text(json.dumps({**raw, **k}), encoding='utf-8')
        f, args, _, photos = cli._open(out / 'plan.json', 720)
        return R.rgb(f, args, photos, [int(t * f.fps)])[0].astype(int)
    bare = shot(edge_text=False, edge_date=False, edge_number=False)
    for k in ({'edge_text': 'ANYTHING AT ALL'}, {'edge_number': True}):
        assert np.abs(shot(**{'edge_text': False, 'edge_date': False, 'edge_number': False, **k}) - bare).max() > 60


@pytest.mark.parametrize('do', ['look', 'low', 'fill', 'loupe'])
def test_captions_are_legible_in_every_shot(tmp_path, monkeypatch, either, do):
    """Lettering is never thrown out of focus or left outside the picture: it changes some pixels a lot."""
    import json
    d = tmp_path / 'c'
    d.mkdir()
    Image.new('RGB', (1600, 1200), (60, 120, 170)).save(d / 'a.png')
    _, out = film_of(d, tmp_path, monkeypatch)
    got = []
    for words in ('', '图注 Caption'):
        raw = {'photos_dir': str(d), 'title': 'keeps the framing', 'shots': [{'do': 'look', 'photo': 1, 'beats': 2, 'caption': '.'}, {'do': do, 'photo': 1, 'beats': 8, 'caption': words or '.'}]}
        if do == 'look':
            raw['shots'] = raw['shots'][1:]
        (out / 'plan.json').write_text(json.dumps(raw), encoding='utf-8')
        f, args, _, photos = cli._open(out / 'plan.json', 720)
        got.append(R.rgb(f, args, photos, [int((f.duration - 2.2) * f.fps)])[0].astype(int))
    assert np.abs(got[0] - got[1]).max() > 110


@pytest.mark.parametrize('refused', ['multisampling', 'everything'])
def test_a_gpu_is_left_only_when_it_gives_no_surface_at_all(monkeypatch, refused):
    """Skia refuses multisampling on Intel; that alone once sent whole films to the CPU."""
    import skia
    from lightbox import gpu

    def make(ctx, budgeted, info, samples=0):
        return None if samples or refused == 'everything' else 'surface'
    monkeypatch.setattr(skia.Surface, 'MakeRenderTarget', make)
    if refused == 'everything':
        with pytest.raises(RuntimeError):
            gpu._target(None, 8, 8, skia.kRGBA_8888_ColorType, gpu.MSAA)
    else:
        assert gpu._target(None, 8, 8, skia.kRGBA_8888_ColorType, gpu.MSAA) == 'surface'
