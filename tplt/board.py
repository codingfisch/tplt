import os
import re
import sys
import tty
import json
import glob
import math
import shlex
import select
import shutil
import termios
import difflib
import tokenize
import subprocess
from pathlib import Path
from collections import defaultdict

from .main import COLORS, Plot, grid_lines
from .tqdm import LogReader, add_seconds, map_x, config_of, count_reps, smooth, aggregate, add_series
DEL, ADD = 1, 2
RUN_COLORS = [0, 3, 6, 5, 4, 2, 1]
SCRIPT, X, Y, TABLE = range(4)
TOPS = [3, 10, None]
SCALES = ['lin', 'log y', 'log x', 'log xy']
SMOOTHS = [0, .6, .9, .99]
HELP = {SCRIPT: [('←→', 'script')],
        Y: [('←→', 'move'), ('enter', 'solo'), ('space', 'add')],
        X: [('←→', 'x axis')],
        TABLE: [('↑↓', 'run'), ('←→', 'sort'), ('r', 'reverse'), ('enter', 'pin'),
                ('space', 'plot')]}
SCREEN = '\033[?1049h\033[?25l\033[?7l'  # alt screen, hidden cursor, no line wrap
NO_SCREEN = '\033[?7h\033[?25h\033[?1049l'
LOGS = {}
KEYS = {'\x1b[A': 'up', '\x1b[B': 'down', '\x1b[C': 'right', '\x1b[D': 'left',
        '\x1bOA': 'up', '\x1bOB': 'down', '\x1bOC': 'right', '\x1bOD': 'left',
        '\x1b[1;2A': '+', '\x1b[1;2B': '-', '\x1b[1;2C': '>', '\x1b[1;2D': '<',  # shift+arrows
        '\n': 'enter', '\r': 'enter', ' ': 'add', 'q': 'quit', '=': '+', ',': '<', '.': '>',
        'h': 'left', 'j': 'down', 'k': 'up', 'l': 'right'}


def main():
    patterns = sys.argv[1:] or ['logs']
    scripts = load_scripts(patterns)
    assert scripts, f'no logs found in {patterns}'
    pat = Path(patterns[0])
    viewer = Viewer(scripts, (pat if pat.is_dir() else pat.parent) / '.tplt_board.json')
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print('\n'.join(viewer.render(*shutil.get_terminal_size())))
        return
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    sys.stdout.write(SCREEN)
    try:
        tty.setcbreak(fd)
        size, dirty = None, True
        while True:
            if (new_size := shutil.get_terminal_size()) != size:
                size, dirty = new_size, True
            if dirty:
                frame = '\n'.join(line + '\033[K' for line in viewer.render(*size))
                sys.stdout.write(f'\033[?2026h\033[H{frame}\033[J\033[?2026l')
                sys.stdout.flush()
            keys = [viewer.key(key) for key in read_keys(fd, 0.2)]
            if 'quit' in keys: break
            if 'd' in keys: page(fd, old, viewer.full_diff())
            dirty = bool(keys)
            if scripts := load_scripts(patterns):
                viewer.reload(scripts)
                dirty = True
    except KeyboardInterrupt:
        pass
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        sys.stdout.write(NO_SCREEN)
        sys.stdout.flush()


def load_scripts(patterns):
    paths = [path for pat in patterns
             for path in sorted(glob.glob(f'{pat}/*.tsv' if Path(pat).is_dir() else pat))]
    removed = LOGS.keys() - set(paths)
    for path in removed:
        del LOGS[path]
    changed, logs = bool(removed), []
    for path in paths:
        try:
            st = os.stat(path)
        except FileNotFoundError:
            continue
        stamp = st.st_mtime_ns, st.st_size
        old, log = LOGS.get(path, (None, None))
        if stamp != old:
            if log is None or stamp[1] < log.end: log = Log(path)
            try:
                log.update()
            except (ValueError, KeyError, OSError):  # no tplt log, or removed since the stat
                log = None
            LOGS[path] = stamp, log
            changed = True
        if log is not None: logs.append(log)
    if not changed: return None
    scripts = defaultdict(list)
    for log in logs:
        scripts[log.script] += log.runs
    for runs in scripts.values():
        runs.sort(key=lambda r: r.name, reverse=True)
    return dict(scripts)


class Log(LogReader):
    def __init__(self, path):
        super().__init__(path)
        self.series = defaultdict(lambda: defaultdict(lambda: ([], [])))

    def update(self):
        for k, lbl, x, v, seconds in self.read():
            xs, ys = self.series[k][lbl]
            xs.append(x), ys.append(v)
            if seconds is not None: add_seconds(self.series['seconds'][lbl], x, seconds)
        name = self.meta.get('name', Path(self.path).stem)
        argv = shlex.split(self.meta.get('argv', ''))
        self.script = Path(argv[0]).stem if argv else Path(self.path).stem.removesuffix(f'_{name}')
        self.runs = split_configs(name, self.meta, self.series)


