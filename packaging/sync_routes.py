"""Build the bundled raid templates from an explicit maintainer export.

Run only on the release workstation. The app and CI never read a local library
to publish it. Only movement controls, timings and room rules are eligible.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re

HTML = Path(__file__).resolve().parents[1] / 'app' / 'Curse.html'
LAYOUT = {'curse': ((0, 3), (range(1, 4),)),
          'holiday': ((0, 1, 2), (range(1, 5), range(5, 10))),
          'marine': ((0, 3), (range(1, 5),))}
KEYS = {17, 30, 31, 32, 57}  # W A S D Space


def integer(value, cap=86_400_000_000):
    if type(value) is not int or not 0 <= value <= cap:
        raise ValueError('Invalid numeric field in route')
    return value


def empty():
    return dict(moves=[], cards=[], lead=[], wait=0, tail=0, link=False)


def movement(part, rooms):
    out = empty()
    held = set()
    end = 0
    for stamp, op, key in part['moves']:
        if (integer(stamp) < end or integer(key) not in KEYS or op not in ('KP', 'KR')
                or (key in held) != (op == 'KR')):
            raise ValueError('Invalid or non-movement input in route')
        (held.add if op == 'KP' else held.remove)(key)
        out['moves'].append([stamp, op, key])
        end = stamp
    if not end or held:
        raise ValueError('Incomplete route or missing key release')
    cuts = [integer(c, end-1) for c in part.get('cuts', [])]
    if cuts:
        if not cuts[0] or cuts != sorted(set(cuts)):
            raise ValueError('Invalid step cuts')
        out['cuts'] = cuts
    if rooms:
        points = [integer(t, end) for t in part['zonePoints']]
        rules = [[integer(r, 9), integer(limit, 99)] for r, limit in part['waitRules']]
        if len(points) != len(rules) or points != sorted(points):
            raise ValueError('Invalid checkpoint positions')
        remaining = iter(rooms)
        room = next(remaining)
        for number, limit in rules:
            if number != room:
                raise ValueError('Room waits are out of order')
            if not limit:
                room = next(remaining, None)
        if room is not None:
            raise ValueError('Missing end of room')
        out.update(zonePoints=points, waitRules=rules)
    return out


def template(project):
    theme = project['theme']
    indices, rooms = LAYOUT[theme]
    boss = indices[-1]
    parts = [empty() for _ in range(boss+3)]
    for j, i in enumerate(indices):
        parts[i] = movement(project['parts'][i], rooms[j] if i != boss else None)
    if theme != 'holiday':
        for i in (1, 2):
            parts[i]['link'] = True
    # Chests and the ending are common application logic, never an author's clicks.
    parts[boss+1]['moves'] = [[0, 'KP', 18], [104915, 'KR', 18]]
    result = dict(name=theme.title(), mode='holiday' if theme == 'holiday' else 'standard',
                  theme=theme, rooms=4 if theme == 'marine' else 3, id=theme, parts=parts, loop=True,
                  autoCards=True, autoZones=True, keyChest=False)
    if 'stepGap' in project:
        value = project['stepGap']
        result['stepGap'] = None if value is None else integer(value)
    return result


def render(html, library):
    for theme in LAYOUT:
        sources = [q for q in library['projects'] if q.get('theme') == theme
                   and q.get('name') == theme.title() and not q.get('single')]
        if len(sources) != 1:
            raise ValueError('Expected one named source for ' + theme.title())
        payload = json.dumps(template(sources[0]), separators=(',', ':'))
        prefix = 'const ' + theme + 'Project='
        html, count = re.subn('^' + prefix + r'.*?;$', prefix + payload + ';', html, flags=re.M)
        if count != 1:
            raise ValueError('Template not found for ' + theme.title())
    script = html.split('<script>')[1].split('</script>')[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return re.sub("script-src 'sha256-[^']+'", "script-src 'sha256-" + digest + "'", html)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('library', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    original = HTML.read_text(encoding='utf-8')
    content = render(original, json.loads(args.library.read_bytes()))
    if args.check and content != original:
        raise SystemExit('Raid templates are out of date. Sync them before releasing.')
    if content != original:
        HTML.write_text(content, encoding='utf-8')
