"""Tests for the keymap generator. Run: python -m unittest discover keymap-gen"""
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import config  # noqa: E402
import dts  # noqa: E402
import fmt  # noqa: E402
import generate  # noqa: E402
import page  # noqa: E402

REPO = os.path.dirname(HERE)
FIX = os.path.join(HERE, 'fixtures')


def read(path):
    with open(path, encoding='utf-8') as f:
        return f.read().replace('\r\n', '\n')


SOURCE = read(os.path.join(REPO, 'keymap.toml'))
# the source with runs of spaces shortened to two, so tests can name cells as "F19  N1  N2"
COMPACT = re.sub(' {2,}', '  ', SOURCE)


def semantic(text):
    text = re.sub(r'//[^\n]*', '', text)
    return ' '.join(text.split())


class Generated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = config.parse(SOURCE, REPO)

    def test_keymap_matches_fixture(self):
        self.assertEqual(semantic(dts.emit(self.cfg)), semantic(read(os.path.join(FIX, 'expected.keymap'))))

    def test_page_data_matches_fixture(self):
        exp = json.loads(read(os.path.join(FIX, 'expected-page.json')))
        got = page.build_data(self.cfg, with_git=False)
        base = exp['layers'][0]['name']
        for layer in exp['layers']:
            for k in layer['keys']:
                for part in ('tap', 'hold'):
                    if part in k:
                        k[part].pop('combo', None)
                # known change: transparent keys carry kind "trans" instead of a colour group
                if k['tap'].get('g') == 'trans':
                    k['tap'] = {'kind': 'trans', 'cap': '', 'desc': f'Same as {base}'}
        # known change: mo(Fn) on the right outer thumb shows as a Layers hold key labelled Fn
        exp['layers'][0]['keys'][47].update(tap={'cap': '', 'desc': ''},
                                            hold={'g': 'layer', 'cap': 'Fn', 'desc': 'Fn layer while held'})
        self.assertEqual(len(got['layers']), len(exp['layers']))
        for gl, el in zip(got['layers'], exp['layers']):
            self.assertEqual(gl['name'], el['name'])
            for p, (gk, ek) in enumerate(zip(gl['keys'], el['keys'])):
                self.assertEqual(gk, ek, f'{gl["name"]} position {p}')
        self.assertEqual(got['posName'], exp['posName'])
        self.assertEqual(got['holdTaps'], exp['holdTaps'])
        self.assertEqual(got['knob'], exp['knob'])

    def test_page_without_git_or_flashed(self):
        import contextlib
        import io
        import tempfile
        cfg = config.parse(SOURCE, REPO)
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stderr(err):
            cfg.root = tmp  # no flashed.txt, not a git repository
            data = page.build_data(cfg)
            os.makedirs(os.path.join(tmp, 'keymap-page'))
            with open(os.path.join(tmp, page.FLASHED), 'w', encoding='utf-8') as f:
                f.write('abc1234\n')
            data2 = page.build_data(cfg)
        self.assertEqual((data['flashed'], data['pending']), ('?', []))
        self.assertEqual(data2['flashed'], 'abc1234')
        self.assertIn('warning', err.getvalue())

    def test_groups_ordered_with_colours(self):
        got = page.build_data(self.cfg, with_git=False)
        self.assertEqual([g['id'] for g in got['groups']][:3], ['type', 'mod', 'edit'])
        self.assertTrue(all(re.match(r'#[0-9a-f]{6}$', g['color']) for g in got['groups']))


class Formatting(unittest.TestCase):
    def test_source_is_formatted(self):
        self.assertEqual(fmt.format_text(SOURCE, REPO), SOURCE)

    def test_idempotent(self):
        once = fmt.format_text(COMPACT, REPO)
        self.assertNotEqual(once, COMPACT)
        self.assertEqual(fmt.format_text(once, REPO), once)

    def test_only_grids_change(self):
        once = fmt.format_text(COMPACT, REPO)
        outside = re.compile(r"keys\s*=\s*'''.*?'''", re.S)
        self.assertEqual(outside.sub('', once), outside.sub('', COMPACT))
        self.assertIn('# thumbs: left outer, middle, inner | right inner, middle, outer\n', once)

    def test_misaligned_grid_fails_check(self):
        bad = SOURCE.replace('gresc    Q', 'gresc Q', 1)
        self.assertNotEqual(bad, SOURCE)
        problems = generate.check(bad)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn('the grids are not lined up', problems[0])
        self.assertIn('python keymap-gen/generate.py', problems[0])
        self.assertEqual(generate.check(SOURCE), [])

    def test_aligned_and_compact_parse_the_same(self):
        a, b = config.parse(SOURCE, REPO), config.parse(COMPACT, REPO)
        self.assertEqual([[x.binding() for x in l] for l in a.layers], [[x.binding() for x in l] for l in b.layers])
        # .keymap gaps come from layout.json, not from the spacing in keymap.toml
        self.assertEqual([dts.layer_rows(a, l) for l in a.layers], [dts.layer_rows(b, l) for l in b.layers])


