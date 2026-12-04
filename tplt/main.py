import math
import shutil

from .utils import draw_scatter, draw_plot, draw_hist, draw_fill
DRAW_FUNCS = {'scatter': draw_scatter, 'plot': draw_plot, 'hist': draw_hist, 'fill': draw_fill}
COLORS = ['\033[39m'] + [f'\033[3{i}m' for i in range(1, 7)]
COLS, ROWS = 60, 15
BINS = 20


def grid(*plts, per_row=None, cols=None, rows=None):
    print('\n'.join(grid_lines(*plts, per_row=per_row, cols=cols, rows=rows)))


def grid_lines(*plts, per_row=None, cols=None, rows=None):
    n = len(plts)
    if per_row is None: per_row = math.ceil(n ** .5)
    if cols is None and per_row: cols = max(20, min(COLS, shutil.get_terminal_size().columns // per_row))
    rendered = [(plt.cols or cols or COLS, plt.render(cols, rows)) for plt in plts]
    out = []
    for i in range(0, n, per_row or 1):
        row_plts = rendered[i:i + per_row]
        height = max((len(lines) for _, lines in row_plts), default=0)
        padded = [lines + [' ' * w] * (height - len(lines)) for w, lines in row_plts]
        out += [''.join(line) for line in zip(*padded)]
    return out


def scatter(x, y, label=None, **kwargs):
    return scatters([x], [y], [label], **kwargs)


def scatters(xs, ys, labels=None, **kwargs):
    plt = Plot(**kwargs)
    for x, y, label in zip(xs, ys, labels or [None] * len(xs), strict=True):
        plt.scatter(x, y, label)
    return plt


def plot(x, y, label=None, **kwargs):
    return plots([x], [y], [label], **kwargs)


def plots(xs, ys, labels=None, **kwargs):
    plt = Plot(**kwargs)
    for x, y, label in zip(xs, ys, labels or [None] * len(xs), strict=True):
        plt.plot(x, y, label)
    return plt


def hist(x, bins=BINS, label=None, **kwargs):
    return hists([x], bins, [label], **kwargs)


def hists(xs, bins=BINS, labels=None, **kwargs):
    plt = Plot(**kwargs)
    for x, label in zip(xs, labels or [None] * len(xs), strict=True):
        plt.hist(x, bins, label)
    return plt


class Plot:
    def __init__(self, cols=None, rows=None, title=None, xlabel=None, ylabel=None,
                 xmin=None, xmax=None, ymin=None, ymax=None, pad=0, xlog=False, ylog=False):
        self.cols = cols
        self.rows = rows
        self.title = title
        self.xlabel = xlabel
        self.ylabel = ylabel
        self.xbounds = log_bounds(xmin, xmax) if xlog else (xmin, xmax)
        self.ybounds = log_bounds(ymin, ymax) if ylog else (ymin, ymax)
        self.pad = pad
        self.xlog = xlog
        self.ylog = ylog
        self.data = []

    def show(self):
        print('\n'.join(self.render()))

    def scatter(self, x, y, label=None, color=None):
        self._add('scatter', x, [y], label, color)

    def plot(self, x, y, label=None, color=None):
        self._add('plot', x, [y], label, color)

    def fill_between(self, x, y1, y2, label=None, color=None):
        if color is None: color = self.data[-1][-1] if self.data else 0
        self._add('fill', x, [y1, y2], label, color)

    def _add(self, kind, x, ys, label, color):
        for y in ys:
            if len(y) != len(x): raise ValueError(f'x and y length mismatch ({len(x)} != {len(y)})')
        if len(x) == 0: raise ValueError('x and y must not be empty')
        x, ys = to_list(x), [to_list(y) for y in ys]
        if self.xlog: x = log_transform(x)
        if self.ylog: ys = [log_transform(y) for y in ys]
        if color is None: color = len(self.data)
        self.data.append((kind, x, ys, label, color))

    def hist(self, x, bins=BINS, label=None, color=None):
        if len(x) == 0: raise ValueError('x must not be empty')
        if self.ylog: raise ValueError('hist counts need a linear y-axis')
        x = to_list(x)
        if self.xlog: x = log_transform(x)
        lo, hi = data_range(x, *self.xbounds)
        counts = [0] * bins
        for v in x:
            if not lo <= v <= hi: continue  # also skips NaN
            counts[min(int((v - lo) / (hi - lo) * bins), bins - 1)] += 1
        edges = [lo + i * (hi - lo) / bins for i in range(bins + 1)]
        if color is None: color = len(self.data)
        self.data.append(('hist', edges, [counts], label, color))

    def render(self, cols=None, rows=None):
        assert self.data, 'No data in Plot. At least one call to scatter or plot or hist needed!'
        cols, rows = self.cols or cols or COLS, self.rows or rows or ROWS
        all_x = [v for _, x, _, _, _ in self.data for v in x]
        all_y = [v for _, _, ys, _, _ in self.data for y in ys for v in y]
        xmin, xmax = axis_bounds(all_x, *self.xbounds)
        ymin, ymax = axis_bounds(all_y, *self.ybounds)
        n = max(3, (rows - 4) // 3)
        y_ticks = {v: fmt(10**v if self.ylog else v) for v in nice_ticks(ymin, ymax, self.ylog, n)}
        pad = max([self.pad] + [1 + len(s) for s in y_ticks.values()])
        width = cols - pad - 1
        canvas = [[[0, 0] for _ in range(width)] for _ in range(rows - 4)]
        for kind, x, ys, _, color in self.data:
            DRAW_FUNCS[kind](canvas, x, *ys, color, xmin, xmax, ymin, ymax)
        lines = y_axis(render_dots(canvas), y_ticks, ymin, ymax, pad)
        legend = []
        for kind, _, _, label, color in self.data:
            if label is None: continue
            dots = '⠄ ⠄ ' if kind == 'fill' else '⠒⠒ '
            legend.append((label, color, dots))
        draw_legend(lines, legend)
        head = (self.title or '').center(cols)
        ylabel = ' ' * (pad - len(self.ylabel or '') // 2) + (self.ylabel or '')
        head = ylabel + head[len(ylabel):]
        if self.title: head = head.replace(self.title, f'\033[4m{self.title}\033[0m')
        n = max(3, width // 10)
        x_ticks = {v: fmt(10**v if self.xlog else v) for v in nice_ticks(xmin, xmax, self.xlog, n)}
        lines = [head] + [''.join(line) for line in lines]
        lines += x_axis(x_ticks, xmin, xmax, pad, width, cols)
        return lines + [(self.xlabel or '').center(cols)]


def render_dots(canvas):
    lines = []
    for row in canvas:
        line = []
        for dots, order in row:
            if dots:
                character = chr(0x2800 + dots)
                if order: line.append(f'{COLORS[order]}{character}\033[0m')
                else: line.append(character)
            else:
                line.append(' ')
        lines.append(line)
    return lines


def y_axis(lines, ticks, ymin, ymax, pad):
    div = (ymax - ymin) or 1
    labels = {}
    for v, s in ticks.items():
        row = int((1 - (v - ymin) / div) * (4 * len(lines) - 1)) // 4
        labels[max(0, min(len(lines) - 1, row))] = s
    axis = [f'{labels[i]:>{pad}}┤' if i in labels else ' ' * pad + '│' for i in range(len(lines))]
    return [[tick] + row for tick, row in zip(axis, lines)]


def draw_legend(lines, legend):
    if not legend: return
    height, width = len(legend), max(len(dots) + len(label) for label, _, dots in legend)
    top, right = legend_corner(lines, height, width)
    for i, (label, color, dots) in enumerate(legend):
        line = f'{COLORS[color]}{dots}\033[0m{label}' if color else f'{dots}{label}'
        row, n = i if top else len(lines) - height + i, len(dots) + len(label)
        if right: lines[row] = lines[row][:-n] + [line]
        else: lines[row] = lines[row][:1] + [line] + lines[row][1 + n:]


def legend_corner(lines, height, width):
    corners = [(True, True), (False, True), (True, False), (False, False)]
    ink = []
    for top, right in corners:
        rows = lines[:height] if top else lines[-height:]
        boxes = [row[-width:] if right else row[1:width + 1] for row in rows]
        ink.append(sum(cell != ' ' for box in boxes for cell in box))
    return corners[ink.index(min(ink))]


def x_axis(ticks, xmin, xmax, pad, width, cols):
    labels = [' '] * cols
    for v, s in ticks.items():
        col = pad + 1 + int((v - xmin) / (xmax - xmin) * (2 * width - 1)) // 2
        pos = max(0, min(cols - len(s), col - len(s) // 2))
        labels[pos:pos + len(s)] = s
    return [' ' * pad + '└' + '─' * width, ''.join(labels)]


def log_bounds(*bounds):
    return [None if v is None else math.log10(v) for v in bounds]


def to_list(arr):
    if hasattr(arr, 'tolist'): return arr.tolist()
    return [v.item() for v in arr] if hasattr(arr[0], 'item') else list(arr)


def log_transform(arr):
    return [math.log10(v) if v > 0 else float('nan') for v in arr]


def data_range(arr, lo=None, hi=None):
    if lo is None: lo = min((v for v in arr if v == v), default=0.)
    if hi is None: hi = max((v for v in arr if v == v), default=0.)
    return (lo - .5, hi + .5) if lo == hi else (lo, hi)


def axis_bounds(arr, lo=None, hi=None):
    dlo, dhi = data_range(arr, lo, hi)
    pad = (dhi - dlo) * .01
    return dlo - pad * (lo is None), dhi + pad * (hi is None)


def nice_ticks(amin, amax, log=False, n=5):
    if amax == amin: return [amin]
    if log:
        decades = [v for v in nice_ticks(amin, amax, n=n) if v == int(v)]
        if len(decades) >= 2: return decades
        steps = [k + math.log10(m) for k in range(math.floor(amin), math.ceil(amax) + 1)
                 for m in (1, 2, 5)]
        steps = [v for v in steps if amin <= v <= amax]
        if len(steps) >= 2: return steps
        return [math.log10(v) for v in nice_ticks(10 ** amin, 10 ** amax, n=n) if v > 0]
    rough = (amax - amin) / max(n - 1, 1)
    magnitude = 10 ** math.floor(math.log10(rough))
    nice = next(s * magnitude for s in (1, 2, 5, 10) if s * magnitude >= rough / 1.5)
    v, ticks = math.floor(amin / nice) * nice, []
    while v <= amax + nice * 1e-9:
        if amin - nice * 0.01 <= v <= amax + nice * 0.01: ticks.append(round(v / nice) * nice)
        v += nice
    return ticks if len(ticks) > 1 else nice_ticks(amin, amax, n=n + 1)


def fmt(v):
    return str(int(v)) if v == int(v) and abs(v) < 1e6 else f'{v:.4g}'
