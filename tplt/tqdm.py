import os
import re
import sys
import glob
import math
import html
import time
import shlex
import shutil
import secrets
import sysconfig
import subprocess
import unicodedata
from pathlib import Path
from collections import Counter, defaultdict

from .main import COLORS, ROWS, Plot, grid_lines
ANSI = re.compile(r'\033\[[0-9;?]*[A-Za-z]')
SGR = re.compile(r'\033\[([0-9;]*)m')
SGR_CSS = {'4': 'text-decoration:underline', '31': 'color:#e05561', '32': 'color:#3fb950',
           '33': 'color:#d29922', '34': 'color:#4c8eda',
           '35': 'color:#bc6fd6', '36': 'color:#2aa7b8'}
BRAILLE = re.compile('[\u2801-\u28ff]')
# braille boxed to 1ch (fallback fonts are wider), no wrap: a fixed height across redraws
NB_HTML = ('<style>.tplt-pbar b{display:inline-block;width:1ch;font-weight:inherit}</style>'
           '<pre class="tplt-pbar tex2jax_ignore mathjax_ignore" '
           'style="white-space:pre;overflow-x:auto">')
TAGS = '''bad big bum coy dev dim dry far fat fit fly fun gym hex hip hot icy
    ill key lab lax lit low mad max mid neo new odd oil old pet pop pro
    raw red sad shy sly spy sub tan top toy wet wry zen zoo'''.split()
NAMES = '''air ant ape axe bat bay bee bit boa bot bud bug bus car cat cow cub
    dog eel egg elf elk emu fan fig fog fox gnu hat hen ice imp ivy jet
    kid koi oak orc owl pen pig pot pup ram rat sea sky sun tea ufo van
    yak'''.split()


def trange(n, **kwargs):
    return tqdm(range(n), total=n, **kwargs)


