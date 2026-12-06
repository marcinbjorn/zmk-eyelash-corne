"""Load and validate keymap.toml. All problems are collected and raised together."""
import json
import os
import re
import tomllib

from cells import CellError, grid_rows, parse_key, split_call

HERE = os.path.dirname(os.path.abspath(__file__))
KEYCODES_FILE = os.path.join(HERE, 'zmk-keycodes.txt')
ARG_TYPES = ('key', 'layer', 'word')
COLOR = re.compile(r'#[0-9a-fA-F]{6}$')
WORD = re.compile(r'[A-Za-z0-9_]+$')
LAYER_NAME = re.compile(r'''[^\s'"(),]+$''')
DTS_LABEL = re.compile(r'^\s*(\w+)\s*:\s*[\w,-]+\s*\{', re.M)

SCHEMA = {
    'board': {'rows', 'sensors', 'keymap', 'layout'},
    'layers': {'name', 'keys'},
    'alias': None,
    'groups': None,
    'modifiers': None,
    'sends': None,
    'defaults': {'key_group', 'combo_group'},
    'behaviors': None,
    'meanings': None,
    'layer_keys': {'hold'},
    'transparent': {'behavior', 'desc', 'hides_with'},
    'holdtaps': None,
    'positions': {'broken', 'broken_binding', 'broken_meaning', 'broken_name', 'knob', 'knob_name',
                  'knob_note', 'default_name', 'names', 'sets'},
    'combos': {'name', 'positions', 'binding'},
    'dts': {'preamble', 'macros', 'behaviors'},
}
GROUP_FIELDS = {'name', 'color', 'about', 'plain_cap', 'skip_base_taps'}
HOLDTAP_FIELDS = {'node', 'name', 'flavor', 'hold_ms', 'quick_tap_ms', 'idle_ms', 'only_with',
                  'on_release', 'hold', 'tap', 'hold_meaning'}
HOLDTAP_REQUIRED = ['node', 'name', 'flavor', 'hold_ms', 'quick_tap_ms', 'idle_ms', 'only_with', 'hold', 'tap']


class ConfigError(Exception):
    def __init__(self, errors):
        super().__init__('\n'.join(errors))
        self.errors = errors


class Arg:
    def __init__(self, type_, text, value):
        self.type, self.text, self.value = type_, text, value


class Cell:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def binding(self):
        out = '&' + self.name
        for a in self.args:
            out += ' ' + (str(a.value) if a.type == 'layer' else a.text)
        return out


def load_keycodes():
    with open(KEYCODES_FILE, encoding='utf-8') as f:
        return {l.strip() for l in f if l.strip() and not l.startswith('#')}


def load(path):
    with open(path, encoding='utf-8') as f:
        text = f.read()
    return parse(text, os.path.dirname(os.path.abspath(path)), os.path.basename(path))


def parse(text, root, fname='keymap.toml'):
    v = Validator(root, fname)
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise ConfigError([f'{fname}: {e}'])
    cfg = v.run(data)
    if v.errors:
        raise ConfigError(v.errors)
    return cfg


class Config:
    pass


