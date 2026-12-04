"""Helpers of the scripts for tplt's README images (plot.py, tqdm.py, tbrd.py).

First: record a command's terminal output (record) and draw it frame for frame as an animated SVG (snapshots, save).
The command runs in a pty of the given size, so it draws exactly as in a terminal of that size. pyte replays the
output; block, sextant, box and braille cells are drawn as shapes on the cell grid, other text with Monaspace Neon
(DejaVu Sans Mono where it lacks a glyph), the cursor as a caret. Frames faster than fps are merged into the newest
state (never sped up).

Then: the scene of the images, vim (top pane) above a shell (bottom pane) in tmux (tmux_record), and the mock
training script that tqdm.py edits and tbrd.py continues.
"""
import codecs
import contextlib
import fcntl
import functools
import itertools
import json
import math
import os
import pty
import re
import select
import signal
import string
import struct
import subprocess
import tempfile
import termios
import time
from fractions import Fraction
from pathlib import Path

import pyte
from fontTools.pens.basePen import BasePen
from fontTools.ttLib import TTFont

MONO = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fonts/monaspace_neon.woff2')  # GitHub's Monaspace
# Neon (SIL OFL) has printable ASCII only, DejaVu Sans Mono the rest (wherever fontconfig finds it)
FONT_TTF = subprocess.run(['fc-match', '-f', '%{file}', 'DejaVu Sans Mono'], capture_output=True, text=True).stdout
CW, LINE_H = 7, 15  # cell px
FS = CW / .62  # Monaspace Neon's advance is .62 em
BASE = (LINE_H - 1.145 * FS) / 2 + .945 * FS  # baseline in a cell: half the leading, then Monaspace's ascent
BG, FG, CARET = '#151b23', '#e6edf3', '#ffb000'  # GitHub's dark theme (code block bg, Primer syntax colors)
CARET_W = 1.5  # px; 1.1 em tall, .2 em below the baseline (as in flashrl1's readme)
GLIDE = .04  # s the caret slides to a cell or two away (typing), as in flashrl1's readme
ANSI = {'black': '#000000', 'red': '#e05561', 'green': '#3fb950', 'brown': '#d29922', 'blue': '#4c8eda',
        'magenta': '#bc6fd6', 'cyan': '#2aa7b8', 'white': '#e8e8e8'}  # tplt's notebook colors
ANSI |= {f'bright{k}': v for k, v in ANSI.items()} | {'brightblack': '#7f848e'}  # vim's syntax colors are bright ones
PAD, TOP, BOTTOM = 2, 2, 2  # margins, px (flashrl1's readme)
GROUP_S = .015  # output this close together: one frame
CHUNK = 10  # columns per piece (unchanged pieces are reused)
Q = .5  # glyph outline and dot grid (px)
GLYPHS = {}  # char -> index of its outline
KEYS = {'up': '\x1b[A', 'down': '\x1b[B', 'left': '\x1b[D', 'enter': '\r'}


def record(cmd: list[str], cols: int, rows: int, max_s: float, keys: list[str]) -> list:
    """[(t, output)] of cmd run in a cols x rows pty, until it exits or max_s; keys: 'delay:key' typed into it."""
    pid, fd = pty.fork()
    if pid == 0:  # child: its stdin is the pty
        fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack('HHHH', rows, cols, 0, 0))
        env = {k: v for k, v in os.environ.items() if k not in ('COLUMNS', 'LINES')}
        os.execvpe(cmd[0], cmd, {**env, 'TERM': 'xterm-256color'})
    delays, names = zip(*(k.split(':', 1) for k in keys))
    keys = list(zip(itertools.accumulate(map(float, delays)), names))
    t0, events = time.perf_counter(), []
    decode = codecs.getincrementaldecoder('utf-8')(errors='replace').decode  # keeps a split character
    try:
        while time.perf_counter() - t0 < max_s:
            while keys and time.perf_counter() - t0 >= keys[0][0]:
                _, name = keys.pop(0)
                os.write(fd, KEYS.get(name, name).encode())
            wait = min(.1, keys[0][0] - (time.perf_counter() - t0)) if keys else .1  # wake for the next key
            if not select.select([fd], [], [], max(0, wait))[0]:
                continue
            try:
                data = os.read(fd, 1 << 16)
            except OSError:  # the child exited
                break
            if not data:
                break
            if chunk := decode(data):
                events.append((round(time.perf_counter() - t0, 4), chunk))
    finally:
        os.kill(pid, signal.SIGTERM)  # an exited child is a zombie until waitpid: never a ProcessLookupError
        os.waitpid(pid, 0)
    print(f'✓ Recorded {len(events)} events, {events[-1][0] if events else 0:.1f} s')
    return events


