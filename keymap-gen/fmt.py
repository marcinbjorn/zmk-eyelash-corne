"""Line up the `keys = '''...'''` grids of keymap.toml like the physical board.

Columns come from the x positions in layout.json (units of 1/100 key). Rows that share
at least one x share columns (the main rows); a row without a shared x (the thumbs) gets
its own columns. A column is as wide as its longest cell in any layer; a slot with no key
in a row is filled with spaces. Neighbouring columns more than one key apart get a wider
gap. Comment lines, blank lines and everything outside the grids stay as they are.
"""
import json
import os
import re
import tomllib

KEY_UNIT = 100          # layout.json: 1/100 key
GAP, WIDE_GAP = '  ', '     '
GRID = re.compile(r"(keys\s*=\s*''')(.*?)(''')", re.S)


def wide_gap(x_before, x):
    return x - x_before > KEY_UNIT


def _is_cells(line):
    s = line.strip()
    return bool(s) and not s.startswith('#')


def format_text(text, root):
    """Return text with aligned grids; unchanged when the grids cannot be read (validation reports why)."""
    try:
        data = tomllib.loads(text)
        rows = data['board']['rows']
        with open(os.path.join(root, data['board']['layout']), encoding='utf-8') as f:
            xs = [k[0] for k in json.load(f)['keys']]
    except (tomllib.TOMLDecodeError, KeyError, TypeError, OSError, ValueError, IndexError):
        return text
    if sum(rows) != len(xs):
        return text
    starts = [sum(rows[:r]) for r in range(len(rows))]
    row_xs = [xs[s:s + n] for s, n in zip(starts, rows)]

    # rows sharing an x share columns
    groups = []
    for r, rx in enumerate(row_xs):
        for g in groups:
            if set(rx) & g['xs']:
                g['rows'].append(r)
                g['xs'] |= set(rx)
                break
        else:
            groups.append({'rows': [r], 'xs': set(rx)})
    group_of = {r: g for g in groups for r in g['rows']}

    blocks = list(GRID.finditer(text))
    grids = []
    for b in blocks:
        cells = [l.split() for l in b.group(2).split('\n') if _is_cells(l)]
        if len(cells) != len(rows) or any(len(c) != n for c, n in zip(cells, rows)):
            return text
        grids.append(cells)

    width = {}
    for cells in grids:
        for r, row in enumerate(cells):
            for cell, x in zip(row, row_xs[r]):
                key = (id(group_of[r]), x)
                width[key] = max(width.get(key, 0), len(cell))

    def line(r, row):
        g = group_of[r]
        at = dict(zip(row_xs[r], row))
        out, prev = '', None
        for x in sorted(g['xs']):
            if prev is not None:
                out += WIDE_GAP if wide_gap(prev, x) else GAP
            out += at.get(x, '').ljust(width.get((id(g), x), 0))
            prev = x
        return out.rstrip()

    out, last = [], 0
    for b, cells in zip(blocks, grids):
        lines, r = [], 0
        for l in b.group(2).split('\n'):
            if _is_cells(l):
                lines.append(line(r, cells[r]))
                r += 1
            else:
                lines.append(l)
        out += [text[last:b.start(2)], '\n'.join(lines)]
        last = b.end(2)
    out.append(text[last:])
    return ''.join(out)
