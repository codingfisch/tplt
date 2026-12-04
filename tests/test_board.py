import os
import pytest

from tplt import tqdm
from tplt.board import Y, load_scripts, read_keys, diff_lines, Viewer

KEYS = {
    'start': '',
    'sort': 'right r',
    'cursor_pin': 'down down enter up',
    'add_runs': 'down add down add',
    'x_time_zoom': 'up up right right right + + <',
    'solo_log_smooth': 'up enter a s',
    'top_runs': 't t',
}


def write_log(path, script, code, labels, n_steps, acc=False, env=(), clock=None):
    script.write_text(code)
    pbar = tqdm(total=n_steps, log=str(path), log_env=env, plot_labels=labels, disable=True)
    for step in range(n_steps):
        if clock: clock.t += .25
        n = len(labels or [None])
        pbar.log(loss=[1 / (1 + step * (i + 1) / 10) for i in range(n)], time=step / 2)
        if acc: pbar.log(acc=step / n_steps)
        pbar.update(1)
    pbar.close()


@pytest.fixture
def logs(tmp_path, script, clock):
    logs = tmp_path / 'logs'
    labels = ['lr=.01', 'lr=.01', 'lr=.1', 'lr=.1']
    write_log(logs / 'r1.tsv', script, 'lr = 0.01\n', labels, 30, clock=clock)
    write_log(logs / 'r2.tsv', script, 'lr = 0.02\nbatch = 64\n', None, 40, clock=clock)
    write_log(logs / 'r3.tsv', script, 'lr = 0.02\nbatch = 32\n', None, 20, acc=True, clock=clock)
    return logs


@pytest.mark.parametrize('keys', KEYS.values(), ids=KEYS)
def test_keys(logs, keys, snapshot):
    viewer = Viewer(load_scripts([str(logs)]), logs / '.tplt_board.json')
    for key in keys.split():
        viewer.key(key)
    snapshot(viewer.render(100, 40))


def test_full_diff(logs):
    viewer = Viewer(load_scripts([str(logs)]), logs / '.tplt_board.json')
    viewer.key('down')
    lines = viewer.full_diff()
    assert 'r3 → r2' in lines[0]
    assert any('-batch = 32' in line for line in lines)
    assert any('+batch = 64' in line for line in lines)


def test_env_in_diff(tmp_path, script, monkeypatch):
    logs = tmp_path / 'logs'
    monkeypatch.delenv('MUON', raising=False)
    write_log(logs / 'r1.tsv', script, 'lr = 0.01\n', None, 5, env=['MUON'])
    monkeypatch.setenv('MUON', '1')
    write_log(logs / 'r2.tsv', script, 'lr = 0.01\n', None, 5, env=['MUON'])
    viewer = Viewer(load_scripts([str(logs)]), logs / '.tplt_board.json')
    assert '\033[32m+# env MUON=1\033[0m' in viewer.full_diff()


def test_filter_help_vim_keys(logs):
    viewer = Viewer(load_scripts([str(logs)]), logs / '.tplt_board.json')
    assert 'seconds' in viewer.metrics
    for raw in '/r1 lr\r':
        viewer.key(raw)
    assert [r.name for r in viewer.runs] == ['r1 lr=.1', 'r1 lr=.01']
    assert viewer.render(100, 40)[-1] == '/r1 lr'
    for raw in '/\x1b?k':
        viewer.key(raw)
    assert len(viewer.runs) == 4 and viewer.row == Y
    assert 'q\033[0;2m quit' in viewer.render(100, 40)[-1]


def test_long_line_diff(tmp_path, script):
    logs = tmp_path / 'logs'
    code = 'opt = Adam(' + 'x, ' * 40
    write_log(logs / 'r1.tsv', script, code + 'lr=1)\n', None, 5)
    write_log(logs / 'r2.tsv', script, code + 'lr=2)\n', None, 5)
    new, old = load_scripts([str(logs)])['train']
    tail = 'x, ' * 9 + 'lr='
    want = [f'\033[31m-…{tail}1)\033[0m', f'\033[32m+…{tail}2)\033[0m']
    assert diff_lines(old, new, 10, 60) == want


def test_live_reload(logs, script):
    assert load_scripts([str(logs)])
    assert load_scripts([str(logs)]) is None
    write_log(logs / 'r4.tsv', script, 'lr = 0.03\n', None, 10)
    assert [r.name for r in load_scripts([str(logs)])['train']][0] == 'r4'


def test_read_keys():
    r, w = os.pipe()
    os.write(w, b'\x1b[Aq\x1b[1;2Cx')
    assert read_keys(r, 0) == ['\x1b[A', 'q', '\x1b[1;2C', 'x']
    assert read_keys(r, 0) == []
    os.close(r), os.close(w)
