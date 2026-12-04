#!/usr/bin/env python3
"""tplt's README tqdm animation: a mock training script in vim (top pane) is run in a shell (bottom pane) after each
edit to it: official tqdm, tplt's tqdm with a loss plot, an acc plot next to it. One real tmux recording, kept as
tqdm.cast.json in the working dir (delete it to record again). Off screen (SITE), the bars redraw every step (tplt's,
tqdm's at up to 120 Hz, not 10 Hz) and steps keep to a grid of SLEEP: one frame each.

Usage (TPLT: this repo, PY: a python with tplt and tqdm, PYTHONPATH is passed on):
    python $TPLT/assets/scripts/tqdm.py tqdm.svg --python $PY
"""
import argparse
import os
from pathlib import Path

from utils import ROWS, VIM_ROWS, STEPS, SLEEP, RUN_S, ESC, VIM, END, animate, edit_keys, env, tmux_record

SHOWN = ROWS - 1  # rows shown: not the last, below the plots (the shell's cursor while they draw, then its prompt)
START = f'''import time, random

for step in range({STEPS}):
    time.sleep({SLEEP})
    loss = random.uniform(1, 2) / (1 + step)
'''
EDITS = [['o', 'from tqdm import tqdm', ESC, '/range(', ('enter',), ('i', 't'), 'qdm(', ESC, ('f', ')'), 'a)',
          ESC],
         [('g', 'g'), 'jw', ('c', 'w', 't'), 'plt', ESC, '/tqdm(', ('enter',), ('i', '('), 'pbar:=', ESC, '$',
          ('i', ')'), ESC, 'Go', 'pbar.log(loss=loss)  # optional: plots below the bar', ESC],
         ['G', ('O', 'a'), 'cc = 100 / (1 + loss)', ESC, 'j0', ('f', ')'), ('i', ','), ' acc=acc', ESC]]


def record_scene(python):
    Path('train.py').write_text(START)
    env(python)
    keys_ = edit_keys(EDITS) + [f'{RUN_S}:\x02']  # a last key: the recording ends RUN_S after the last run's enter
    events = tmux_record('tplt_tqdm', VIM, VIM_ROWS, ROWS, keys_)
    assert Path('train.py').read_text() == END, 'vim left another train.py than expected'
    return events


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('out')
    p.add_argument('--python', required=True, type=os.path.abspath, help='a python with tplt and tqdm')
    a = p.parse_args()
    animate('tqdm', a.out, lambda: record_scene(a.python), SHOWN)
