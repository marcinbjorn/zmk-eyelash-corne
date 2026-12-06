"""Build the keymap web page data and keymap-page/out/index.html from a validated Config."""
import datetime
import json
import os
import subprocess
import sys

TEMPLATE = 'keymap-page/template.html'
OUT = 'keymap-page/out/index.html'
FLASHED = 'keymap-page/flashed.txt'
PENDING_PATHS = ['config', 'boards', 'build.yaml']


def m(t):
    g, cap, desc = t
    return {'g': g, 'cap': cap, 'desc': desc}


def key_meaning(c, value):
    mods, code = value
    labels = frozenset(c.modifiers[x] for x in mods)
    hit = c.sends.get((labels, code))
    if hit:
        return m(hit)
    if not labels:
        return m((c.key_group, code, code))
    text = '+'.join([l for l in c.mod_order if l in labels] + [c.key_names.get(code, code)])
    return m((c.combo_group, text, text))


def fill(t, **kw):
    g, cap, desc = t
    return (g, cap.format(**kw), desc.format(**kw))


def describe(c, cell):
    k = {'raw': cell.binding()}
    base = c.layer_names[0]
    if cell.text == c.broken_binding:
        k['broken'] = cell.pos in c.broken
    if cell.pos in c.broken and cell.text == c.broken_binding:
        k['tap'] = m(c.broken_meaning)
    elif cell.name == c.trans_behavior:
        k['tap'] = {'kind': 'trans', 'cap': '', 'desc': c.trans_desc.format(base=base)}
    elif cell.text in c.meanings:
        k['tap'] = m(c.meanings[cell.text])
    else:
        tap = hold = None
        keys = [a for a in cell.args if a.type == 'key']
        layers = [a for a in cell.args if a.type == 'layer']
        if cell.holdtap:
            h = c.holdtaps[cell.name]
            hold_arg, tap_arg = cell.args
            if tap_arg.type == 'key':
                tap = key_meaning(c, tap_arg.value)
            hold = m(h['hold_meaning']) if h['hold_meaning'] else key_meaning(c, hold_arg.value)
            hold['ms'] = h['hold_ms']
            k['ht'] = cell.name
        else:
            if keys:
                tap = key_meaning(c, keys[-1].value)
            if layers:
                hold = m(fill(c.layer_hold, layer=c.layer_names[layers[0].value]))
        k['tap'] = tap or {'cap': '', 'desc': ''}
        if hold:
            k['hold'] = hold
    if cell.pos == c.knob:
        k['knob'] = c.knob_note
    return k


def git(root, *args):
    return subprocess.run(['git', *args], cwd=root, capture_output=True, text=True, encoding='utf-8',
                          check=True).stdout.strip()


def build_data(c, with_git=True):
    layers = [{'name': n, 'keys': [describe(c, cell) for cell in cells]}
              for n, cells in zip(c.layer_names, c.layers)]
    pos_name = []
    for p, k in enumerate(layers[0]['keys']):
        if p in c.pos_names:
            pos_name.append(c.pos_names[p])
        elif p == c.knob:
            pos_name.append(c.knob_name)
        elif p in c.broken:
            pos_name.append(c.broken_name)
        else:
            pos_name.append(c.default_name.format(cap=k['tap']['cap'] or '?'))
    hold_taps = {n: {'name': h['name'], 'flavor': h['flavor'], 'term': h['hold_ms'], 'quick': h['quick_tap_ms'],
                     'idle': h['idle_ms'], 'onRelease': bool(h.get('on_release'))} for n, h in c.holdtaps.items()}
    data = {'layers': layers, 'layout': c.layout, 'groups': c.groups, 'holdTaps': hold_taps, 'posName': pos_name,
            'knob': c.knob, 'transparent': {'hides_with': c.trans_hides_with}}
    if with_git:
        flashed = head = '?'
        pending = []
        try:
            with open(os.path.join(c.root, FLASHED), encoding='utf-8') as f:
                flashed = f.read().strip()
            head = git(c.root, 'rev-parse', '--short', 'HEAD')
            if head != flashed:
                pending = [l for l in git(c.root, 'log', '--format=%h·%s', f'{flashed}..HEAD', '--',
                                          *PENDING_PATHS).split('\n') if l]
        except (OSError, subprocess.CalledProcessError) as e:
            print(f'warning: page firmware status incomplete ({e})', file=sys.stderr)
        data.update(head=head, flashed=flashed, pending=pending, built=datetime.date.today().isoformat())
    return data


def write(c):
    data = build_data(c)
    with open(os.path.join(c.root, TEMPLATE), encoding='utf-8') as f:
        tpl = f.read()
    if '/*DATA*/null' not in tpl:
        raise SystemExit(f'{TEMPLATE}: no /*DATA*/null placeholder')
    js = json.dumps(data, ensure_ascii=False).replace('<', '\\u003c')
    out = os.path.join(c.root, OUT)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8', newline='\n') as f:
        f.write(tpl.replace('/*DATA*/null', js))
    return data
