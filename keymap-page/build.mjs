// Builds the keymap page (out/index.html) from config/eyelash_corne.keymap,
// the physical layout (layout.json), what each combo does (usage.json) and the
// commit that is on the keyboard (flashed.txt).  Run: node keymap-page/build.mjs
import fs from 'node:fs';
import path from 'node:path';
import { execSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(here, '..');
const read = (p) => fs.readFileSync(p, 'utf8').replace(/\r\n/g, '\n');
const keymap = read(path.join(repo, 'config', 'eyelash_corne.keymap'));
const layout = JSON.parse(read(path.join(here, 'layout.json')));
const usage = JSON.parse(read(path.join(here, 'usage.json')));
const flashed = read(path.join(here, 'flashed.txt')).trim();
const git = (c) => execSync(`git ${c}`, { cwd: repo, encoding: 'utf8' }).trim();

// Positions that are physically broken (joystick in the middle)
const BROKEN = new Set([6, 19, 20, 21, 35]);
const KNOB = 34;

// ---- hold-tap behaviours: label -> settings
const holdTaps = {};
for (const m of keymap.matchAll(/(\w+): \w+ \{\n([^}]*?compatible = "zmk,behavior-hold-tap";[^}]*?)\n\s*\};/g)) {
  const b = m[2], g = (k) => (b.match(new RegExp(k + ' = <?"?([^>";]+)')) || [])[1];
  holdTaps[m[1]] = { name: g('display-name'), flavor: g('flavor'), term: +g('tapping-term-ms'),
    quick: +g('quick-tap-ms'), idle: +g('require-prior-idle-ms'), onRelease: /hold-trigger-on-release/.test(b) };
}

// ---- layers
const layers = [...keymap.matchAll(/display-name = "([^"]+)";\n\s*bindings = <\n([\s\S]*?)\n\s*>;/g)]
  .map((m) => ({ name: m[1], tokens: m[2].match(/&[^&]+/g).map((t) => t.trim().split(/\s+/)) }));
for (const l of layers) if (l.tokens.length !== 48) throw new Error(`${l.name}: ${l.tokens.length} keys`);

// ---- key names
const NAMES = { SEMI: ';', SQT: "'", BSLH: '\\', FSLH: '/', COMMA: ',', DOT: '.', MINUS: '-', EQUAL: '=', LBKT: '[', RBKT: ']',
  GRAVE: '`', BSPC: 'Bksp', RET: 'Enter', ENTER: 'Enter', SPACE: 'Space', TAB: 'Tab', DEL: 'Del', ESC: 'Esc', INS: 'Ins',
  HOME: 'Home', END: 'End', PG_UP: 'PgUp', PG_DN: 'PgDn', LEFT: '←', RIGHT: '→', UP: '↑', DOWN: '↓', PSCRN: 'PrtSc',
  PAUSE_BREAK: 'Pause', C_MUTE: 'Mute', LGUI: 'Win', RGUI: 'Win', LCTRL: 'Ctrl', RCTRL: 'Ctrl', LSHFT: 'Shift', RSHFT: 'Shift',
  LALT: 'Alt', RALT: 'AltGr' };
const SHIFTED = { N1: '!', N2: '@', N3: '#', N4: '$', N5: '%', N6: '^', N7: '&', N8: '*', N9: '(', N0: ')', MINUS: '_',
  EQUAL: '+', BSLH: '|', LBKT: '{', RBKT: '}', GRAVE: '~', SEMI: ':', SQT: '"', COMMA: '<', DOT: '>', FSLH: '?' };
const MODS = { LC: 'Ctrl', LA: 'Alt', LS: 'Shift', LG: 'Win', RC: 'Ctrl', RA: 'AltGr', RS: 'Shift', RG: 'Win' };
const keyName = (k) => NAMES[k] || (/^N\d$/.test(k) ? k.slice(1) : k);

// "LC(LA(LS(F14)))" -> {mods:[Ctrl,Alt,Shift], key:"F14"}
function parseCode(code) {
  const mods = [];
  let m;
  while ((m = code.match(/^(L[CASG]|R[CASG])\((.*)\)$/))) { mods.push(MODS[m[1]]); code = m[2]; }
  return { mods, key: code };
}
const ORDER = ['Ctrl', 'Alt', 'AltGr', 'Shift', 'Win'];
const comboText = ({ mods, key }) => [...[...new Set(mods)].sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b)), keyName(key)].join('+');
const NAV = new Set(['LEFT', 'RIGHT', 'UP', 'DOWN', 'HOME', 'END', 'PG_UP', 'PG_DN']);

