"""The plan: the one file between looking and filming.

`draft` writes a complete plan from the scan, good enough to render as is. An agent that has looked at the contact sheet edits
the few lines where eyes beat statistics. Every field has a default; `check` names the mistake and the choices.
"""
import json
from pathlib import Path

from .style import ASPECTS, BPM, SURFACES
from .table import FORMATS

MEDIA = ('film', 'negative', '135', '120', '135-negative', '120-negative', 'slides', 'print')          # film and negative give each photograph the format of its shape
ARRANGE = ('line', 'tidy', 'loose')
SHOTS = {                    # default beats
    'light': 6, 'open': 7, 'look': 4, 'low': 4, 'fill': 4, 'detail': 3, 'spread': 6, 'loupe': 6, 'table': 4, 'close': 7,
}
MOVES = ('auto', 'match', 'track', 'slide', 'rail', 'arc', 'push', 'cut')
TOP = {'photos_dir', 'format', 'fps', 'bpm', 'surface', 'medium', 'formats', 'arrange', 'title', 'subtitle', 'credit', 'edge_text', 'edge_date', 'edge_number', 'music', 'sound', 'order', 'shots'}
SHOT = {'do', 'photo', 'photos', 'focus', 'subject', 'zoom', 'beats', 'move', 'mark', 'caption', 'prompt'}


def _fill_ok(p, asp):
    """Fill the screen only when the crop keeps two thirds of the picture."""
    a = p['width'] / p['height']
    return min(a / asp, asp / a) >= 0.66


def _choose(pool, groups, n):
    """Every scene is heard, long scenes speak longer; within a scene the sharpest go first."""
    order, keep, quota = sorted(pool, key=lambda p: -p['sharp']), [], {s: 0 for s in groups}
    while len(keep) < n:
        left = [s for s in groups if any(p['scene'] == s and p not in keep for p in pool)]
        s = min(left, key=lambda s: ((quota[s] + 1) / len(groups[s]) ** 0.7, s))
        keep.append(next(p for p in order if p['scene'] == s and p not in keep))
        quota[s] += 1
    return sorted(keep, key=lambda p: p['n'])


def _edit(keep, asp, medium):
    """Rhythm: a new scene arrives three ways in turn, a run of one scene breaks into a spread, the table returns once."""
    film, shots = medium not in ('slides', 'print'), [{'do': 'open'}]
    loupe = detail = table = medium == 'print'
    i = turn = 0
    while i < len(keep):
        p, f = keep[i], keep[i]['file']
        first = i == 0 or keep[i - 1]['scene'] != p['scene']
        run = [q for q in keep[i:i + 3] if q['scene'] == p['scene']]
        ok = _fill_ok(p, asp) and medium != 'print'
        crowd = len(p['faces']) >= 12
        if first and not table and i >= len(keep) * .55 and len(keep) > 7:
            shots.append({'do': 'table', 'beats': 3})
            table = True
        if len(run) == 3 and not first and not any(s['do'] == 'spread' for s in shots[-4:]):
            shots.append({'do': 'spread', 'photos': [q['file'] for q in run]})
            i += 3
            continue
        if crowd and not loupe and i > len(keep) // 2:
            shots.append({'do': 'loupe', 'photo': f})
            loupe = True
        elif first and (turn % 3 == 0 or not ok):
            low = medium != 'print' and turn % 6 == 0
            shots.append({'do': 'low' if low else 'look', 'photo': f, 'beats': 3 if ok else 4, **({'mark': True} if film and not low else {})})
            if ok:
                shots.append({'do': 'fill', 'photo': f, 'beats': 3})
        elif ok and (first and turn % 3 == 1 or not first and shots[-1]['do'] != 'fill'):
            shots.append({'do': 'fill', 'photo': f})
            if not detail and 1 <= len(p['faces']) <= 6 and i > 1:
                shots.append({'do': 'detail', 'photo': f, 'beats': 3})
                detail = True
        else:
            shots.append({'do': 'look', 'photo': f, **({'mark': True} if film and first else {})})
        turn += first
        i += 1
    return shots + [{'do': 'close'}]


def _track(keep, asp, medium):
    """One rail, one direction: each picture is the neighbour of the last. Now and then the camera comes down, or leans."""
    shots, loupe = [{'do': 'open'}], medium in ('slides', 'print')
    if medium in ('film', '135', '120', 'slides') and len(keep) > 3:
        shots.insert(0, {'do': 'light'})                             # transparencies are nothing until the lamp comes on
    for i, p in enumerate(keep):
        f = p['file']
        if len(p['faces']) >= 12 and not loupe and i:
            shots.append({'do': 'loupe', 'photo': f})
            loupe = True
        elif i % 4 == 0 and _fill_ok(p, asp) and medium != 'print':
            shots += [{'do': 'look', 'photo': f}, {'do': 'fill', 'photo': f, 'beats': 5}]
        else:
            shots.append({'do': 'low' if i % 4 == 2 and medium != 'print' else 'look', 'photo': f, 'beats': 5})
    return shots + [{'do': 'close'}]