def color(c, default):
    return default if c == 'default' else ANSI.get(c, f'#{c}' if re.fullmatch(r'[0-9a-fA-F]{6}', c) else default)


def cell_rects(ch: str) -> list[tuple] | None:
    """A block, sextant or box glyph as rects (x0, y0, x1, y1) in cell fractions, y down; None: not one."""
    o = ord(ch)
    if 0x1FB00 <= o <= 0x1FB3B:  # sextants: 2x3 bits, row-major from the top left; ▌ (21) and ▐ (42) are skipped
        p = o - 0x1FB00 + 1
        p += (p >= 21) + (p + (p >= 21) >= 42)
        return [(c / 2, r / 3, (c + 1) / 2, (r + 1) / 3) for r in range(3) for c in range(2) if p >> (2 * r + c) & 1]
    if ch in '▀▄▐█':
        return [{'▀': (0, 0, 1, .5), '▄': (0, .5, 1, 1), '▐': (.5, 0, 1, 1), '█': (0, 0, 1, 1)}[ch]]
    if ch in '▏▎▍▌▋▊▉':
        return [(0, 0, (' ▏▎▍▌▋▊▉'.index(ch)) / 8, 1)]
    if ch in '▁▂▃▅▆▇':
        return [(0, 1 - ' ▁▂▃▄▅▆▇'.index(ch) / 8, 1, 1)]
    box = {'│': 'ns', '─': 'we', '┤': 'nsw', '├': 'nse', '└': 'ne', '┌': 'se', '┐': 'sw', '┘': 'nw',
           '┬': 'wes', '┴': 'wen', '┼': 'nswe'}
    if ch in box:
        t, tw, rects = .5 / LINE_H, .5 / CW, []  # half of a 1 px line, in cell heights and widths
        for d in box[ch]:
            rects.append({'n': (.5 - tw, 0, .5 + tw, .5 + t), 's': (.5 - tw, .5 - t, .5 + tw, 1),
                          'w': (0, .5 - t, .5 + tw, .5 + t), 'e': (.5 - tw, .5 - t, 1, .5 + t)}[d])
        return rects
    return None


def colors(c) -> tuple[str, str]:
    fg, bg = color(c.fg, FG), color(c.bg, BG)
    return (bg, fg) if c.reverse else (fg, bg)


def snapshots(events: list, cols: int, rows: int, cursor: bool = False):
    """[(t, rows)] after each group of events, from the first one; cursor: marked as blink (drawn as the caret)."""
    screen = pyte.Screen(cols, rows)
    stream = pyte.Stream(screen)

    def snap():
        cells = [tuple(screen.buffer[r][x] for x in range(cols)) for r in range(rows)]
        if cursor and not screen.cursor.hidden:
            y, x = screen.cursor.y, min(screen.cursor.x, cols - 1)
            cells[y] = cells[y][:x] + (cells[y][x]._replace(blink=True),) + cells[y][x + 1:]
        return tuple(cells)

    out, t0 = [], events[0][0]  # the command's startup isn't shown
    for i, (t, data) in enumerate(events):
        data = data.replace('\ufe0f', ' ')  # emoji presentation: 2 cells (pyte drops the text after a U+FE0F)
        data = re.sub(r'\x1b\[[>?][\d;]*[mn]', '', data)  # private SGR (modifyOtherKeys), status reports: pyte raises
        *frames, rest = re.split(r'(?<=\x1b\[\?2026l)', data)  # a synchronized update's end: a whole frame
        for frame in frames:
            stream.feed(frame)
            out.append((t - t0, snap()))
        stream.feed(rest)
        if i + 1 == len(events) or rest and events[i + 1][0] - t > GROUP_S:
            out.append((t - t0, snap()))
    return out


