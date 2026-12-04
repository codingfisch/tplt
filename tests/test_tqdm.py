import re
import math
import pyte
from pathlib import Path

from tplt import tqdm, trange
from tplt.tqdm import LogReader, si, hms, smooth, aggregate, count_reps, map_x, text_width


def screen(text, cols=80, rows=40):
    screen = pyte.Screen(cols, rows)
    pyte.Stream(screen).feed(text.replace('\n', '\r\n'))
    return [line.rstrip() for line in screen.display]


def test_bar(clock, terminal):
    pbar = tqdm(total=10, desc='train', disable=True)
    assert pbar._bar() == 'train:   0%|' + ' ' * 44 + '| 0/10 [00:00<?, ?it/s]'
    clock.t = 5
    pbar.update(5)
    assert pbar._bar() == 'train:  50%|' + '█' * 18 + ' ' * 18 + '| 5/10 [00:05<00:05,  1.00it/s]'


def test_bar_cuts_desc(clock, monkeypatch):
    monkeypatch.setenv('COLUMNS', '60')
    pbar = tqdm(total=70, desc='loss:   0.05 test_accuracy: 98.35%', disable=True)
    clock.t = 1
    pbar.update(35)
    assert pbar._bar() == 'loss:   0…:  50%|█████     | 35/70 [00:01<00:01, 35.00it/s]'


def test_bar_without_total(clock, terminal):
    pbar = tqdm(unit='steps', unit_scale=True, disable=True)
    clock.t = 2
    pbar.update(3000)
    assert pbar._bar() == '3.00ksteps [00:02, 1.50ksteps/s]'


def test_live_frames(capsys, clock, terminal, snapshot):
    pbar = trange(60, desc='train', disable=False, plot_rows=12)
    for step in pbar:
        clock.t += .1
        pbar.log(loss=1 / (1 + step / 10), acc=1 - .5 / (1 + step / 10))
        if step == 30: pbar.write('eval: 0.75')
    snapshot(screen(capsys.readouterr().out))


def test_log_roundtrip(tmp_path, script):
    pbar = tqdm(total=3, log=str(tmp_path / 'run.tsv'), plot_labels=['a', 'a', 'b'], disable=True)
    for step in range(3):
        pbar.log(loss=[step, step + 1, step + 2])
        pbar.update(1)
    pbar.log(label='eval', score=.5)
    pbar.close()
    loaded = tqdm.load(str(tmp_path / 'run.tsv'))
    assert {lbl: xy for lbl, xy in loaded.data['loss'].items()} == {
        'run a#0': ([0, 1, 2], [0, 1, 2]), 'run a#1': ([0, 1, 2], [1, 2, 3]),
        'run b': ([0, 1, 2], [2, 3, 4])}
    assert loaded.data['score'] == {'run eval': ([0], [.5])}
    meta = LogReader(tmp_path / 'run.tsv')
    meta.read()
    assert meta.meta['name'] == 'run' and meta.meta['src'] == ['lr = 0.01']


def test_log_rows(tmp_path):
    path = tmp_path / 'run.tsv'
    path.write_text('# metric 0 loss\n# label 0 a\n0\t0\t1\t0.5\n0\t0\t2\t0.25\t1.5\n')
    assert LogReader(path).read() == [('loss', 'a', 1, .5, None), ('loss', 'a', 2, .25, 1.5)]


def test_log_env(tmp_path, script, monkeypatch):
    monkeypatch.setenv('BS', '128')
    monkeypatch.setenv('NAME', 'a b')
    monkeypatch.delenv('MUON', raising=False)
    tqdm(log=str(tmp_path / 'run.tsv'), log_env=['BS', 'MUON', 'NAME'], disable=True).close()
    reader = LogReader(tmp_path / 'run.tsv')
    reader.read()
    assert reader.meta['env'] == "BS=128 'NAME=a b'"


def test_log_names(tmp_path, script):
    logs = tmp_path / 'logs'
    pbar = tqdm(log=str(logs), disable=True)
    pbar.close()
    assert re.fullmatch(r'train_001-[a-z]+-[a-z]+\.tsv', pbar.log_path.rsplit('/', 1)[1])
    for name in ('train_007-shy-cat.tsv', 'eval_020-big-dog.tsv', 'train_2_030-fat-fox.tsv'):
        (logs / name).touch()
    Path(pbar.log_path).unlink()
    pbar = tqdm(log=str(logs), disable=True)
    pbar.close()
    assert pbar.log_path.rsplit('/', 1)[1].startswith('train_008-')


def test_plot_logs(tmp_path, script):
    names = []
    for n_prev in (2, 2, 2, 1):
        pbar = tqdm(log=str(tmp_path / 'logs'), plot_logs=n_prev, disable=True)
        pbar.log(loss=1.)
        pbar.close()
        names.append(pbar.name)
        if len(names) == 3: assert set(pbar.data['loss']) == set(names)
    assert set(pbar.data['loss']) == set(names[2:])
    pbar = tqdm(plot_logs=str(tmp_path / f'logs/*{names[0]}*'), disable=True)
    assert set(pbar.data['loss']) == {names[0]}


def test_plot_x_seconds(clock, tmp_path, script):
    pbar = tqdm(total=3, log=str(tmp_path / 'run.tsv'), plot_x='seconds', disable=True)
    for step in range(3):
        clock.t += 2
        pbar.log(loss=step, acc=step)
        pbar.update(1)
    pbar.close()
    assert pbar._xy('loss', 'run') == ([2, 4, 6], [0, 1, 2])
    pbar = tqdm.load(str(tmp_path / 'run.tsv'), plot_x='seconds')
    assert pbar._xy('loss', 'run') == ([2, 4, 6], [0, 1, 2])
    pbar = tqdm(plot_x='seconds', disable=True)  # logged seconds win
    pbar.log(loss=1., seconds=10)
    assert pbar._xy('loss', 'now') == ([10], [1.])


def test_smooth():
    assert smooth([1, 2, 3], 0) == [1, 2, 3]
    assert smooth([4, 4, 4], .9) == [4, 4, 4]
    assert [round(v, 3) for v in smooth([0, 1], .5)] == [0, .667]
    assert smooth([math.nan, 1, 2], 0)[1:] == [1, 2] and smooth([math.nan, 4], .9)[1] == 4


def test_aggregate():
    repeats = {'a#0': ([0, 1, 2], [1, 2, 3]), 'a#1': ([0, 1], [3, 4]), 'b': ([0], [5])}
    want = {'a': ([0, 1], [2, 3], [1, 2], [3, 4]), 'b': ([0], [5], None, None)}
    assert aggregate(repeats) == want
    stats = {'a#mean:8': ([0, 1], [1, 2]), 'a#min:8': ([0, 1], [0, 1]), 'a#max:8': ([0, 1], [2, 3])}
    assert aggregate(stats) == {'a': ([0, 1], [1, 2], [0, 1], [2, 3])}
    assert count_reps(['a#0', 'a#1', 'b#mean:8', 'b#min:8']) == 10


def test_helpers():
    assert [si(v) for v in (0, 999, 1234, 999999, 2.5e9)] == ['0', '999', '1.23k', '1.00M', '2.50G']
    assert [hms(t) for t in (5, 65, 3725)] == ['00:05', '01:05', '1:02:05']
    assert map_x([0, 1, 2], [5, 6, 7], [0, 2], [10, 30]) == ([10, 30], [5, 7])
    assert text_width('\033[31mab\033[0m🙂') == 4