class Validation(unittest.TestCase):
    def errors(self, old, new, count=1):
        self.assertIn(old, COMPACT)
        text = COMPACT.replace(old, new, count)
        with self.assertRaises(config.ConfigError) as cm:
            config.parse(text, REPO)
        return '\n'.join(cm.exception.errors)

    def assertError(self, old, new, *parts, count=1):
        msg = self.errors(old, new, count)
        for p in parts:
            self.assertIn(p, msg)
        return msg

    def test_valid_source(self):
        config.parse(SOURCE, REPO)

    def test_rows_sum_vs_layout(self):
        self.assertError('rows = [13, 15, 14, 6]', 'rows = [13, 15, 14, 7]', 'add up to 49 keys', 'has 48 keys')

    def test_wrong_row_count(self):
        self.assertError('__  __  __  __  __  __\n', '', 'layer Fn: expected 4 rows, found 3')

    def test_wrong_cells_per_row(self):
        self.assertError('F19  N1  N2', 'F19  N1  N1  N2', 'layer NUMBER, row 1: expected 13 keys, found 14')

    def test_duplicate_layer_name(self):
        self.assertError('name = "NUMBER"', 'name = "QWERTY"', 'layer name "QWERTY" is used twice')

    def test_empty_layer_name(self):
        self.assertError('name = "Fn"', 'name = ""', 'layer 4 has no name')

    def test_unknown_behaviour_or_key(self):
        self.assertError('F19  N1  N2', 'F19  N1  XYZ', 'layer NUMBER, row 1, key 3 (position 2): "XYZ"',
                         'unknown behaviour or key code "XYZ"')

    def test_unknown_key_in_argument(self):
        self.assertError('hml(LC(T),T)', 'hml(LC(T),TT)', 'layer QWERTY, row 1, key 6 (position 5)',
                         'unknown key code "TT"')

    def test_unknown_modifier(self):
        self.assertError('LC(F19)  LS(N1)', 'LC(F19)  LX(N1)', 'layer SYMBOL, row 1, key 2 (position 1)',
                         'unknown behaviour or modifier wrapper "LX"')

    def test_unknown_nested_modifier(self):
        self.assertError('out(OUT_TOG)  LA(LS(LC(F14)))', 'out(OUT_TOG)  LA(LQ(LC(F14)))', 'position 31', 'unknown modifier wrapper "LQ"')

    def test_unbalanced_parens(self):
        self.assertError('LC(F19)  LS(N1)', 'LC(F19)  LS(N1', 'layer SYMBOL, row 1, key 2 (position 1)',
                         'unbalanced parentheses')

    def test_wrong_arg_count(self):
        self.assertError('lt(SYMBOL,BSPC)', 'lt(SYMBOL)', 'layer QWERTY, row 4, key 2 (position 43)',
                         'lt takes 2 argument(s), found 1')

    def test_layer_arg_not_layer(self):
        self.assertError('lt(SYMBOL,BSPC)', 'lt(SYMBOLS,BSPC)', 'position 43', '"SYMBOLS" is not a layer name')

    def test_behaviour_without_meaning(self):
        self.assertError('rgb_ug(RGB_SPI)  COMMA', 'rgb_ug(RGB_SPX)  COMMA',
                         'keymap.toml: layer NUMBER, row 3, key 10 (position 37): "rgb_ug(RGB_SPX)" has no entry in [meanings]')

    def test_unknown_group_in_sends(self):
        self.assertError('C_MUTE = ["media", "Mute"]', 'C_MUTE = ["music", "Mute"]', '[sends] "C_MUTE": unknown group "music"')

    def test_unknown_group_in_defaults(self):
        self.assertError('key_group = "type"', 'key_group = "typo"', '[defaults] key_group: unknown group "typo"')

    def test_unknown_group_in_meanings_and_holdtaps(self):
        msg = self.errors('studio_unlock = ["sys"', 'studio_unlock = ["system"')
        self.assertIn('[meanings] "studio_unlock": unknown group "system"', msg)
        self.assertError('hold_meaning = ["tf"', 'hold_meaning = ["textfix"', '[holdtaps.hlg] hold_meaning: unknown group')

    def test_group_without_name(self):
        self.assertError('name = "Media", ', '', '[groups] media: has no name')

    def test_group_bad_colour(self):
        self.assertError('color = "#d33f87"', 'color = "pink"', "[groups] media: color 'pink' is not #rrggbb")

    def test_broken_position_not_none(self):
        self.assertError('hml(LC(T),T)  --', 'hml(LC(T),T)  Q', 'layer QWERTY, row 1, key 7 (position 6): "Q"',
                         'broken position')

    def test_holdtap_unknown_set(self):
        self.assertError('only_with = ["left", "middle", "thumbs"]', 'only_with = ["lefty", "middle", "thumbs"]',
                         '[holdtaps.hmr]: unknown set "lefty"')

    def test_holdtap_missing_timing(self):
        self.assertError('hold_ms = 300\n', '', '[holdtaps.hlp]: missing hold_ms')

    def test_holdtap_unknown_hold(self):
        self.assertError('hold = "tf_menu"', 'hold = "tf_menux"', '[holdtaps.hlg]: hold "tf_menux" is not a behaviour')

    def test_position_out_of_range(self):
        self.assertError('knob = 34', 'knob = 48', '[positions] knob: position 48 out of range 0..47')

    def test_combo_position_out_of_range(self):
        self.assertError('positions = [1, 15, 29]', 'positions = [1, 15, 99]', '[[combos]] softoff: position 99 out of range')

    def test_set_position_out_of_range(self):
        self.assertError('thumbs = [42, 43, 44, 45, 46, 47]', 'thumbs = [42, 43, 44, 45, 46, 48]',
                         '[positions.sets] thumbs: position 48 out of range')

    def test_behaviour_is_key_code(self):
        self.assertError('rgb_ug = ["word"]', 'rgb_ug = ["word"]\nESC = []', '"ESC" is both a behaviour and a key code')

    def test_alias_to_unknown_behaviour(self):
        self.assertError('"__" = "trans"', '"__" = "transp"', '[alias] "__" points to unknown behaviour')

    def test_unparsable_sends_key(self):
        self.assertError('"LG(V)" = ', '"LG(V" = ', '[sends] "LG(V": cannot read it as a key')

    def test_unparsable_meanings_key(self):
        self.assertError('"out(OUT_TOG)" = ', '"out(OUT_TOG" = ', '[meanings] "out(OUT_TOG": cannot read it as a cell')

    def test_unknown_section(self):
        self.assertError('[alias]', '[aliases]', 'unknown section [aliases]')

    def test_unknown_field(self):
        self.assertError('knob_name = ', 'knob_label = ', '[positions]: unknown field "knob_label"')

    def test_bad_placeholder_layer_keys(self):
        self.assertError('"{layer} layer while held"', '"{lyr} layer while held"',
                         '[layer_keys] hold: bad placeholder', '{layer}')

    def test_bad_placeholder_default_name(self):
        self.assertError('default_name = "{cap} key"', 'default_name = "{x} key"',
                         '[positions] default_name: bad placeholder', '{cap}')

    def test_bad_placeholder_transparent(self):
        self.assertError('desc = "Same as {base}"', 'desc = "Same as {x}"', '[transparent] desc: bad placeholder')

    def test_raw_dts_field_types(self):
        msg = self.errors('node = "home_row_mod_left"', 'node = 5')
        self.assertIn('[holdtaps.hml] node: must be a string', msg)
        self.assertError('sensors = "&rsr_vol &rsr_trans"', 'sensors = 1', '[board] sensors: must be a string')
        self.assertError('binding = "&soft_off"', 'binding = 1', '[[combos]] softoff binding: must be a string')
        self.assertError('name = "softoff"', 'name = 2', '[[combos]] #1 name: must be a string')
        self.assertError('positions = [1, 15, 29]', 'positions = "1 15 29"', 'softoff: positions must be a list')
        self.assertError('positions = [1, 15, 29]', 'positions = [1, "15", 29]', "position '15' out of range")

    def test_group_id_word(self):
        self.assertError('media = { name', '"my media" = { name', '[groups] "my media": a group id may only use')

    def test_layer_name_characters(self):
        for bad in ('NUM BER', 'NUM(BER', 'NUM,BER', "NUM'BER"):
            self.assertError('name = "NUMBER"', f'name = "{bad}"', f'layer name "{bad}": no spaces')

    def test_all_errors_reported_together(self):
        msg = self.errors('F19  N1  N2', 'F19  XYZ  N2')
        text = COMPACT.replace('F19  N1  N2', 'F19  XYZ  N2').replace('knob = 34', 'knob = 99')
        with self.assertRaises(config.ConfigError) as cm:
            config.parse(text, REPO)
        self.assertEqual(len(cm.exception.errors), 2, cm.exception.errors)
        self.assertIn('XYZ', msg)


if __name__ == '__main__':
    unittest.main()
