import os
import sys
import time
import pytest
import importlib
from pathlib import Path
REFS = Path(__file__).parent / 'refs'
tq = importlib.import_module('tplt.tqdm')


class Clock:
    strftime = staticmethod(time.strftime)

    def __init__(self):
        self.t = 0.

    def perf_counter(self):
        return self.t


@pytest.fixture
def snapshot(request):  # UPDATE_REFS=1 pytest rewrites the references
    module = request.module.__name__.removeprefix('test_')
    name = request.node.name.removeprefix('test_').replace('[', '-').rstrip(']')
    path = REFS / module / f'{name}.txt'

    def check(lines):
        text = '\n'.join(lines) + '\n'
        if os.environ.get('UPDATE_REFS'):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
        assert text == path.read_text(encoding='utf-8')
    return check


@pytest.fixture
def clock(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(tq, 'time', clock)
    return clock


@pytest.fixture
def terminal(monkeypatch):
    monkeypatch.setenv('COLUMNS', '80')
    monkeypatch.setenv('LINES', '40')


@pytest.fixture
def script(tmp_path, monkeypatch):  # what logs record as the running script
    path = tmp_path / 'train.py'
    path.write_text('lr = 0.01\n')
    monkeypatch.setattr(tq, 'script_path', lambda: path)
    monkeypatch.setattr(sys, 'argv', [str(path)])
    return path