class _Outline(BasePen):
    """A glyph's segments, [(cmd, points)], scaled from font units to px by k, y down."""
    def __init__(self, glyphs, k):
        super().__init__(glyphs)
        self.k, self.segs = k, []

    def _pt(self, p):
        return q(p[0] * self.k), q(-p[1] * self.k)

    def _moveTo(self, p):
        self.segs.append(('m', [self._pt(p)]))

    def _lineTo(self, p):
        self.segs.append(('l', [self._pt(p)]))

    def _qCurveToOne(self, p1, p2):
        self.segs.append(('q', [self._pt(p1), self._pt(p2)]))

    def _curveToOne(self, p1, p2, p3):
        self.segs.append(('c', [self._pt(p1), self._pt(p2), self._pt(p3)]))

    def _closePath(self):
        self.segs.append(('z', []))


def q(v: float) -> float:
    return round(v / Q) * Q


@functools.cache
def ttfont(path: str) -> TTFont:
    return TTFont(path)


@functools.cache
def glyph_d(ch: str) -> str:
    """ch's outline (Monaspace Neon's, else DejaVu's, scaled to the cell) as path data from its baseline origin,
    relative after the first point."""
    font = ttfont(MONO if ord(ch) in ttfont(MONO).getBestCmap() else FONT_TTF)
    glyphs, cm = font.getGlyphSet(), font.getBestCmap()
    pen = _Outline(glyphs, CW / font['hmtx'][cm[ord(' ')]][0])
    glyphs[cm.get(ord(ch), '.notdef')].draw(pen)
    if not pen.segs:
        return ''
    cur = sub = pen.segs[0][1][0]
    d = [f'M{cur[0]:g} {cur[1]:g}']
    for cmd, pts in pen.segs[1:]:
        if cmd == 'z':
            d.append('z')
            cur = sub  # closing returns to the contour's start
            continue
        d.append(cmd + ' '.join(f'{x - cur[0]:g} {y - cur[1]:g}' for x, y in pts))
        cur = pts[-1]
        sub = cur if cmd == 'm' else sub
    return ''.join(d)


