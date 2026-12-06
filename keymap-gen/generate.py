"""Generate config/eyelash_corne.keymap and keymap-page/out/index.html from keymap.toml.

  python keymap-gen/generate.py           validate, line up the grids in keymap.toml,
                                          write the .keymap and the page
  python keymap-gen/generate.py --format  only line up the grids in keymap.toml
  python keymap-gen/generate.py --check   validate, check the grids are lined up and the
                                          .keymap is up to date; write nothing
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import config  # noqa: E402
import dts  # noqa: E402
import fmt  # noqa: E402
import page  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(REPO, 'keymap.toml')
RUN = 'Run: python keymap-gen/generate.py and commit both files.'


def read(path):
    """File text with LF line ends, or None."""
    try:
        with open(path, encoding='utf-8') as f:
            return f.read().replace('\r\n', '\n')
    except OSError:
        return None


def write_if_changed(path, current, text):
    if current == text:  # also on a CRLF checkout: rewriting would only show a phantom change
        return False
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
    return True


def check(text, root=REPO):
    """Problems for --check: validation, unformatted grids, out-of-date .keymap. Empty list = OK."""
    try:
        cfg = config.parse(text, root, os.path.basename(SOURCE))
    except config.ConfigError as e:
        return e.errors
    problems = []
    if fmt.format_text(text, root) != text:
        problems.append('keymap.toml: the grids are not lined up. ' + RUN)
    if read(os.path.join(root, cfg.keymap_path)) != dts.emit(cfg):
        problems.append(f'{cfg.keymap_path} is not what keymap.toml generates. ' + RUN)
    return problems


def main(argv):
    args = argv[1:]
    if len(args) > 1 or (args and args[0] not in ('--check', '--format')):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    mode = args[0] if args else None
    text = read(SOURCE)
    if text is None:
        print(f'{SOURCE}: cannot read it', file=sys.stderr)
        return 1

    if mode == '--check':
        problems = check(text)
        for p in problems:
            print(p, file=sys.stderr)
        if problems:
            return 1
        print('OK: keymap.toml is valid and lined up, and the .keymap is up to date.')
        return 0

    if mode == '--format':
        changed = write_if_changed(SOURCE, text, fmt.format_text(text, REPO))
        print('keymap.toml: grids lined up' if changed else 'keymap.toml: no change')
        return 0

    try:
        cfg = config.parse(text, REPO, os.path.basename(SOURCE))
    except config.ConfigError as e:
        for line in e.errors:
            print(line, file=sys.stderr)
        print(f'{len(e.errors)} problem(s); nothing written.', file=sys.stderr)
        return 1
    if write_if_changed(SOURCE, text, fmt.format_text(text, REPO)):
        print('keymap.toml: grids lined up')
    path = os.path.join(REPO, cfg.keymap_path)
    if write_if_changed(path, read(path), dts.emit(cfg)):
        print(f'{cfg.keymap_path}: {len(cfg.layers)} layers written')
    else:
        print(f'{cfg.keymap_path}: unchanged')
    data = page.write(cfg)
    print(f'{page.OUT}: HEAD {data["head"]}, flashed {data["flashed"]}, {len(data["pending"])} pending commit(s)')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