class tqdm:
    def __init__(self, iterable=None, desc='', total=None, unit='it', unit_scale=False, rate=10,
                 smoothing=0.3, ncols=None, disable=None, log=None, log_env=(),
                 plot_x=None, plot_xlabel=None, plot_rows=15, plot_min_cols=40,
                 plot_grid_cols=None, plot_xlog=False, plot_ylog=False, plot_smooth=0,
                 plot_labels=None, plot_logs=None):
        self.iterable = iterable
        self.desc = desc
        if total is None: total = len(iterable) if hasattr(iterable, '__len__') else 0
        self.total = total
        self.unit = unit
        self.unit_scale = unit_scale
        self.rate = rate
        self.ncols = ncols
        self._nb = 'ipykernel' in sys.modules
        self.disable = not (sys.stdout.isatty() or self._nb) if disable is None else disable
        self.plot_x = plot_x
        self.xlabel = plot_xlabel or plot_x or 'iteration'
        self.rows = plot_rows
        self.min_cols = plot_min_cols
        self.grid_cols = plot_grid_cols
        self.xlog = plot_xlog
        self.ylog = plot_ylog
        self.smooth = plot_smooth
        self.labels = plot_labels
        self.plots = None
        self.side = None
        self.data = defaultdict(lambda: defaultdict(lambda: ([], [])))
        self.seconds = defaultdict(lambda: ([], []))
        self._run_of = {}
        self.start = time.perf_counter()
        self.n = 0
        self.calls = -1
        self.skip = 1
        self._ema_dn = EMA(smoothing)
        self._ema_dt = EMA(smoothing)
        self._last_t = self.start
        self._end = None
        self._size = self._term_size()
        self._resized = 0
        self._prev_widths = []
        self._handle = None
        self._plot_lines = None
        self._side_shape = None
        self.name = 'now'
        self._log_f = None
        if log: self._open_log(log, log_env)
        if plot_logs: self._plot_logs(plot_logs)
        self.update(0)

    def _term_size(self):
        cols, rows = (self.ncols or 100, 0) if self._nb else shutil.get_terminal_size()
        return os.terminal_size((min(self.ncols or cols, cols), rows))

    def _open_log(self, path, env_names):
        self._log_f, self.name = open_new(path)
        self.log_path = self._log_f.name
        print(f'logging {self.name} to {self.log_path}')
        self._log_ids = {'metric': {}, 'label': {}}
        script = script_path()
        cwd = script.parent if script.is_file() else None
        cmd = ['git', 'describe', '--always', '--dirty']
        git = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd).stdout.strip()
        files, pkgs = source_files(script)
        xlabel = 'iteration' if self.plot_x else self.xlabel
        env = [f'{k}={os.environ[k]}' for k in env_names if k in os.environ]
        header = [f'# name {self.name}', f'# argv {shlex.join(sys.argv)}',
                  f'# time {time.strftime("%F %T")}', f'# xlabel {xlabel}']
        if env: header.append(f'# env {shlex.join(env)}')
        if git: header.append(f'# git {git}')
        header.append(f'# pkgs {pkgs}')
        if script.is_file(): header += [f'#| {line}' for line in script.read_text().splitlines()]
        for name, lines in files.items():
            header += [f'# file {name}'] + [f'#| {line}' for line in lines]
        self._log_f.write(''.join(f'{line}\n' for line in header))
        self._log_f.flush()

    def _plot_logs(self, logs):  # n: the script's last n runs, else globs of logs
        if isinstance(logs, int):
            assert self._log_f, 'plot_logs=n needs log='
            log = Path(self.log_path)
            numbered = numbered_logs(log.parent, log.name.split(self.name)[0])
            logs = [str(numbered[n]) for n in sorted(numbered) if numbered[n] != log][-logs:]
        if logs: self._merge(self.load(*([logs] if isinstance(logs, str) else logs)))

    def __iter__(self):
        assert self.iterable is not None, 'need an iterable to iterate'
        try:
            for item in self.iterable:
                yield item
                self.update(1)
        finally:
            self.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def set_description(self, desc):
        self.desc = desc

    def log(self, label=None, **metrics):
        samples = []
        for k, v in metrics.items():
            v = v.tolist() if hasattr(v, 'tolist') else v
            if label is not None:
                samples.append((k, label, len(self.data[k][label][1]), v))
                continue
            vals = v if isinstance(v, (list, tuple)) else [v]
            labels = self._run_labels(len(vals))
            samples += [(k, lbl, self.n, val) for lbl, val in zip(labels, vals)]
        seconds = round(time.perf_counter() - self.start, 3)
        for k, lbl, x, v in samples:
            xs, ys = self.data[k][lbl]
            xs.append(x), ys.append(v)
            add_seconds(self.seconds[lbl], x, seconds)
            self._run_of[lbl] = self.name
        if not self._log_f: return
        for k, lbl, x, v in samples:
            metric_id, label_id = self._log_id('metric', k), self._log_id('label', lbl)
            self._log_f.write(f'{metric_id}\t{label_id}\t{x}\t{float(v)!r}\t{seconds}\n')
        self._log_f.flush()

    def _run_labels(self, n):
        labels = [self.name] * self.labels if isinstance(self.labels, int) else self.labels
        if not labels or len(labels) != n:
            return [str(i) for i in range(n)] if n > 1 else [self.name]
        assert not any('#' in lbl for lbl in labels), f'plot_labels must not contain "#": {labels}'
        counts, seen, out = Counter(labels), Counter(), []
        for lbl in labels:
            out.append(f'{lbl}#{seen[lbl]}' if counts[lbl] > 1 else lbl)
            seen[lbl] += 1
        return out

    def _log_id(self, kind, name):
        ids = self._log_ids[kind]
        if name not in ids:
            assert '\n' not in str(name), f'{kind} name must not contain newlines: {name!r}'
            ids[name] = len(ids)
            self._log_f.write(f'# {kind} {ids[name]} {name}\n')
        return ids[name]

    @classmethod
    def load(cls, *paths, **kwargs):
        paths = [match for path in paths for match in sorted(glob.glob(path)) or [path]]
        logs = [LogReader(path) for path in paths]
        rows = [log.read() for log in logs]
        pbar = cls(disable=True, **kwargs)
        if not kwargs.get('plot_x') and not kwargs.get('plot_xlabel'):
            pbar.xlabel = logs[0].meta.get('xlabel', 'iteration')
        for log, log_rows in zip(logs, rows):
            name = log.meta.get('name', Path(log.path).stem)
            single = len({config_of(lbl) for _, lbl, *_ in log_rows}) == 1
            for k, lbl, x, v, seconds in log_rows:
                config = config_of(lbl)
                label = name if single or config == name else f'{name} {config}'
                label += lbl[len(config):]
                xs, ys = pbar.data[k][label]
                xs.append(x), ys.append(v)
                if seconds is not None: add_seconds(pbar.seconds[label], x, seconds)
                pbar._run_of[label] = name
        return pbar

    def _merge(self, other):
        for k, series in other.data.items():
            for lbl, (xs, ys) in series.items():
                self.data[k][lbl][0].extend(xs)
                self.data[k][lbl][1].extend(ys)
        for lbl, (xs, ts) in other.seconds.items():
            self.seconds[lbl][0].extend(xs)
            self.seconds[lbl][1].extend(ts)
        self._run_of.update(other._run_of)

    @property
    def elapsed(self):
        return (self._end or time.perf_counter()) - self.start

    @property
    def speed(self):
        ema_dt, elapsed = self._ema_dt(), self.elapsed
        if ema_dt and self._end is None: return self._ema_dn() / ema_dt
        return self.n / elapsed if elapsed else 0

    def update(self, n=1):
        self.n += n
        self.calls += 1
        now = time.perf_counter()
        if n and now > self._last_t:
            self._ema_dn(n)
            self._ema_dt(now - self._last_t)
            self._last_t = now
        if self.disable or self.calls % self.skip: return
        size = self._term_size()
        if size != self._size: self._size, self._resized = size, now
        if now - self._resized < 0.3: return  # mid-resize: frames would reflow into scrollback
        self._plot_lines = None
        self._redraw()

    def close(self):
        if self._log_f:
            self._log_f.close()
            self._log_f = None
        self._end = self._end or time.perf_counter()
        if self.disable: return
        self._size = self._term_size()
        self._plot_lines = None
        self._redraw()

    def refresh(self):
        if not self.disable: self._redraw()

    def clear(self):
        if self.disable or self._nb or not self._prev_widths: return
        sys.stdout.write(f'\r\033[{self._lines_up()}A\033[J')
        sys.stdout.flush()
        self._prev_widths = []

    def write(self, msg):
        self.clear()
        print(msg)
        self.refresh()

    def show(self):
        self._size = self._term_size()
        if self._nb: nb_display(self._render())
        else: print('\n'.join(self._render()))

    def _redraw(self):
        elapsed = self.elapsed
        if elapsed and self.calls / elapsed > self.rate:
            self.skip = max(int(self.calls / elapsed) // self.rate, 1)
        side_shape = (self._plot_ncols(), len(self.side or []))
        if self._plot_lines is None or side_shape != self._side_shape:
            self._plot_lines, self._side_shape = self._render(), side_shape
        self._draw([self._bar()] + self._with_side(self._plot_lines))

    def _plot_ncols(self):
        side = max(map(text_width, self.side)) + 2 if self.side else 0
        return max(1, self._size.columns - 1 - side)

    def _render(self):
        plotted = {}
        for k in (self.data if self.plots is None else [k for k in self.plots if k in self.data]):
            if k == self.plot_x: continue
            series = {lbl: self._xy(k, lbl) for lbl in self.data[k]}
            series = {lbl: (xs, smooth(ys, self.smooth)) for lbl, (xs, ys) in series.items() if xs}
            series = aggregate(series)
            series = dict(list(series.items())[-len(COLORS):])
            if series and len(next(iter(series.values()))[0]) >= 2: plotted[k] = series
        if not plotted: return []
        n_cols = self._grid_cols(len(plotted))
        n_rows = math.ceil(len(plotted) / n_cols)
        width, height = max(1, self._plot_ncols() // n_cols), len(self.side or [])
        plts = []
        for i, (k, series) in enumerate(plotted.items()):
            side_rows = height // n_rows + (i // n_cols < height % n_rows) if self.side else ROWS
            rows = self.rows or max(side_rows, 5)  # 5: a Plot's frame plus one canvas row
            plt = Plot(width, rows, xlabel=self.xlabel, ylabel=k, xlog=self.xlog, ylog=self.ylog)
            for color, (config, xy) in enumerate(series.items()):
                add_series(plt, *xy, label=config if len(series) > 1 else None, color=color)
            plts.append(plt)
        return grid_lines(*plts, per_row=n_cols)

    def _xy(self, k, lbl):
        xs, ys = self.data[k][lbl]
        if self.plot_x is None: return xs, ys
        axis = self.data.get(self.plot_x, {})
        if self.plot_x == 'seconds' and 'seconds' not in self.data: axis = self.seconds
        run = lbl if lbl in axis else self._run_of.get(lbl)
        return map_x(xs, ys, *axis[run]) if run in axis else ([], [])

    def _grid_cols(self, n):
        if self.grid_cols is not None: return max(1, min(self.grid_cols, n))
        return max(1, min(math.ceil(n ** 0.5), self._plot_ncols() // self.min_cols))

    def _bar(self):
        elapsed, ncols = self.elapsed, self._size.columns
        frac = self.n / self.total if self.total else 0
        n, total = (si(self.n), si(self.total)) if self.unit_scale else (self.n, self.total)
        rate = self.speed
        rate = '?' if not rate else si(rate) if self.unit_scale else f'{rate:5.2f}'
        stats = f'{n}/{total}' if self.total else f'{n}{self.unit or ""}'
        stats += f' [{hms(elapsed)}'
        if self.total: stats += '<' + (hms(elapsed / frac - elapsed) if self.n else '?')
        if self.unit is not None: stats += f', {rate}{self.unit}/s'
        stats += ']'
        room = max(ncols - len(stats) - (20 if self.total else 3), 0)  # 20: bar of 10 + frame
        text = self.desc.removesuffix(': ')
        if len(text) > room: text = text[:room - 1] + '…' if room else ''
        desc = f'{text}: ' if text else ''
        if not self.total: return (desc + stats)[:ncols - 1]
        width = max(ncols - len(desc) - 8 - len(stats), 1)
        full, eighths = divmod(int(8 * width * frac), 8)
        bar = ('█' * full + ('▏▎▍▌▋▊▉'[eighths - 1] if eighths else '')).ljust(width)
        return f'{desc}{100 * frac:3.0f}%|{bar}| {stats}'[:ncols - 1]

    def _with_side(self, lines):
        if not self.side: return lines
        width = max([*map(text_width, lines), self._plot_ncols()])
        height = max(len(lines), len(self.side))
        lines = lines + [''] * (height - len(lines))
        side = self.side + [''] * (height - len(self.side))
        return [line + ' ' * (width - text_width(line)) + '  ' + s for line, s in zip(lines, side)]

    def _draw(self, lines):
        if self._nb:
            self._handle = nb_display(lines, self._handle)
            return
        cols, rows = self._size
        lines = lines[:max(1, rows - 1)]  # cursor-up stops at the top of the screen
        lines = [line.rstrip() for line in lines]  # so that the reflow width is unambiguous
        up = self._lines_up()
        cursor_up = f'\033[{up}A' if up else ''  # \033[0A moves up 1 in many terminals
        frame = '\033[?7l' + '\n'.join(lines) + '\033[?7h'  # ?7l: over-wide lines cut, not wrapped
        sys.stdout.write(f'\033[?2026h\r{cursor_up}\033[J{frame}\n\033[?2026l')  # ?2026: atomic
        sys.stdout.flush()
        self._prev_widths = [min(text_width(line), cols) for line in lines]

    def _lines_up(self):  # after a shrink, wide lines wrap to several rows
        return sum(max(1, -(-w // self._size.columns)) for w in self._prev_widths)


class EMA:
    def __init__(self, alpha=0.3):
        self.alpha = alpha
        self.last = 0
        self.calls = 0

    def __call__(self, x=None):
        beta = 1 - self.alpha
        if x is not None:
            self.last = self.alpha * x + beta * self.last
            self.calls += 1
        return self.last / (1 - beta ** self.calls) if self.calls else 0


def open_new(path):
    if not Path(path).suffix: path = f'{path}/{{script}}_{{alias}}.tsv'
    script = script_path()
    name = script.stem if script.is_file() else 'interactive'
    path = time.strftime(path).replace('{script}', name)
    parent = Path(path).parent
    n = max(numbered_logs(parent, Path(path).name.split('{alias}')[0]), default=0)
    alias = f'{n + 1:03d}-{secrets.choice(TAGS)}-{secrets.choice(NAMES)}'
    path = Path(path.replace('{alias}', alias))
    parent.mkdir(parents=True, exist_ok=True)
    stem, i = path.stem, 0
    while path.exists():
        i += 1
        path = path.with_stem(f'{stem}_{i}')
    return open(path, 'x'), alias if alias in path.name else path.stem


def numbered_logs(parent, prefix):
    logs = {}
    for f in Path(parent).glob(f'{glob.escape(prefix)}*.tsv'):
        number = f.name[len(prefix):].split('-')[0]
        if number.isdigit(): logs[int(number)] = f
    return logs


def script_path():
    return Path(getattr(sys.modules['__main__'], '__file__', '<interactive>'))


def source_files(script):
    dirs = {k: (p, str(Path(p).resolve())) for k, p in sysconfig.get_paths().items()}
    stdlib = dirs['stdlib'] + dirs['platstdlib']  # as given and resolved: resolving modules is slow
    installed = dirs['purelib'] + dirs['platlib']
    here = Path(__file__).parent
    tplt = f'{here}{os.sep}', f'{here.resolve()}{os.sep}'
    mods = {name: os.path.abspath(f) for name, m in list(sys.modules.items())
            if (f := getattr(m, '__file__', None)) and f.endswith('.py')}
    own = [Path(f).resolve() for f in mods.values() if not f.startswith(stdlib + installed + tplt)]
    root = script.parent.resolve()
    files = {}
    for f in dict.fromkeys(own):
        if not f.is_file() or f == script.resolve(): continue
        name = f.relative_to(root) if f.is_relative_to(root) else f
        files[str(name)] = f.read_text(errors='replace').splitlines()
    pkgs = []
    for name, f in sorted(mods.items()):
        if '.' in name or not f.startswith(installed): continue
        version = getattr(sys.modules[name], '__version__', None)
        if isinstance(version, str): pkgs.append(f'{name}=={version}')
    return files, ' '.join(pkgs)


class LogReader:
    def __init__(self, path):
        self.path = path
        self.meta = {}
        self.ids = {'metric': {}, 'label': {}}
        self.end = 0
        self.file = None

    def read(self):
        with open(self.path, 'rb') as f:
            f.seek(self.end)
            data = f.read()
        data = data[:data.rfind(b'\n') + 1]  # a partly written last line is read next time
        self.end += len(data)
        rows = []
        for line in data.decode().split('\n'):
            if line.startswith('#| '):
                if self.file: self.meta['files'][self.file].append(line[3:])
                else: self.meta.setdefault('src', []).append(line[3:])
            elif line.startswith('# file '):
                self.file = line[7:]
                self.meta.setdefault('files', {})[self.file] = []
            elif line.startswith('# '):
                key, _, val = line[2:].partition(' ')
                if key in self.ids:
                    i, _, name = val.partition(' ')
                    self.ids[key][int(i)] = name
                else:
                    self.meta[key] = val
            elif line.strip():
                metric_id, label_id, x, v, *seconds = line.split('\t')
                k, lbl = self.ids['metric'][int(metric_id)], self.ids['label'][int(label_id)]
                rows.append((k, lbl, float(x), float(v), float(seconds[0]) if seconds else None))
        return rows


def config_of(label):
    return label.rpartition('#')[0] if '#' in label else label


def smooth(ys, weight):
    ema = EMA(1 - weight)
    return [ema(y) if y == y else y for y in ys]


def aggregate(series):
    groups = defaultdict(dict)
    for lbl, xy in series.items():
        groups[config_of(lbl)][lbl] = xy
    out = {}
    for config, reps in groups.items():
        stats = {stat_of(lbl)[0]: xy for lbl, xy in reps.items() if stat_of(lbl)}
        if 'mean' in stats:
            n = min(len(ys) for _, ys in stats.values())
            xs, mean = stats['mean']
            lo, hi = (stats[k][1][:n] if k in stats else None for k in ('min', 'max'))
            out[config] = (xs[:n], mean[:n], lo, hi)
            continue
        reps = list(reps.values())
        if len(reps) == 1:
            out[config] = (*reps[0], None, None)
            continue
        n = min(len(xs) for xs, _ in reps)
        xcols = list(zip(*(xs[:n] for xs, _ in reps)))  # x differs between repeats e.g. for time
        ycols = list(zip(*(ys[:n] for _, ys in reps)))
        xs = [sum(c) / len(c) for c in xcols]
        mean = [sum(c) / len(c) for c in ycols]
        out[config] = (xs, mean, [min(c) for c in ycols], [max(c) for c in ycols])
    return out


def stat_of(label):
    stat, _, n = label.rpartition('#')[2].partition(':')
    return (stat, int(n)) if '#' in label and n.isdigit() else None


def count_reps(labels):
    n = 0
    for lbl in labels:
        stat = stat_of(lbl)
        if stat is None: n += 1
        elif stat[0] == 'mean': n += stat[1]
    return n


def add_series(plt, xs, ys, lo, hi, label, color):
    plt.plot(xs, ys, label, color=color)
    if lo is not None: plt.fill_between(xs, lo, hi, color=color)


def add_seconds(series, x, seconds):  # one per x: metrics logged at the same x share it
    xs, ts = series
    if not xs or xs[-1] != x: xs.append(x), ts.append(seconds)


def map_x(xs, ys, axis_xs, axis_vals):
    lookup = dict(zip(axis_xs, axis_vals))
    pts = [(lookup[x], y) for x, y in zip(xs, ys) if x in lookup]
    return [x for x, _ in pts], [y for _, y in pts]


def si(x):
    if not x: return '0'
    g = round(math.log(x, 1000), 6)
    gi = max(int(g), 0)
    decimals = int(3 - 3 * math.fmod(g, 1))
    v = f'{x / 1000 ** gi:.{decimals}f}'[:4].rstrip('.')
    suffix = ' kMGTPEZY'
    if v == '1000': return f'{x / 1000 ** (gi + 1):.3f}'[:4].rstrip('.') + suffix[gi + 1]
    return v + suffix[gi].strip()


def hms(t):
    m, s = divmod(int(t), 60)
    h, m = divmod(m, 60)
    return f'{h}:{m:02d}:{s:02d}' if h else f'{m:02d}:{s:02d}'


def text_width(line):
    return sum(1 + (unicodedata.east_asian_width(c) in 'WF') for c in ANSI.sub('', line))


def nb_display(lines, handle=None):
    from IPython.display import display
    text = '\n'.join(line.rstrip() for line in lines)
    out, n_open = [], 0
    for i, part in enumerate(SGR.split(text)):
        if i % 2 == 0:
            out.append(BRAILLE.sub(r'<b>\g<0></b>', html.escape(part)))
        elif part in ('', '0'):
            out.append('</span>' * n_open)
            n_open = 0
        else:
            out.append(f'<span style="{SGR_CSS.get(part, "")}">')
            n_open += 1
    data = {'text/plain': text, 'text/html': NB_HTML + ''.join(out) + '</span>' * n_open + '</pre>'}
    handle = handle or display(data, raw=True, display_id=True)
    handle.update(data, raw=True)
    return handle