def draft(photos, folder, fmt='16:9', medium=None, surface=None, arrange=None, seconds=42, title='', credit='', music=None, subtitle='', edge_text=''):
    asp = ASPECTS[fmt][0] / ASPECTS[fmt][1]
    groups = {}
    for p in photos:
        groups.setdefault(p['scene'], []).append(p)
    if medium is None:
        medium = 'negative' if sum(p['negative'] for p in photos) > len(photos) / 2 else \
            'print' if surface in ('paper', 'rag', 'white', 'darkroom') else 'film'
    surface = surface or ('rag' if medium == 'print' else 'lightbox')
    arrange = arrange or 'line'

    pool = [p for p in photos if not p['similar_to']]
    limit, n = seconds * BPM / 60, len(pool)
    while True:                                                  # as many pictures as the time allows
        shots = (_track if arrange == 'line' else _edit)(_choose(pool, groups, n), asp, medium)
        if n <= 3 or sum(s.get('beats', SHOTS[s['do']]) for s in shots) <= limit:
            break
        n -= 1
    return {'photos_dir': str(Path(folder).resolve()), 'format': fmt, 'surface': surface, 'medium': medium, 'arrange': arrange,
            'title': title, 'subtitle': subtitle, 'credit': credit, 'edge_text': edge_text, 'music': str(Path(music).resolve()) if music else None, 'shots': shots}


def check(plan, photos):
    """Returns the plan with defaults filled in, or exits listing every problem at once."""
    known = {p['file'] for p in photos}
    stems = {}
    for f in known:
        stems.setdefault(Path(f).stem, f)
    numbers = {str(p['n']): p['file'] for p in photos}
    bad = []

    def one_of(name, v, choices):
        if v not in choices:
            bad.append(f'{name}: {v!r} is not one of {", ".join(map(str, choices))}')

    def photo(where, v):
        # 3 is the third picture on the contact sheet; "3" may also be a file called 3.jpg, and then the file wins
        f = numbers.get(str(v)) if isinstance(v, int) else v if v in known else stems.get(v) or numbers.get(v)
        if f is None:
            bad.append(f'{where}: no photo {v!r} (use its number on the contact sheet, or its file name in quotes)')
        return f

    for k in plan.keys() - TOP:
        bad.append(f'unknown field {k!r}; known: {", ".join(sorted(TOP))}')
    out = {'format': '16:9', 'fps': 30, 'bpm': BPM, 'surface': 'lightbox', 'medium': 'film', 'arrange': 'line', 'title': '', 'subtitle': '',
           'credit': '', 'edge_text': '', 'edge_date': True, 'edge_number': True, 'music': None, 'sound': 'lamp', 'order': None, 'formats': {}, **plan}
    one_of('format', out['format'], ASPECTS)
    one_of('surface', out['surface'], SURFACES)
    one_of('medium', out['medium'], MEDIA)
    one_of('arrange', out['arrange'], ARRANGE)
    one_of('fps', out['fps'], (24, 25, 30, 50, 60))
    if not isinstance(out['edge_text'], str) and out['edge_text'] is not False:
        bad.append('edge_text: a line of text, "" for camera and exposure, or false for nothing')
    one_of('sound', out['sound'], ('lamp', True, False))
    if out['music'] and not Path(out['music']).expanduser().is_file():
        bad.append(f'music: {out["music"]} does not exist')
    if out['order']:
        out['order'] = [photo('order', v) for v in out['order']]
    got = {}
    for name, vs in out['formats'].items() if isinstance(out['formats'], dict) else [(out['formats'], [])]:
        one_of('formats', name, FORMATS)
        for v in vs if isinstance(vs, list) else [vs]:
            got[photo(f'formats.{name}', v)] = name
    out['formats'] = got
    shots = []
    for i, s in enumerate(out.get('shots') or []):
        s, at = dict(s), f'shots[{i}]'
        for k in s.keys() - SHOT:
            bad.append(f'{at}: unknown field {k!r}; known: {", ".join(sorted(SHOT))}')
        one_of(f'{at}.do', s.get('do'), SHOTS)
        one_of(f'{at}.move', s.setdefault('move', 'auto'), MOVES)
        b = s.setdefault('beats', SHOTS.get(s.get('do'), 4))
        if not isinstance(b, (int, float)) or not 1 <= b <= 32:
            bad.append(f'{at}.beats: {b!r} should be a number from 1 to 32')
        if s.get('do') in ('look', 'low', 'fill', 'detail', 'loupe'):
            s['photo'] = photo(at, s.get('photo', '(missing)'))
        if s.get('do') == 'spread':
            s['photos'] = [photo(at, v) for v in s.get('photos', [])]
            if not 2 <= len(s['photos']) <= 4:
                bad.append(f'{at}: spread takes 2 to 4 photos, got {len(s["photos"])}')
        f = s.get('focus')
        if f is not None and not (isinstance(f, list) and len(f) == 2 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in f)):
            bad.append(f'{at}.focus: {f!r} should be [x, y], each 0 to 1 from the top left')
        b = s.get('subject')
        if b is not None and not (isinstance(b, list) and len(b) == 4 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in b) and b[0] < b[2] and b[1] < b[3] and s.get('photo')):
            bad.append(f'{at}.subject: {b!r} should be a box [left, top, right, bottom], each 0 to 1 from the top left, on a shot of one photo')
        if s['move'] == 'match' and not (b and shots and shots[-1].get('subject')):
            bad.append(f'{at}: a match cut needs "subject" on this shot and on the one before')
        z = s.get('zoom')
        if z is not None and not (isinstance(z, (int, float)) and 1 <= z <= 6):
            bad.append(f'{at}.zoom: {z!r} should be 1 to 6')
        shots.append(s)
    if not shots:
        bad.append('shots: empty')
    if bad:
        raise SystemExit('The plan has problems:\n  - ' + '\n  - '.join(bad))
    out['shots'] = shots
    return out


def read(path):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise SystemExit(f'No plan at {path}. `lightbox look <photos>` writes one.')
    except json.JSONDecodeError as e:
        raise SystemExit(f'{path} is not valid JSON: {e}')
