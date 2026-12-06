"""Grid and cell parsing for keymap.toml.

A grid is a multi-line string: one board row per line, cells split by whitespace,
lines starting with # are comments. A cell is `name` or `name(arg,arg)` with nested
parens allowed in the args. A key expression is CODE or WRAP(key expression).
"""
import re

NAME = re.compile(r'[A-Za-z0-9_]+$')


class CellError(ValueError):
    pass


def grid_rows(text):
    """Return a list of rows; each row is a list of (cell_text, wide_gap_before)."""
    rows = []
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith('#'):
            continue
        parts = re.split(r'(\s+)', s)
        row = []
        wide = False
        for p in parts:
            if not p:
                continue
            if p.isspace():
                wide = len(p) >= 3
            else:
                row.append((p, wide))
                wide = False
        rows.append(row)
    return rows


def split_call(text):
    """'name' -> ('name', None); 'name(a,b(c))' -> ('name', ['a', 'b(c)'])."""
    depth = 0
    for ch in text:
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
            if depth < 0:
                raise CellError('unbalanced parentheses')
    if depth:
        raise CellError('unbalanced parentheses')
    i = text.find('(')
    if i < 0:
        if not NAME.match(text):
            raise CellError('not a valid name')
        return text, None
    name = text[:i]
    if not NAME.match(name):
        raise CellError('not a valid name')
    if not text.endswith(')'):
        raise CellError('text after the closing parenthesis')
    inner = text[i + 1:-1]
    # the first '(' must close at the very end
    depth = 0
    for j, ch in enumerate(text[i:], start=i):
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
            if depth == 0 and j != len(text) - 1:
                raise CellError('text after the closing parenthesis')
    args, depth, cur = [], 0, ''
    for ch in inner:
        if ch == ',' and depth == 0:
            args.append(cur)
            cur = ''
            continue
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        cur += ch
    args.append(cur)
    if any(a == '' for a in args):
        raise CellError('empty argument')
    return name, args


def parse_key(text, modifiers, keycodes):
    """Key expression -> (list of wrapper names, outer first; key code). Raises CellError."""
    mods = []
    while True:
        name, args = split_call(text)
        if args is None:
            break
        if name not in modifiers:
            raise CellError(f'unknown modifier wrapper "{name}"')
        if len(args) != 1:
            raise CellError(f'modifier wrapper "{name}" takes one argument')
        mods.append(name)
        text = args[0]
    if name not in keycodes:
        raise CellError(f'unknown key code "{name}"')
    return mods, name