def glyph_id(ch: str) -> str:
    """A short id per glyph (a-zA-Z, then two letters), its outline defined once in GLYPHS."""
    n, abc = GLYPHS.setdefault(ch, len(GLYPHS)), string.ascii_letters
    return abc[n] if n < len(abc) else abc[n // len(abc) - 1] + abc[n % len(abc)]


def dots_d(points: list) -> str:
    """Zero-length lines at points, each from the one before: dots, drawn with round caps."""
    d = [f'M{points[0][0]:g} {points[0][1]:g}h0']
    d += [f'm{x1 - x0:g} {y1 - y0:g}h0' for (x0, y0), (x1, y1) in zip(points, points[1:])]
    return ''.join(d)


def merge(rects: list, axis: int) -> list:
    """Rects [x0, y0, x1, y1, fill] with abutting neighbors along axis (0: x, 1: y) joined."""
    out = []
    for r in sorted(rects, key=lambda r: (r[1 - axis], r[3 - axis], r[4], r[axis])):
        if out and out[-1][1 - axis] == r[1 - axis] and out[-1][3 - axis] == r[3 - axis] and out[-1][4] == r[4] \
                and out[-1][2 + axis] == r[axis]:
            out[-1][2 + axis] = r[2 + axis]
        else:
            out.append(list(r))
    return out


@functools.cache
def row_items(row: int, col0: int, cells: tuple) -> tuple:
    """The cells from column col0 as (rects, letters, dots): rects (backgrounds, then block/sextant/box cells and
    underlines; crispEdges tiles them on the pixel grid), ((fg, <use>s of glyph outlines), ...) and ((fg, dot
    points), ...): braille as 2x4 dots (the font's are wider than the cell)."""
    y, bgs, shapes, letters, dots = TOP + row * LINE_H, [], [], {}, {}
    for x, c in enumerate(cells):
        (fg, bg), ch, x0 = colors(c), c.data or ' ', PAD + (col0 + x) * CW
        if bg != BG:
            bgs.append([x, 0, x + 1, 1, bg])
        if c.underscore:
            shapes.append([x, 1 - 1 / LINE_H, x + 1, 1, fg])
        if c.blink:  # the cursor
            y0 = (BASE - .9 * FS) / LINE_H
            shapes.append([x, y0, x + CARET_W / CW, y0 + 1.1 * FS / LINE_H, CARET])
        if (rects := cell_rects(ch)) is not None:
            shapes += [[x + a, b, x + e, f, fg] for a, b, e, f in rects]
        elif 0x2800 <= ord(ch) <= 0x28FF:
            dots.setdefault(fg, []).extend(
                (q(x0 + (dc + .5) * CW / 2), q(y + (dr + .5) * LINE_H / 4))
                for k, (dc, dr) in enumerate([(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2), (0, 3), (1, 3)])
                if ord(ch) - 0x2800 >> k & 1)
        elif glyph_d(ch):
            letters.setdefault(fg, []).append(f'<use href="#{glyph_id(ch)}" x="{x0}" y="{q(y + BASE):g}"/>')
    rects = []
    for x0, y0, x1, y1, fill in merge(bgs, 0) + merge(merge(shapes, 0), 1):  # backgrounds below
        x, w, h = (round(v, 1) for v in (PAD + (col0 + x0) * CW, (x1 - x0) * CW, (y1 - y0) * LINE_H))
        rects.append(f'<rect x="{x:g}" y="{round(y + y0 * LINE_H, 1):g}" width="{w:g}" height="{h:g}" fill="{fill}"/>')
    return (''.join(rects), tuple((fg, ''.join(u)) for fg, u in letters.items()),
            tuple((fg, tuple(p)) for fg, p in dots.items()))


def save_svg(frames: list, cols: int, rows: int, out: str):
    """frames, [[duration, rows]], as an SVG of rows cut into CHUNK-column pieces (rects, letters, dots), each written
    once: pieces shown in exactly the same frames share a group, shown by one animation, so a frame only toggles what
    changes, by step-end CSS keyframes of opacity (no relayout per frame, smooth on phones). Letters are <use>s of
    outlines defined once (an <img> lays out <text> again each frame: it drops frames). The cursor is one caret that
    slides to a cell or two away (typing) and jumps elsewhere."""
    total = sum(d for d, _ in frames)
    ends = list(itertools.accumulate(d for d, _ in frames))
    body, keyframes = [], {}  # keyframes -> name

    def opacity(fs):  # the name of the keyframes that show a group in frames fs (step-end)
        keys = {0: 0}  # percent -> opacity, from the frames' runs
        for i in sorted(fs):
            keys[round(100 * (ends[i - 1] if i else 0) / total, 3)] = 1
            if i + 1 < len(frames) and i + 1 not in fs:
                keys[round(100 * ends[i] / total, 3)] = 0
        keys = [(t, v) for (t, v), (_, v0) in zip(keys.items(), [(0, None), *keys.items()]) if v != v0]
        return keyframes.setdefault(''.join(f'{t:g}%{{opacity:{v}}}' for t, v in keys), f'z{len(keyframes):x}')

    caret = ''
    if any(c.blink for _, s in frames for cells in s for c in cells):
        pos = [next(((r, x) for r, cells in enumerate(s[:rows]) for x, c in enumerate(cells) if c.blink), None)
               for _, s in frames]
        frames = [[d, tuple(tuple(c._replace(blink=False) for c in cells) for cells in s)] for d, s in frames]
        xy = lambda p: (PAD + p[1] * CW, TOP + p[0] * LINE_H + BASE - .9 * FS)
        moves, last = [], None  # [(t, (x, y))]: linear between them
        for i, p in enumerate(pos):
            if p is None or p == last:
                continue
            t = ends[i - 1] if i else 0
            if last is not None:
                glide = p[0] == last[0] and abs(p[1] - last[1]) <= 2
                moves += [(t, xy(last)), (t + (min(GLIDE, ends[i] - t) if glide else .001), xy(p))]
            else:
                moves.append((t, xy(p)))
            last = p
        x1, y1 = xy(last)  # the rect sits at the last position (shown without animations)
        rule = ''.join(f'{100 * t / total:.4f}'.rstrip('0').rstrip('.') + f'%{{translate:{x - x1:g}px {y - y1:g}px}}'
                       for t, (x, y) in [(0, moves[0][1])] * (moves[0][0] > 0) + moves + [(total, (x1, y1))])
        name = keyframes.setdefault(rule, f'z{len(keyframes):x}')
        rect = (f'<rect class="c" x="{x1:g}" y="{round(y1, 1):g}" width="{CARET_W:g}" height="{round(1.1 * FS, 1):g}" '
                f'fill="{CARET}" style="animation-name:{name}"/>')
        shown = {i for i, p in enumerate(pos) if p is not None}
        hidden = '' if pos[-1] else ' opacity="0"'  # without animations: the last frame
        caret = rect if len(shown) == len(frames) else \
            f'<g class="f"{hidden} style="animation-name:{opacity(shown)}">{rect}</g>'
    shown = {}  # (layer, piece) -> frames
    for i, (_, s) in enumerate(frames):
        for r, cells in enumerate(s[:rows]):
            for c0 in range(0, cols, CHUNK):
                for layer, piece in enumerate(row_items(r, c0, cells[c0:c0 + CHUNK])):
                    if piece:
                        shown.setdefault((layer, piece), set()).add(i)
    groups = {}
    for (layer, piece), fs in shown.items():
        groups.setdefault((layer, frozenset(fs)), []).append(piece)
    for (layer, fs), pieces in sorted(groups.items(), key=lambda g: g[0][0]):  # rects, then letters, then dots
        by_fg = {}
        for piece in pieces if layer else ():
            for fg, x in piece:
                by_fg.setdefault(fg, []).append(x)
        if layer == 0:
            content = ''.join(pieces)
        elif layer == 1:
            content = ''.join(''.join(u) if fg == FG else f'<g fill="{fg}">{"".join(u)}</g>' for fg, u in by_fg.items())
        else:
            content = ''
            for fg, pts in by_fg.items():
                stroke = '' if fg == FG else f' style="stroke:{fg}"'
                content += f'<path class="b"{stroke} d="{dots_d([p for ps in pts for p in ps])}"/>'
        if len(fs) == len(frames):
            body.append(content)
            continue
        hidden = '' if len(frames) - 1 in fs else ' opacity="0"'  # without animations: the last frame
        body.append(f'<g class="f"{hidden} style="animation-name:{opacity(fs)}">{content}</g>')
    w, h = 2 * PAD + cols * CW, TOP + rows * LINE_H + BOTTOM
    svg = ''.join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="{FG}">',
        f'<style>rect{{shape-rendering:crispEdges}}.b{{fill:none;stroke:{FG};stroke-width:{.28 * CW:g};'
        'stroke-linecap:round}',
        f'.f{{animation:{total:.3f}s step-end infinite}}' if keyframes else '',
        f'.c{{animation:{total:.3f}s linear infinite}}' if caret else '',
        *(f'@keyframes {name}{{{rule}}}' for rule, name in keyframes.items()), '</style>',
        '<defs>', *(f'<path id="{glyph_id(ch)}" d="{glyph_d(ch)}"/>' for ch in GLYPHS), '</defs>',
        f'<rect width="{w}" height="{h}" fill="{BG}"/>', *body, caret, '</svg>'])
    with open(out, 'w') as f:
        f.write(svg)
    print(f'✓ Saved {out} ({w}x{h}, {len(svg):,} bytes, {len(frames)} frames, {total:.1f} s loop)')