class Validator:
    def __init__(self, root, fname):
        self.root, self.fname, self.errors = root, fname, []
        self.keycodes = load_keycodes()

    def err(self, msg):
        self.errors.append(f'{self.fname}: {msg}')

    def table(self, data, key):
        v = data.get(key, {})
        if not isinstance(v, dict):
            self.err(f'[{key}] must be a table')
            return {}
        return v

    # ---- helpers
    def meaning(self, value, where):
        """[group, cap, desc?] -> (g, cap, desc) or None."""
        if (not isinstance(value, list) or len(value) not in (2, 3)
                or not all(isinstance(x, str) for x in value)):
            self.err(f'{where}: expected [group, cap, description?], found {value!r}')
            return None
        self.group_ref(value[0], where)
        return (value[0], value[1], value[2] if len(value) == 3 else value[1])

    def group_ref(self, g, where):
        if g not in self.group_ids:
            self.err(f'{where}: unknown group "{g}"')

    def placeholders(self, text, where, **kw):
        """Trial-format a text with {name} placeholders; report unknown ones."""
        if not isinstance(text, str):
            self.err(f'{where}: must be a string')
            return False
        try:
            text.format(**kw)
        except (KeyError, IndexError, ValueError) as e:
            allowed = ', '.join('{' + k + '}' for k in kw) or 'none'
            self.err(f'{where}: bad placeholder in {text!r} ({e!r}); allowed: {allowed}')
            return False
        return True

    def string(self, value, where):
        if not isinstance(value, str):
            self.err(f'{where}: must be a string, found {value!r}')
            return False
        return True

    def position(self, p, where):
        if not isinstance(p, int) or isinstance(p, bool) or not 0 <= p < self.npos:
            self.err(f'{where}: position {p!r} out of range 0..{self.npos - 1}')
            return False
        return True

    # ---- main
    def run(self, data):
        c = Config()
        c.root = self.root
        for key, val in data.items():
            if key not in SCHEMA:
                self.err(f'unknown section [{key}]')
                continue
            fields = SCHEMA[key]
            if fields is None:
                continue
            items = val if isinstance(val, list) else [val]
            for item in items:
                if isinstance(item, dict):
                    for f in item:
                        if f not in fields:
                            self.err(f'[{key}]: unknown field "{f}"')

        # board + layout
        board = self.table(data, 'board')
        c.rows = board.get('rows')
        if not (isinstance(c.rows, list) and c.rows and all(isinstance(n, int) and n > 0 for n in c.rows)):
            self.err('[board] rows must be a list of positive numbers')
            c.rows = []
        c.sensors = board.get('sensors', '')
        if not self.string(c.sensors, '[board] sensors'):
            c.sensors = ''
        c.keymap_path = board.get('keymap', 'config/eyelash_corne.keymap')
        c.layout_path = board.get('layout', '')
        c.layout = []
        try:
            with open(os.path.join(self.root, c.layout_path), encoding='utf-8') as f:
                c.layout = json.load(f)['keys']
        except (OSError, ValueError, KeyError, TypeError) as e:
            self.err(f'[board] layout "{c.layout_path}" cannot be read: {e}')
        self.npos = sum(c.rows)
        if c.layout and self.npos != len(c.layout):
            self.err(f'[board] rows add up to {self.npos} keys, but {c.layout_path} has {len(c.layout)} keys')

        # groups
        groups = self.table(data, 'groups')
        c.groups = []
        for gid, g in groups.items():
            if not WORD.match(gid):
                self.err(f'[groups] "{gid}": a group id may only use letters, digits and _')
            if not isinstance(g, dict):
                self.err(f'[groups] {gid}: must be a table')
                continue
            for f in g:
                if f not in GROUP_FIELDS:
                    self.err(f'[groups] {gid}: unknown field "{f}"')
            if not isinstance(g.get('name'), str) or not g.get('name'):
                self.err(f'[groups] {gid}: has no name')
            if not isinstance(g.get('color'), str) or not COLOR.match(g['color']):
                self.err(f'[groups] {gid}: color {g.get("color")!r} is not #rrggbb')
            c.groups.append({'id': gid, 'name': g.get('name', ''), 'color': g.get('color', ''),
                             'about': g.get('about', ''), 'plain_cap': bool(g.get('plain_cap', False)),
                             'skip_base_taps': bool(g.get('skip_base_taps', False))})
        self.group_ids = {g['id'] for g in c.groups}

        # modifiers
        mods = self.table(data, 'modifiers')
        c.modifiers = {}
        for k, lbl in mods.items():
            if not WORD.match(k) or not isinstance(lbl, str):
                self.err(f'[modifiers] {k}: expected WRAPPER = "label"')
                continue
            c.modifiers[k] = lbl
        self.mod_order = []
        for lbl in c.modifiers.values():
            if lbl not in self.mod_order:
                self.mod_order.append(lbl)
        c.mod_order = self.mod_order

        # dts
        dts = self.table(data, 'dts')
        c.dts = {k: dts.get(k, '') for k in ('preamble', 'macros', 'behaviors')}
        labels = set()
        for k in ('macros', 'behaviors'):
            if not isinstance(c.dts[k], str):
                self.err(f'[dts] {k} must be a string')
                c.dts[k] = ''
            labels |= set(DTS_LABEL.findall(c.dts[k]))

        # behaviours
        beh = self.table(data, 'behaviors')
        c.behaviors = {}
        for name, types in beh.items():
            if not WORD.match(name):
                self.err(f'[behaviors] "{name}": not a valid name')
                continue
            if not isinstance(types, list) or any(t not in ARG_TYPES for t in types):
                self.err(f'[behaviors] {name}: argument types must be a list of {", ".join(ARG_TYPES)}')
                continue
            c.behaviors[name] = types

        # hold-taps
        pos = self.table(data, 'positions')
        sets = pos.get('sets', {}) if isinstance(pos.get('sets', {}), dict) else {}
        hts = self.table(data, 'holdtaps')
        c.holdtaps = {}
        for name, h in hts.items():
            if not isinstance(h, dict):
                self.err(f'[holdtaps.{name}] must be a table')
                continue
            for f in h:
                if f not in HOLDTAP_FIELDS:
                    self.err(f'[holdtaps.{name}]: unknown field "{f}"')
            missing = [f for f in HOLDTAP_REQUIRED if f not in h]
            if missing:
                self.err(f'[holdtaps.{name}]: missing {", ".join(missing)}')
                continue
            if not all([self.string(h[f], f'[holdtaps.{name}] {f}') for f in ('node', 'name', 'flavor', 'hold', 'tap')]):
                continue
            for f in ('hold_ms', 'quick_tap_ms', 'idle_ms'):
                if not isinstance(h[f], int) or h[f] < 0:
                    self.err(f'[holdtaps.{name}]: {f} must be a whole number of ms')
            for f in ('hold', 'tap'):
                if h[f] not in c.behaviors and h[f] not in labels:
                    self.err(f'[holdtaps.{name}]: {f} "{h[f]}" is not a behaviour or a label in [dts] macros/behaviors')
            if not isinstance(h['only_with'], list):
                self.err(f'[holdtaps.{name}]: only_with must be a list of set names')
            else:
                for s in h['only_with']:
                    if s not in sets:
                        self.err(f'[holdtaps.{name}]: unknown set "{s}" in only_with')
            if name in c.behaviors:
                self.err(f'[holdtaps.{name}]: also defined in [behaviors]')
            hm = None
            if 'hold_meaning' in h:
                hm = self.meaning(h['hold_meaning'], f'[holdtaps.{name}] hold_meaning')
            elif h['hold'] != 'kp':
                self.err(f'[holdtaps.{name}]: hold "{h["hold"]}" is not kp, so it needs hold_meaning')
            c.holdtaps[name] = dict(h, hold_meaning=hm,
                                    types=['key' if h['hold'] == 'kp' else 'word',
                                           'key' if h['tap'] == 'kp' else 'word'])
        all_beh = {**c.behaviors, **{n: h['types'] for n, h in c.holdtaps.items()}}
        c.all_behaviors = all_beh
        for name in all_beh:
            if name in self.keycodes:
                self.err(f'"{name}" is both a behaviour and a key code')
            if name in c.modifiers:
                self.err(f'"{name}" is both a behaviour and a modifier wrapper')

        # alias
        alias = self.table(data, 'alias')
        c.alias = {}
        for a, target in alias.items():
            try:
                name, _ = split_call(target) if isinstance(target, str) else (None, None)
            except CellError:
                name = None
            if name not in all_beh:
                self.err(f'[alias] "{a}" points to unknown behaviour {target!r}')
                continue
            c.alias[a] = target

        # positions
        c.broken = pos.get('broken', [])
        if not isinstance(c.broken, list):
            self.err('[positions] broken must be a list')
            c.broken = []
        c.broken = [p for p in c.broken if self.position(p, '[positions] broken')]
        c.broken_binding = pos.get('broken_binding', 'none')
        c.broken_meaning = self.meaning(pos.get('broken_meaning', ['off', '']), '[positions] broken_meaning') \
            if c.broken else None
        c.broken_name = pos.get('broken_name', '')
        c.knob = pos.get('knob')
        if c.knob is not None and not self.position(c.knob, '[positions] knob'):
            c.knob = None
        c.knob_name = pos.get('knob_name', '')
        c.knob_note = pos.get('knob_note', '')
        c.default_name = pos.get('default_name', '{cap} key')
        if not self.placeholders(c.default_name, '[positions] default_name', cap=''):
            c.default_name = '{cap}'
        c.pos_names = {}
        for k, n in (pos.get('names', {}) or {}).items():
            try:
                p = int(k)
            except ValueError:
                self.err(f'[positions.names] "{k}" is not a position number')
                continue
            if self.position(p, '[positions.names]'):
                c.pos_names[p] = n
        c.sets = {}
        for s, ps in sets.items():
            if not isinstance(ps, list):
                self.err(f'[positions.sets] {s} must be a list')
                continue
            c.sets[s] = [p for p in ps if self.position(p, f'[positions.sets] {s}')]

        # combos
        combos = data.get('combos', [])
        c.combos = []
        for i, cb in enumerate(combos if isinstance(combos, list) else []):
            ok = True
            for f in ('name', 'positions', 'binding'):
                if f not in cb:
                    self.err(f'[[combos]] #{i + 1}: missing {f}')
                    ok = False
            if ok:
                ok = self.string(cb['name'], f'[[combos]] #{i + 1} name') and                     self.string(cb['binding'], f'[[combos]] {cb["name"]} binding')
                if ok and not (isinstance(cb['positions'], list) and cb['positions']):
                    self.err(f'[[combos]] {cb["name"]}: positions must be a list of numbers')
                    ok = False
            if ok:
                for p in cb['positions']:
                    self.position(p, f'[[combos]] {cb["name"]}')
                c.combos.append(cb)

        # page meanings
        defaults = self.table(data, 'defaults')
        c.key_group = defaults.get('key_group', '')
        c.combo_group = defaults.get('combo_group', '')
        self.group_ref(c.key_group, '[defaults] key_group')
        self.group_ref(c.combo_group, '[defaults] combo_group')

        c.sends = {}
        c.key_names = {}
        for k, val in self.table(data, 'sends').items():
            try:
                mods, code = parse_key(k, c.modifiers, self.keycodes)
            except CellError as e:
                self.err(f'[sends] "{k}": cannot read it as a key ({e})')
                continue
            m = self.meaning(val, f'[sends] "{k}"')
            if m:
                key = (frozenset(c.modifiers[x] for x in mods), code)
                c.sends[key] = m
                if not mods:
                    c.key_names[code] = m[1]

        c.meanings = {}
        for k, val in self.table(data, 'meanings').items():
            try:
                name, _ = split_call(k)
            except CellError as e:
                self.err(f'[meanings] "{k}": cannot read it as a cell ({e})')
                continue
            if name not in all_beh:
                self.err(f'[meanings] "{k}": unknown behaviour "{name}"')
                continue
            m = self.meaning(val, f'[meanings] "{k}"')
            if m:
                c.meanings[k] = m

        lk = self.table(data, 'layer_keys')
        c.layer_hold = self.meaning(lk.get('hold'), '[layer_keys] hold') if 'hold' in lk else None
        if c.layer_hold and not all([self.placeholders(t, '[layer_keys] hold', layer='') for t in c.layer_hold[1:]]):
            c.layer_hold = None
            self.layer_hold_bad = True

        tr = self.table(data, 'transparent')
        c.trans_behavior = tr.get('behavior')
        c.trans_desc = tr.get('desc', '')
        if not self.placeholders(c.trans_desc, '[transparent] desc', base=''):
            c.trans_desc = ''
        c.trans_hides_with = tr.get('hides_with')
        if tr:
            if c.trans_behavior not in all_beh:
                self.err(f'[transparent] behavior "{c.trans_behavior}" is not a behaviour')
            if c.trans_hides_with is not None:
                self.group_ref(c.trans_hides_with, '[transparent] hides_with')

        # layers
        layers = data.get('layers', [])
        if not isinstance(layers, list) or not layers:
            self.err('no [[layers]]')
            layers = []
        names = [l.get('name') if isinstance(l, dict) else None for l in layers]
        self.layer_index = {}
        for i, n in enumerate(names):
            if not isinstance(n, str) or not n.strip():
                self.err(f'layer {i + 1} has no name')
            elif not LAYER_NAME.match(n):
                self.err(f'layer name "{n}": no spaces, quotes, parentheses or commas')
            elif n in self.layer_index:
                self.err(f'layer name "{n}" is used twice')
            else:
                self.layer_index[n] = i
        c.layer_names = [n if isinstance(n, str) else '' for n in names]
        c.layers = []
        for i, l in enumerate(layers):
            c.layers.append(self.layer(c, i, c.layer_names[i], l.get('keys', '') if isinstance(l, dict) else ''))
        if c.layer_hold is None and not getattr(self, 'layer_hold_bad', False) and any(a.type == 'layer' for l in c.layers if l for cell in l for a in cell.args):
            self.err('[layer_keys] hold is missing')
        return c

    def layer(self, c, li, lname, text):
        if not isinstance(text, str):
            self.err(f'layer {lname}: keys must be a string')
            return None
        rows = grid_rows(text)
        if len(rows) != len(c.rows):
            self.err(f'layer {lname}: expected {len(c.rows)} rows, found {len(rows)}')
            return None
        bad = False
        for r, (row, n) in enumerate(zip(rows, c.rows), start=1):
            if len(row) != n:
                self.err(f'layer {lname}, row {r}: expected {n} keys, found {len(row)}')
                bad = True
        if bad:
            return None
        out = []
        pos = 0
        for r, row in enumerate(rows, start=1):
            for col, (text_, wide) in enumerate(row, start=1):
                where = f'layer {lname}, row {r}, key {col} (position {pos})'
                out.append(self.cell(c, li, lname, r, col, pos, text_, wide, where))
                pos += 1
        for p in c.broken:
            cell = out[p]
            if cell and cell.text != c.broken_binding:
                self.err(f'{cell.where}: "{cell.raw}" is on a broken position; it must be {c.broken_binding}')
        return out

    def cell(self, c, li, lname, r, col, pos, raw, wide, where):
        text = c.alias.get(raw, raw)
        cell = Cell(layer=lname, li=li, row=r, col=col, pos=pos, raw=raw, text=text, wide=wide,
                    where=where, name=None, args=[], holdtap=False)
        try:
            name, args = split_call(text)
        except CellError as e:
            self.err(f'{where}: "{raw}" {e}')
            return cell
        if name in c.all_behaviors:
            types = c.all_behaviors[name]
            args = args or []
            if len(args) != len(types):
                self.err(f'{where}: "{raw}" {name} takes {len(types)} argument(s), found {len(args)}')
                return cell
            cell.name = name
            cell.holdtap = name in c.holdtaps
            for t, a in zip(types, args):
                if t == 'key':
                    try:
                        cell.args.append(Arg(t, a, parse_key(a, c.modifiers, self.keycodes)))
                    except CellError as e:
                        self.err(f'{where}: "{raw}" {e}')
                elif t == 'layer':
                    if a not in self.layer_index:
                        self.err(f'{where}: "{raw}" "{a}" is not a layer name')
                    else:
                        cell.args.append(Arg(t, a, self.layer_index[a]))
                else:
                    if not WORD.match(a):
                        self.err(f'{where}: "{raw}" "{a}" is not a valid word')
                    cell.args.append(Arg(t, a, a))
            if (not any(t in ('key', 'layer') for t in types) and text not in c.meanings
                    and name != c.trans_behavior
                    and not (pos in c.broken and text == c.broken_binding)):
                self.err(f'{where}: "{raw}" has no entry in [meanings]')
            return cell
        if 'kp' not in c.behaviors:
            self.err(f'{where}: "{raw}" is a key, but [behaviors] has no kp')
            return cell
        if args is None and name not in self.keycodes:
            self.err(f'{where}: "{raw}" unknown behaviour or key code "{name}"')
            return cell
        if args is not None and name not in c.modifiers:
            self.err(f'{where}: "{raw}" unknown behaviour or modifier wrapper "{name}"')
            return cell
        try:
            cell.args.append(Arg('key', text, parse_key(text, c.modifiers, self.keycodes)))
            cell.name = 'kp'
        except CellError as e:
            self.err(f'{where}: "{raw}" {e}')
        return cell