def split_configs(name, meta, series):
    configs = list(dict.fromkeys(config_of(lbl) for s in series.values() for lbl in s))
    configs = [c for c in configs if c != name] or [name]
    runs = []
    for config in configs:
        run_series, n_reps = {}, 0
        for k, s in series.items():
            reps = {lbl: xy for lbl, xy in s.items() if config_of(lbl) == config}
            n_reps = max(n_reps, count_reps(list(reps)))
            if not reps and name in s: reps = {name: s[name]}  # logged once per log: shared
            if reps: run_series[k] = reps
        run_name = name if len(configs) == 1 else f'{name} {config}'
        runs.append(Run(run_name, meta, None if config == name else config, n_reps, run_series))
    return runs


class Run:
    def __init__(self, name, meta, config, n_reps, series):
        self.name = name
        self.meta = meta
        self.config = config
        self.n_reps = n_reps
        self.series = series
        self.finals = {}  # cached: a Run is rebuilt when its log changes

    def xy(self, k, x, weight):
        reps = self.series[k]
        if x != 'iteration':
            axis = self.series[x]
            shared = next(iter(axis.values()))
            reps = {lbl: map_x(*xy, *axis.get(lbl, shared)) for lbl, xy in reps.items()}
        reps = {lbl: (xs, smooth(ys, weight)) for lbl, (xs, ys) in reps.items()}
        return next(iter(aggregate(reps).values()))

    def final(self, k):
        if k not in self.finals:
            reps = self.series.get(k, {})
            n = min((len(ys) for _, ys in reps.values()), default=0)
            last = {lbl: (xs[n - 1:n], ys[n - 1:n]) for lbl, (xs, ys) in reps.items()}
            self.finals[k] = next(iter(aggregate(last).values()))[1][0] if n else None
        return self.finals[k]

    def code_files(self):
        head = [f'# {k} {self.meta[k]}' for k in ('argv', 'env', 'git') if k in self.meta]
        if self.config: head.append(f'# config {self.config}')
        files = {'': head + code_lines('\n'.join(self.meta.get('src', [])))}
        if 'pkgs' in self.meta: files['packages'] = self.meta['pkgs'].split()
        for name, src in self.meta.get('files', {}).items():
            files[name] = code_lines('\n'.join(src), name.endswith('.py'))
        return files