def save(snaps: list, cols: int, out: str, fps: float, end_hold: float):
    """The animation of snaps, [(t, rows)], each shown until the next; the last one held end_hold s."""
    ticks = []  # [tick, rows]: times on the 1/fps grid, so each frame lasts whole screen refreshes (no judder at 60 Hz)
    for t, s in snaps:  # frames within a tick: the newest (faster ones can't be shown but cost bytes)
        if ticks and ticks[-1][0] >= round(t * fps):
            ticks[-1][1] = s
        else:
            ticks.append([round(t * fps), s])
    frames = [[(k1 - k) / fps, s] for (k, s), (k1, _) in zip(ticks, ticks[1:] + ticks[-1:])]
    frames[-1][0] += end_hold
    rows = 1 + max(r for _, s in frames for r, cells in enumerate(s)  # drop rows blank in every frame (the cursor's)
                   if any((c.data or ' ') != ' ' or c.bg != 'default' for c in cells))
    save_svg(frames, cols, rows, out)


# The scene

FPS = 60  # of the animations
COLS, ROWS, VIM_ROWS = 81, 28, 9  # 81: tplt puts two 40-col plots side by side; 28: vim's pane, a run below
STEPS, SLEEP = 60, '1/60'  # of the training script: range(STEPS), time.sleep(SLEEP) (s, as written in it)
TYPE_S, HOLD_S = .05, .8  # a beat of the keys (3 frames, all alike: an even pace), after a run until the next edit
RUN_S = round(STEPS * float(Fraction(SLEEP)) + HOLD_S, 3)  # from a run's enter to the next edit
ESC = ('\x03',)  # leaves insert mode at once (vim waits a bit after an Esc: it may start a key's code)
VIM = 'vim --clean -S vimrc train.py'
VIMRC = r'''" no ruler, no pending keys (showcmd), no file messages: at the start (echo), after :w (redraw! keeps it)
set bg=dark noru nosc shm+=F | echo
au BufWritePost * call timer_start(1, {-> feedkeys(":\<C-c>", 'nx')})
" GitHub's dark syntax colors, as 24-bit colors through tmux
set termguicolors | let &t_8f = "\e[38;2;%lu;%lu;%lum" | let &t_8b = "\e[48;2;%lu;%lu;%lum"
hi Normal guifg=#e6edf3 guibg=NONE | hi NonText guifg=#8b949e | hi ModeMsg guifg=#6e7681 gui=NONE
hi Statement guifg=#ff7b72 gui=NONE | hi PreProc guifg=#ff7b72 | hi Function guifg=#d2a8ff gui=NONE
hi Constant guifg=#79c0ff | hi String guifg=#a5d6ff | hi Comment guifg=#8b949e
'''
TMUX_CONF = ('set -g status off\nset -sg escape-time 0\nset -as terminal-features ",xterm-256color:RGB"\n'
             'set -g pane-border-style fg=#3d444d\nset -g pane-active-border-style fg=#3d444d\n')
