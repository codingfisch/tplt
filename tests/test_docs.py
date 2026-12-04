import re
import pytest
from pathlib import Path
ROOT = Path(__file__).parents[1]


def test_readme(capsys, monkeypatch, tmp_path, snapshot):
    np = pytest.importorskip('numpy')
    np.random.seed(0)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr('secrets.choice', lambda seq: seq[0])  # the run name of a logged run
    namespace = {}
    for block in re.findall(r'```python\n(.*?)```', (ROOT / 'README.md').read_text(), re.S):
        if not block.startswith('...'):  # skip elided snippets
            exec(block, namespace)
    snapshot(capsys.readouterr().out.splitlines())
