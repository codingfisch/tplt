#!/usr/bin/env python3
"""tplt's README plot: the output of tplt's examples/grid.py as a still SVG below the script in vim like in tqdm.svg
(plot.svg), without vim's command line and the typed command.

Usage (TPLT: this repo, PY: a python with tplt and numpy; --example: if the script isn't in TPLT/assets/scripts):
    python $TPLT/assets/scripts/plot.py --python $PY
"""
import argparse
import os
import shutil
from pathlib import Path

from utils import env, tmp_dir, tmux_record, save, snapshots

VIM = 'vim --clean -S vimrc grid.py'
EXAMPLE = Path(__file__).absolute().parents[2] / 'examples' / 'grid.py'


def still(events, cols, rows, out, drop):
    """The screen after events, without the shell's last prompt and the rows drop, as a one-frame SVG."""
    s = snapshots(events, cols, rows)[-1][1]
    s = [row for r, row in enumerate(s) if r not in drop and ''.join(c.data for c in row).rstrip() != '$']
    save([(0, tuple(s))], cols, out, fps=1, end_hold=0)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--example', type=os.path.abspath, default=EXAMPLE, required=not EXAMPLE.exists(),
                   help="tplt's examples/grid.py")
    p.add_argument('--python', required=True, type=os.path.abspath, help='a python with tplt and numpy')
    a = p.parse_args()
    with tmp_dir():
        shutil.copy(a.example, 'grid.py')
        env(a.python, site=False)
        lines = Path('grid.py').read_text().splitlines()
        n_code, cols = len(lines), max(map(len, lines))
        top = n_code + 1  # the script and vim's command line
        rows = top + 1 + 34  # the pane border, the command, the plots and a prompt
        keys = ['1:python grid.py', '.1:\r', '3:\x02']  # a last key: the recording ends 3 s after enter
        events = tmux_record('tplt_plot', VIM, top, rows, keys, cols=cols)
    still(events, cols, rows, 'plot.svg', drop=(n_code, top + 1))  # vim's command line, the typed command