END = f'''import time, random
from tplt import tqdm

for step in (pbar:=tqdm(range({STEPS}))):
    time.sleep({SLEEP})
    loss = random.uniform(1, 2) / (1 + step)
    acc = 100 / (1 + loss)
    pbar.log(loss=loss, acc=acc)  # optional: plots below the bar
'''
SITE = '''from tplt import tqdm as bar  # sitecustomize.py: loaded by every python in the recording
import time
sleep = time.sleep  # until the next multiple of s on the monotonic clock (one for all processes): steps don't drift by
time.sleep = lambda s: sleep(s - time.perf_counter() % s)  # the loop's time and every run's land on the same grid
init = bar.__init__
bar.__init__ = lambda self, *a, rate=float('inf'), **k: init(self, *a, rate=rate, **k)  # draws every step
try:
    import tqdm
    init_ = tqdm.tqdm.__init__
    tqdm.tqdm.__init__ = lambda self, *a, mininterval=1 / 120, **k: init_(self, *a, mininterval=mininterval, **k)
except ImportError:
    pass
'''


@contextlib.contextmanager
def tmp_dir():
    """A temporary working dir for a recording's files (train.py, vimrc, logs, ...), deleted after."""
    cwd = os.getcwd()
    with tempfile.TemporaryDirectory() as tmp:
        os.chdir(tmp)
        try:
            yield
        finally:
            os.chdir(cwd)