// What a key code does: {g, cap, desc, combo}
function describeCode(code) {
  const c = parseCode(code);
  const combo = comboText(c);
  const u = usage.combos[combo];
  if (u) return { g: u[0], cap: u[1], desc: u[2], combo };
  if (c.mods.length === 1 && c.mods[0] === 'Shift' && SHIFTED[c.key]) return { g: 'type', cap: SHIFTED[c.key], desc: SHIFTED[c.key], combo };
  if (c.mods.length) return { g: 'edit', cap: combo, desc: combo, combo };
  if (NAV.has(c.key)) return { g: 'nav', cap: keyName(c.key), desc: keyName(c.key), combo };
  if (/^C_/.test(c.key)) return { g: 'media', cap: keyName(c.key), desc: keyName(c.key), combo };
  if (/^F\d+$/.test(c.key)) return { g: 'edit', cap: c.key, desc: c.key, combo };
  return { g: 'type', cap: keyName(c.key), desc: keyName(c.key), combo };
}
const MOUSE = { MOVE_UP: 'Mouse ↑', MOVE_DOWN: 'Mouse ↓', MOVE_LEFT: 'Mouse ←', MOVE_RIGHT: 'Mouse →', LCLK: 'Click', RCLK: 'Right click', MCLK: 'Middle click' };

function describe(tok, pos, li) {
  const [b, a1, a2] = tok;
  const raw = tok.join(' ');
  const k = { raw };
  if (b === '&none') {
    k.tap = BROKEN.has(pos) ? { g: 'off', cap: '', desc: 'Does not work (broken joystick)' } : { g: 'off', cap: '', desc: 'Nothing' };
    k.broken = BROKEN.has(pos);
  } else if (b === '&trans') k.tap = { g: 'trans', cap: '', desc: 'Same as QWERTY' };
  else if (b === '&kp') k.tap = describeCode(a1);
  else if (b === '&lt') { k.tap = describeCode(a2); k.hold = { g: 'layer', cap: layers[+a1].name, desc: `${layers[+a1].name} layer while held` }; }
  else if (holdTaps[b.slice(1)]) {
    const ht = holdTaps[b.slice(1)];
    k.tap = describeCode(a2);
    if (b === '&hlg') k.hold = { g: 'tf', cap: 'TF menu', desc: 'TextFix menu (F18, sent when you let go)' };
    else {
      const c = parseCode(a1);
      k.hold = !c.mods.length && NAMES[c.key] && /Ctrl|Shift|Alt|Win/.test(NAMES[c.key])
        ? { g: 'mod', cap: NAMES[c.key], desc: `${NAMES[c.key]} (${/^R/.test(c.key) ? 'right' : 'left'})` }
        : describeCode(a1);
    }
    k.hold.ms = ht.term; k.ht = b.slice(1);
  } else if (b === '&gresc') k.tap = { g: 'type', cap: 'Esc', desc: 'Esc (with Shift or Win: ` and ~)' };
  else if (b === '&mmv' || b === '&mkp') k.tap = { g: 'nav', cap: MOUSE[a1] || a1, desc: MOUSE[a1] || a1 };
  else if (b === '&caps_word') k.tap = { g: 'type', cap: 'Caps word', desc: 'Caps Word: capitals until the end of the word' };
  else if (b === '&key_repeat') k.tap = { g: 'type', cap: 'Repeat', desc: 'Repeat the last key' };
  else if (b === '&bootloader') k.tap = { g: 'sys', cap: 'Boot', desc: 'Bootloader: this half shows up as a USB drive for flashing' };
  else if (b === '&studio_unlock') k.tap = { g: 'sys', cap: 'Unlock', desc: 'Unlock ZMK Studio' };
  else if (b === '&out') k.tap = { g: 'sys', cap: 'USB/BT', desc: 'Switch output USB ↔ Bluetooth' };
  else if (b === '&rgb_ug') k.tap = { g: 'sys', cap: 'RGB fx+', desc: 'Underglow effect speed up' };
  else k.tap = { g: 'type', cap: raw, desc: raw };
  if (pos === KNOB) k.knob = 'Turn: volume up / down';
  return k;
}
const data = layers.map((l, li) => ({ name: l.name, keys: l.tokens.map((t, p) => describe(t, p, li)) }));

// QWERTY tap label names each position for the tables
const THUMB = { 42: 'left thumb, outer', 43: 'left thumb, middle', 44: 'left thumb, inner', 45: 'right thumb, inner', 46: 'right thumb, middle', 47: 'right thumb, outer' };
const posName = data[0].keys.map((k, p) => THUMB[p] || (p === KNOB ? 'knob press' : BROKEN.has(p) ? 'joystick' : `${k.tap.cap || '?'} key`));

const head = git('rev-parse --short HEAD');
const pending = head === flashed ? [] : git(`log --format=%h·%s ${flashed}..HEAD -- config boards build.yaml`).split('\n').filter(Boolean);
const now = new Date();
const out = {
  layers: data, layout: layout.keys, groups: usage.groups, holdTaps, posName, knob: KNOB,
  head, flashed, pending, built: `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`,
};
const tpl = read(path.join(here, 'template.html'));
fs.mkdirSync(path.join(here, 'out'), { recursive: true });
const json = JSON.stringify(out).replace(/</g, '\\u003c');
fs.writeFileSync(path.join(here, 'out', 'index.html'), tpl.replace('/*DATA*/null', json));
console.log(`out/index.html: ${data.length} layers, HEAD ${head}, flashed ${flashed}, ${pending.length} pending commit(s)`);
