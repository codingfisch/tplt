import math
import pytest
import random

import tplt
from tplt.main import grid_lines, nice_ticks, fmt

X = [i / 10 for i in range(100)]
SIN = [math.sin(v) for v in X]
COS = [math.cos(v) for v in X]
rng = random.Random(0)
A = [rng.gauss(0, 1) for _ in range(500)]
B = [a + rng.gauss(0, .5) for a in A]


def test_plot(snapshot):
    snapshot(tplt.plot(X, SIN, title='sin', xlabel='x', ylabel='y').render())


def test_scatter(snapshot):
    snapshot(tplt.scatter(A, B, title='scatter').render())


def test_hist(snapshot):
    snapshot(tplt.hist(A, bins=30, title='hist').render())


def test_legend(snapshot):
    snapshot(tplt.plots([X, X], [SIN, COS], labels=['sin', 'cos']).render())


def test_hists(snapshot):
    snapshot(tplt.hists([A, B], labels=['a', 'b']).render())


def test_fill_between(snapshot):
    plt = tplt.Plot()
    plt.plot(X, SIN, label='mean')
    plt.fill_between(X, [y - .3 for y in SIN], [y + .3 for y in SIN], label='band')
    snapshot(plt.render())


def test_log_axes(snapshot):
    x = [1 + i for i in range(100)]
    snapshot(tplt.plot(x, [v ** 3 for v in x], xlog=True, ylog=True).render())


def test_bounds(snapshot):
    snapshot(tplt.plot(X, SIN, xmin=2, xmax=8, ymin=-.5, ymax=.5).render())


def test_nan_and_constant(snapshot):
    gap = [float('nan') if 30 < i < 60 else y for i, y in enumerate(SIN)]
    snapshot(tplt.plots([X, X], [gap, [.5] * len(X)], cols=40, rows=10).render())


def test_single_point(snapshot):
    snapshot(tplt.scatter([1], [1], cols=30, rows=8).render())


def test_grid(snapshot):
    plts = [tplt.plot(X, SIN), tplt.plot(X, COS), tplt.hist(A, cols=30, rows=12)]
    snapshot(grid_lines(*plts, per_row=2, cols=40, rows=10))


def test_grid_autofit(monkeypatch):
    import os
    monkeypatch.setattr('shutil.get_terminal_size', lambda: os.terminal_size((80, 24)))
    lines = grid_lines(tplt.plot(X, SIN), tplt.plot(X, COS))
    assert len(lines[0]) == 80
    monkeypatch.setattr('shutil.get_terminal_size', lambda: os.terminal_size((200, 24)))
    lines = grid_lines(tplt.plot(X, SIN), tplt.plot(X, COS))
    assert len(lines[0]) == 120


def test_numpy_matches_lists():
    np = pytest.importorskip('numpy')
    want = tplt.plot(X, SIN).render()
    assert tplt.plot(np.array(X), np.array(SIN)).render() == want
    assert tplt.hist(np.array(A)).render() == tplt.hist(A).render()


def test_torch_matches_lists():
    torch = pytest.importorskip('torch')
    x, y = torch.tensor(X, dtype=torch.float64), torch.tensor(SIN, dtype=torch.float64)
    assert tplt.plot(x, y).render() == tplt.plot(X, SIN).render()
    assert tplt.plot([v for v in x], [v for v in y]).render() == tplt.plot(X, SIN).render()


def test_errors():
    with pytest.raises(ValueError):
        tplt.plot([1, 2], [1])
    with pytest.raises(ValueError):
        tplt.plot([], [])
    with pytest.raises(ValueError):
        tplt.hist([1, 2], ylog=True)


def test_nice_ticks():
    assert nice_ticks(0, 1) == pytest.approx([0, .2, .4, .6, .8, 1])
    assert nice_ticks(-3, 7) == [-2, 0, 2, 4, 6]
    assert nice_ticks(.05, .96) == pytest.approx([.2, .4, .6, .8])
    assert nice_ticks(5, 5) == [5]
    assert nice_ticks(-1.7, 0, log=True) == [-1, 0]
    ticks = nice_ticks(math.log10(55), 2, log=True)
    assert [round(10 ** v) for v in ticks] == [60, 70, 80, 90, 100]


def test_fmt():
    assert [fmt(v) for v in (3., -2, .5, 1 / 3, 1e7)] == ['3', '-2', '0.5', '0.3333', '1e+07']
