#!/usr/bin/env python3
"""tplt's README tbrd animation, continuing tqdm.svg: its final train.py in vim (top pane) gets log='logs' and runs in
the shell (bottom pane), gets (10 + step) and runs again, then tbrd logs is typed in the shell pane, which is zoomed to
compare the two runs: diff, both plotted, log axes. One real tmux recording, kept as tbrd.cast.json in the working dir
(delete it to record again). Off screen, the board is set to plot loss and acc (not seconds) and the bars redraw at
60 Hz.

Usage (TPLT: this repo, PY: a python with tplt, PYTHONPATH is passed on):
    python $TPLT/assets/scripts/tbrd.py tbrd.svg --python $PY
"""
import argparse
import json
import os
from pathlib import Path

from utils import ROWS, VIM_ROWS, STEPS, RUN_S, VIM, END, ESC, animate, edit_keys, env, keys, tmux_record

LOGGED = END.replace(f'tqdm(range({STEPS}))', f"tqdm(range({STEPS}), log='logs')")
TBRD_S = 1.2  # after typing tbrd logs, before it opens
# the quote pair is typed at once (a lone ' would turn the rest of the file into a string until its partner)
EDITS = [[f'/range({STEPS}', ('enter',), ('f', ')'), 'a', ", log=", ("'", "'", 'left'), 'logs', ESC],
         ['/1 + step', ('enter',), ('s', '1'), '0', ESC]]


def all_keys():
    """The edits and runs (edit_keys), then clear, type tbrd logs, a pause (TBRD_S) to read it, zoom the shell pane,
    open the board, log axes."""
    out = edit_keys(EDITS) + keys(('\x0c',), 'tbrd logs', wait=RUN_S) + keys(('\x02', 'z'), ('enter',), wait=TBRD_S)
    return out + ['1.8:a', '2:\x02']  # a last key: the recording ends after the log axes


def record_scene(python):
    Path('train.py').write_text(END)
    Path('logs').mkdir()
    Path('logs/.tplt_board.json').write_text(json.dumps({'train': {'shown': ['acc', 'loss']}}))
    path = []
    if not (Path(python).parent / 'tbrd').exists():  # tplt not installed, only on PYTHONPATH
        Path('bin').mkdir()
        Path('bin/tbrd').write_text(f'#!/bin/sh\nexec {python} -m tplt.board "$@"\n')
        Path('bin/tbrd').chmod(0o755)
        path = [Path('bin').absolute()]
    env(python, *path)
    events = tmux_record('tplt_tbrd', VIM, VIM_ROWS, ROWS, all_keys())
    assert Path('train.py').read_text() == LOGGED.replace('(1 + step)', '(10 + step)'), \
        'vim left another train.py than expected'
    assert len(list(Path('logs').glob('*.tsv'))) == 2, 'expected two logged runs'
    return events


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('out')
    p.add_argument('--python', required=True, type=os.path.abspath, help='a python with tplt')
    a = p.parse_args()
    animate('tbrd', a.out, lambda: record_scene(a.python))