class Viewer:
    def __init__(self, scripts, state):
        self.scripts = scripts
        self.state = state
        self.saved = json.loads(state.read_text()) if state.exists() else {}
        self.row = TABLE
        self.top = 1
        self.sel = {Y: None, X: 'iteration'}
        self.help, self.typing, self.query = False, False, ''
        self.set_script(next(iter(scripts)))

    def set_script(self, script):
        saved = self.saved.get(script, {})
        self.sel[SCRIPT] = script
        self.cursor = None
        self.pinned = None
        self.added = []
        self.shown = set(saved.get('shown', ()))
        self.sort = saved.get('sort', ['run', True])
        self.scale = saved.get('scale', 0)
        self.smooth = saved.get('smooth', 0)
        self.window = 0, 1

    def reload(self, scripts):
        self.scripts = scripts
        if self.sel[SCRIPT] not in scripts: self.set_script(next(iter(scripts)))

    def save(self):
        state = {'shown': sorted(self.shown), 'sort': self.sort, 'scale': self.scale,
                 'smooth': self.smooth}
        self.saved[self.sel[SCRIPT]] = state
        self.state.write_text(json.dumps(self.saved))

    @property
    def runs(self):
        runs = self.scripts[self.sel[SCRIPT]]
        found = [r for r in runs
                 if self.query in f'{r.name} {r.meta.get("argv", "")} {r.meta.get("env", "")}']
        return found or runs

    @property
    def metrics(self):
        return list(dict.fromkeys(k for r in self.runs for k in r.series))

    @property
    def plotted(self):
        return self.shown & set(self.metrics) or set(self.metrics)

    @property
    def columns(self):
        return ['run'] + [k for k in self.metrics if k in self.plotted]

    def render(self, cols, rows):
        if self.typing or self.query:
            hints = [f'/{self.query}' + ('\033[7m \033[0m' if self.typing else '')]
        elif self.help:
            keys = HELP[self.row] + [('t', 'top'), ('a', 'log'), ('s', 'smooth'), ('⇧arrows', 'zoom')]
            if self.window != (0, 1): keys.append(('0', 'unzoom'))
            hints = hint_lines(keys + [('/', 'filter'), ('d', 'diff'), ('q', 'quit')], cols)
        else:
            hints = hint_lines([('?', 'keys')], cols)
        rows -= len(hints)
        lines = []
        for row, label in [(SCRIPT, 'script'), (X, 'x'), (Y, 'y')]:
            items, cursor = self.items(row), self.index(row)
            on = {i for i, k in enumerate(items) if k in self.plotted} if row == Y else {cursor}
            lines.append(tab_row(f'{label:6}', items, cursor, on, '\033[1m', self.row == row, cols))
        table, cur, pair, sel = self.view()
        n_max = min(TOPS[self.top] or len(table), rows - len(lines) - 2)  # header, runs line
        lines += self.table_lines(table, sel, cur, cols, max(1, n_max))
        if len(pair) == 2: lines += diff_lines(*pair, max(1, rows // 5), cols)
        lines += self.plot_lines(sel, cols, rows - len(lines))
        lines += [''] * (rows - len(lines))
        return lines[:rows] + hints

    def items(self, row):
        if row == SCRIPT: return list(self.scripts)
        return self.metrics if row == Y else ['iteration'] + self.metrics

    def index(self, row):
        items = self.items(row)
        return items.index(self.sel[row]) if self.sel[row] in items else 0

    def view(self):
        table = self.table()
        names = [r.name for r, _ in table]
        cur = names.index(self.cursor) if self.cursor in names else 0
        i1 = min(int(cur == 0), len(names) - 1)  # unpinned: the top run, the second if run 2
        if self.pinned in names: i1 = names.index(self.pinned)
        pair = list(dict.fromkeys([i1, cur]))
        added = dict.fromkeys(names.index(n) for n in self.added if n in names)
        added = [i for i in added if i not in pair]
        slots = [0, 1][:len(pair)] + list(range(2, len(RUN_COLORS)))
        plotted = [(table[i][0], slot) for i, slot in zip(pair + added, slots)]
        return table, cur, [table[i][0] for i in pair], plotted

    def table(self):
        ks = self.columns[1:]
        rows = [(r, [r.final(k) for k in ks]) for r in self.runs]
        key, desc = self.sort
        if key not in ks: return rows if desc else rows[::-1]
        i = ks.index(key)
        have = sorted([t for t in rows if t[1][i] is not None], key=lambda t: t[1][i], reverse=desc)
        return have + [t for t in rows if t[1][i] is None]

    def table_lines(self, table, sel, cur, cols, n_max):
        arrow = '▼' if self.sort[1] else '▲'
        head = [c + arrow if c == self.sort[0] else c for c in self.columns]
        cells = [head]
        for r, vals in table:
            name = r.name + (f' ×{r.n_reps}' if r.n_reps > 1 else '')
            cells.append([name] + [fmt_cell(v) if v is not None else '-' for v in vals])
        widths = [max(len(row[i]) for row in cells) for i in range(len(head))]
        texts = []
        for row in cells:
            padded = [row[0].ljust(widths[0])] + [c.rjust(w) for c, w in zip(row[1:], widths[1:])]
            texts.append(' '.join(padded)[:cols - 2])
        slots = {r.name: slot for r, slot in sel}
        start = max(0, min(cur - n_max // 2, len(table) - n_max))
        end = min(start + n_max, len(table))
        lines = [f'\033[1m  {texts[0]}\033[0m']
        for i in range(start, end):
            mark, style = ' ', ''
            if (slot := slots.get(table[i][0].name)) is not None:
                mark, style = str(slot + 1), f'\033[1m{COLORS[RUN_COLORS[slot]]}'
            if i == cur: style += '\033[7m' if self.row == TABLE else '\033[4m'
            lines.append(f'{mark} {style}{texts[i + 1]}\033[0m')
        if len(table) > n_max:
            lines.append(f'\033[2m  runs {start + 1}-{end} of {len(table)}\033[0m')
        return lines

    def plot_lines(self, sel, cols, rows):
        x = self.items(X)[self.index(X)]
        missing = [r.name for r, _ in sel if x != 'iteration' and x not in r.series]
        note = [f'\033[2mno {x} in {", ".join(missing)}\033[0m'] if missing else []
        shown = [(r, RUN_COLORS[slot]) for r, slot in sel if r.name not in missing]
        scale = SCALES[self.scale]
        xy = {}
        for k in self.metrics:
            if k not in self.plotted or k == x: continue
            runs = [(r, color, r.xy(k, x, SMOOTHS[self.smooth])) for r, color in shown
                    if k in r.series]
            if runs: xy[k] = runs
        bounds = x_window(xy, self.window, 'x' in scale) if self.window != (0, 1) else None
        drawn = {}
        for k, runs in xy.items():
            if bounds: runs = [(r, color, cut(series, *bounds)) for r, color, series in runs]
            runs = [(r, color, series) for r, color, series in runs if len(series[0]) >= 2]
            if runs: drawn[k] = runs
        rows -= len(note)
        if not drawn or rows < 8: return note
        n_cols = max(1, min(math.ceil(len(drawn) ** .5), cols // 40))
        height = max(8, rows // math.ceil(len(drawn) / n_cols))
        xlabel = [x] if scale == 'lin' else [x, scale]
        if self.smooth: xlabel.append(f'smooth {SMOOTHS[self.smooth]}')
        if self.window != (0, 1): xlabel.append(f'{self.window[0]:.0%}–{self.window[1]:.0%}')
        plts = []
        for k, runs in drawn.items():
            plt = Plot(cols // n_cols, height, xlabel=' · '.join(xlabel), ylabel=k,
                       xlog='x' in scale, ylog='y' in scale)
            for r, color, series in runs:
                add_series(plt, *series, label=r.name, color=color)
            plts.append(plt)
        return note + grid_lines(*plts, per_row=n_cols)[:rows]

    def key(self, raw):
        if self.typing: return self.type_query(raw)
        key = KEYS.get(raw, raw)
        step = 1 if key in ('down', 'right') else -1
        if key == '/':
            self.typing, self.query = True, ''
        elif key == '?':
            self.help = not self.help
        elif key == 't':
            self.top = (self.top + 1) % len(TOPS)
        elif key == 'a':
            self.scale = (self.scale + 1) % len(SCALES)
            self.save()
        elif key == 's':
            self.smooth = (self.smooth + 1) % len(SMOOTHS)
            self.save()
        elif key in ('+', '-', '<', '>'):
            w0, w1 = self.window
            width = min(1, (w1 - w0) * {'+': .8, '-': 1.25}.get(key, 1))
            center = (w0 + w1) / 2 + (w1 - w0) * {'<': -.1, '>': .1}.get(key, 0)
            w0 = min(max(0, center - width / 2), 1 - width)
            self.window = w0, w0 + width
        elif key == '0':
            self.window = 0, 1
        elif self.row == TABLE:
            self.table_key(key, step)
        elif key in ('up', 'down'):
            self.row = max(SCRIPT, self.row + step)
        elif key in ('left', 'right') and (items := self.items(self.row)):
            i = (self.index(self.row) + step) % len(items)
            if self.row == SCRIPT:
                if items[i] != self.sel[SCRIPT]: self.set_script(items[i])
            else:
                self.sel[self.row] = items[i]
                if self.row == X: self.window = 0, 1
        elif key in ('enter', 'add') and self.row == Y and (items := self.items(Y)):
            k = items[self.index(Y)]
            if key == 'add': self.shown = self.plotted ^ {k}
            else: self.shown = set() if self.plotted == {k} else {k}
            self.save()
        return key

    def type_query(self, raw):
        if raw == '\x1b': self.typing, self.query = False, ''
        elif raw in ('\r', '\n'): self.typing = False
        elif raw == '\x7f': self.query = self.query[:-1]
        elif raw.isprintable(): self.query += raw

    def table_key(self, key, step):
        table, cur, _, _ = self.view()
        names = [r.name for r, _ in table]
        if key in ('up', 'down'):
            if 0 <= cur + step < len(names):
                self.cursor = None if cur + step == 0 else names[cur + step]
            elif step < 0:
                self.row = Y
        elif key in ('left', 'right'):
            cols = self.columns
            i = cols.index(self.sort[0]) if self.sort[0] in cols else 0
            self.sort = [cols[(i + step) % len(cols)], self.sort[1]]
            self.save()
        elif key == 'r':
            self.sort = [self.sort[0], not self.sort[1]]
            self.save()
        elif key == 'enter':
            self.pinned = None if self.pinned == names[cur] else names[cur]
        elif key == 'add':
            if names[cur] in self.added: self.added.remove(names[cur])
            else: self.added.append(names[cur])

    def full_diff(self):
        _, _, pair, _ = self.view()
        lines = [f'\033[1m{" → ".join(r.name for r in pair)}\033[0m']
        if len(pair) == 2: return lines + diff_lines(*pair, sys.maxsize, sys.maxsize)
        for name, code in pair[0].code_files().items():
            if name: lines.append(f'\033[1m{name}\033[0m')
            lines += code
        return lines


def tab_row(label, items, cursor, on, style, focused, width):
    cells = [f' {item} ' for item in items]
    width -= len(label) + 3  # label, space and ‹ ›
    start = 0
    while start < cursor and sum(map(len, cells[start:cursor + 1])) > width:
        start += 1
    out, used, end = '', 0, start
    while end < len(cells) and used + len(cells[end]) <= width:
        item_style = style if end in on else '\033[2m'
        if end == cursor: item_style += '\033[7m' if focused else '\033[4m'
        out += f'{item_style}{cells[end]}\033[0m'
        used += len(cells[end])
        end += 1
    head = f'\033[1m{label}\033[0m' if focused else f'\033[2m{label}\033[0m'
    return f'{head} {"‹" if start else " "}{out}{"›" if end < len(cells) else ""}'


def fmt_cell(v):
    v = float(f'{v:.4g}')  # round first, so 999999 -> 1M, not 1000k
    for div, unit in ((1e9, 'G'), (1e6, 'M'), (1e3, 'k')):
        if abs(v) >= div: return f'{v / div:.4g}{unit}'
    return f'{v:.4g}'


def x_window(xy, window, xlog):
    xs = [x for runs in xy.values() for _, _, (rxs, *_) in runs for x in rxs if x > 0 or not xlog]
    if not xs: return None
    lo, hi = (math.log10(v) if xlog else v for v in (min(xs), max(xs)))
    a, b = (lo + w * (hi - lo) for w in window)
    return (10 ** a, 10 ** b) if xlog else (a, b)


def cut(series, a, b):
    keep = [i for i, x in enumerate(series[0]) if a <= x <= b]
    return tuple(None if s is None else [s[i] for i in keep] for s in series)


def hint_lines(keys, cols):
    rows = [[]]
    for k, desc in keys:
        width = sum(len(a) + len(b) + 3 for a, b in rows[-1]) + len(k) + len(desc) + 1
        if rows[-1] and width >= cols: rows.append([])
        rows[-1].append((k, desc))
    return ['  '.join(f'\033[0;1m{k}\033[0;2m {desc}' for k, desc in row) + '\033[0m' for row in rows]


def diff_lines(old, new, n_max, width):
    a, b = old.code_files(), new.code_files()
    lines = []
    for name in dict.fromkeys([*a, *b]):
        if name in a and name in b:
            ops = difflib.SequenceMatcher(None, a[name], b[name]).get_opcodes()
            changes = [(a[name][i1:i2], b[name][j1:j2])
                       for op, i1, i2, j1, j2 in ops if op != 'equal']
            if changes and name: lines.append(f'\033[1m{name}\033[0m')
            for olds, news in changes:
                for sign, color, side, other in (('-', COLORS[DEL], olds, news), ('+', COLORS[ADD], news, olds)):
                    for line, pair in zip(side, other + [''] * len(side)):
                        lines.append(f'{color}{(sign + clip(line, pair, width))[:width]}\033[0m')
        else:
            lines.append(f'\033[1m{name}\033[0m\033[2m only in run {1 if name in a else 2}\033[0m')
    if not lines: return ['\033[2m(same code)\033[0m']
    if len(lines) > n_max:
        more = len(lines) - n_max + 1
        lines = lines[:n_max - 1] + [f'\033[2m… +{more} more lines\033[0m']
    return lines


def code_lines(src, python=True):
    src = strip_comments(src) if python else src
    return [line.rstrip() for line in src.splitlines() if line.strip()]


def clip(line, other, width):
    start = len(os.path.commonprefix([line, other])) - width // 2
    return '…' + line[start:] if len(line) >= width and start > 0 else line


def strip_comments(src):
    try:
        tokens = tokenize.generate_tokens(iter(src.splitlines(keepends=True)).__next__)
        return tokenize.untokenize(t for t in tokens if t.type != tokenize.COMMENT)
    except (tokenize.TokenError, SyntaxError):
        return src


def read_keys(fd, timeout):
    if not select.select([fd], [], [], timeout)[0]: return []
    s = os.read(fd, 64).decode(errors='ignore')
    return re.findall(r'\x1b\[1;2.|\x1b[\[O].|.', s, re.S)


def page(fd, old, lines):
    termios.tcsetattr(fd, termios.TCSADRAIN, old)
    sys.stdout.write(NO_SCREEN)
    sys.stdout.flush()
    subprocess.run(['less', '-R'], input='\n'.join(lines), text=True)
    sys.stdout.write(SCREEN)
    tty.setcbreak(fd)


if __name__ == '__main__':
    main()
