"""Generate config/eyelash_corne.keymap and keymap-page/out/index.html from keymap.toml.

  python keymap-gen/generate.py          validate, write the .keymap and the page
  python keymap-gen/generate.py --check  validate and compare the .keymap with the file; write nothing
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
import dts  # noqa: E402
import page  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(REPO, 'keymap.toml')


def main(argv):
    check = '--check' in argv[1:]
    unknown = [a for a in argv[1:] if a != '--check']
    if unknown:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        cfg = config.load(SOURCE)
    except config.ConfigError as e:
        for line in e.errors:
            print(line, file=sys.stderr)
        print(f'{len(e.errors)} problem(s); nothing written.', file=sys.stderr)
        return 1
    text = dts.emit(cfg)
    path = os.path.join(REPO, cfg.keymap_path)
    try:
        with open(path, encoding='utf-8') as f:
            current = f.read().replace('\r\n', '\n')
    except OSError:
        current = None
    if check:
        if current != text:
            print(f'{cfg.keymap_path} is not what keymap.toml generates. '
                  'Run: python keymap-gen/generate.py and commit both files.', file=sys.stderr)
            return 1
        print(f'OK: keymap.toml is valid and {cfg.keymap_path} is up to date.')
        return 0
    if current == text:
        # also on a CRLF checkout: rewriting would only show a phantom change
        print(f'{cfg.keymap_path}: unchanged')
    else:
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        print(f'{cfg.keymap_path}: {len(cfg.layers)} layers written')
    data = page.write(cfg)
    print(f'{page.OUT}: HEAD {data["head"]}, flashed {data["flashed"]}, {len(data["pending"])} pending commit(s)')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