def start(events, snaps):
    """When the animation starts: at snaps[0], a bit before so that the bars' refreshes (all on one grid, SITE) land
    mid-frame, each in a frame of its own whatever their jitter."""
    ts = [2 * math.pi * FPS * (t - events[0][0] - snaps[0][0]) for t, d in events if re.search(r'\d+/\d+ \[', d)]
    phase = math.atan2(sum(map(math.sin, ts)), sum(map(math.cos, ts))) / (2 * math.pi)
    return snaps[0][0] - (-phase % 1) / FPS


def animate(name, out, record_scene, shown=ROWS):
    """out from the recording name.cast.json in the working dir, made by record_scene() in a tmp_dir if missing (delete
    it to record again); shown: rows shown."""
    cast = Path(f'{name}.cast.json').absolute()
    if not cast.exists():
        with tmp_dir():
            cast.write_text(json.dumps(record_scene()))
    events = json.loads(cast.read_text())
    snaps = [(t, s[:shown]) for t, s in snapshots(events, COLS, ROWS, cursor=True)]
    t0 = start(events, snaps)
    save([(t - t0, s) for t, s in snaps], COLS, out, FPS, end_hold=2)  # the end: time to read it


def keys(*steps, wait):
    """utils.record's keys of steps, after wait s, a beat (TYPE_S) per key of a string, per tuple: its keys
    (characters or names) pressed at once, keys that alone don't move the cursor (tmux's prefix, vim's i, f, cw, ...)
    with the next."""
    out = []
    for step in steps:
        if isinstance(step, tuple):
            out += [f'{TYPE_S}:{step[0]}'] + [f'0:{k}' for k in step[1:]]
        else:
            out += [f'{TYPE_S}:{c}' for c in step]
    out[0] = f'{wait}:{out[0].split(":", 1)[1]}'
    return out


def edit_keys(edits):
    """Per edit: to vim, edit, save, to the shell, clear, run (typed the first time, then from the history), RUN_S
    from enter to the next edit."""
    out = []
    for i, edit in enumerate(edits):
        run = ['python train.py', ('enter',)] if i == 0 else [('\x0c',), ('up',), ('enter',)]
        out += keys(('\x02', 'up'), *edit, ':w', ('enter',), ('\x02', 'down'), *run, wait=RUN_S if i else 1)
    return out


def env(python, *path, site=True):
    """os.environ for a recording: python's dir, then path, first on PATH; site: SITE loaded by every python."""
    os.environ |= {'LC_ALL': 'C.UTF-8', 'HISTFILE': '/dev/null', 'PYTHONHASHSEED': '0',
                   'BASH_SILENCE_DEPRECATION_WARNING': '1',
                   'PATH': os.pathsep.join([str(Path(python).parent), *map(str, path), os.environ['PATH']])}
    if site:
        Path('site').mkdir()
        Path('site/sitecustomize.py').write_text(SITE)
        os.environ['PYTHONPATH'] = os.pathsep.join(filter(None, [str(Path('site').absolute()),
                                                                 os.environ.get('PYTHONPATH')]))


def tmux_record(name, vim, top, rows, keys_, cols=COLS):
    """[(t, output)] of keys_ (utils.record's) typed into tmux, in cols x rows: vim in the top rows, the pane border, a
    shell below. The recording ends .1 s after the last key."""
    Path('tmux.conf').write_text(TMUX_CONF)
    Path('vimrc').write_text(VIMRC)
    Path('bashrc').write_text("PS1='$ '\n")
    tmux = ['tmux', '-L', name, '-f', 'tmux.conf']
    subprocess.run(tmux + ['kill-server'], stderr=subprocess.DEVNULL)
    cmd = tmux + ['new-session', vim, ';', 'split-window', '-l', str(rows - top - 1), 'bash --rcfile bashrc']
    events = record(cmd, cols, rows, sum(float(k.split(':', 1)[0]) for k in keys_) + .1, keys_)
    subprocess.run(tmux + ['kill-server'])
    return events
