DOT = {(0, 0): 0x01, (0, 1): 0x02, (0, 2): 0x04, (0, 3): 0x40,
       (1, 0): 0x08, (1, 1): 0x10, (1, 2): 0x20, (1, 3): 0x80}


def draw_scatter(canvas, x, y, order, xmin, xmax, ymin, ymax):
    width, height = 2 * len(canvas[0]), 4 * len(canvas)
    for x0, y0 in zip(x, y):
        if x0 != x0 or y0 != y0: continue
        px = int((x0 - xmin) / (xmax - xmin) * (width - 1))
        py = int((1 - (y0 - ymin) / (ymax - ymin)) * (height - 1))
        draw_dots(px, py, order, canvas, shape=(width, height))


def bin_columns(x, y, xmin, xmax, ymin, ymax, width):
    bx, by, col, lone = [], [], None, False
    for x0, y0 in zip(x, y):
        if not (xmin <= x0 <= xmax and ymin <= y0 <= ymax):
            bx.append(x0), by.append(y0)
            col = None
            continue
        c = int((x0 - xmin) / (xmax - xmin) * (width - 1))
        if c != col:
            col, lone = c, True
            bx.append(x0), by.append(y0)
            continue
        if lone:
            bx += bx[-1:] * 3
            by += by[-1:] * 3
            lone = False
        if y0 < by[-3]: bx[-3], by[-3] = x0, y0
        if y0 > by[-2]: bx[-2], by[-2] = x0, y0
        bx[-1], by[-1] = x0, y0
    return bx, by


def draw_plot(canvas, x, y, order, xmin, xmax, ymin, ymax, dashed=False):
    width, height = 2 * len(canvas[0]), 4 * len(canvas)
    x, y = bin_columns(x, y, xmin, xmax, ymin, ymax, width)
    for i in range(len(x) - 1):
        x0, x1 = x[i], x[i+1]
        if x0 != x0 or x1 != x1: continue
        if not (x0 < xmin and x1 < xmin or x0 > xmax and x1 > xmax):
            y0, y1 = y[i], y[i+1]
            if y0 != y0 or y1 != y1: continue
            if not (y0 < ymin and y1 < ymin or y0 > ymax and y1 > ymax):
                px0 = int((x0 - xmin) / (xmax - xmin) * (width - 1))
                py0 = int((1 - (y0 - ymin) / (ymax - ymin)) * (height - 1))
                px1 = int((x1 - xmin) / (xmax - xmin) * (width - 1))
                py1 = int((1 - (y1 - ymin) / (ymax - ymin)) * (height - 1))
                dpx, dpy = px1 - px0, py1 - py0
                steps = max(abs(dpx), abs(dpy), 1)
                for s in range(steps + 1):
                    t = s / steps
                    px = int(px0 + dpx * t + 0.5)
                    if dashed and px % 2 != 0: continue
                    draw_dots(px, int(py0 + dpy * t + 0.5), order, canvas, shape=(width, height))


def draw_hist(canvas, x, y, order, xmin, xmax, ymin, ymax):
    width, height = 2 * len(canvas[0]), 4 * len(canvas)
    baseline_py = int((1 - (0 - ymin) / (ymax - ymin)) * (height - 1))
    for i in range(len(x) - 1):
        left_px = int((x[i] - xmin) / (xmax - xmin) * (width - 1))
        right_px = int((x[i+1] - xmin) / (xmax - xmin) * (width - 1))
        top_py0 = int((1 - (y[i] - ymin) / (ymax - ymin)) * (height - 1))
        if i == len(y) - 1: top_py1 = baseline_py
        else: top_py1 = int((1 - (y[i+1] - ymin) / (ymax - ymin)) * (height - 1))
        if i == 0:
            for py in range(top_py0, baseline_py):
                draw_dots(left_px, py, order, canvas, shape=(width, height))
        for px in range(left_px, right_px):
            draw_dots(px, top_py0, order, canvas, shape=(width, height))
        for py in range(top_py0, top_py1, 2 * (top_py1 >= top_py0) - 1):
            draw_dots(right_px, py, order, canvas, shape=(width, height))


def draw_fill(canvas, x, y1, y2, order, xmin, xmax, ymin, ymax):
    draw_plot(canvas, x, y1, order, xmin, xmax, ymin, ymax, dashed=True)
    draw_plot(canvas, x, y2, order, xmin, xmax, ymin, ymax, dashed=True)


def draw_dots(px, py, order, canvas, shape=None):
    if shape is not None:
        if not (0 <= px < shape[0] and 0 <= py < shape[1]): return
    col, dx = divmod(px, 2)
    row, dy = divmod(py, 4)
    canvas[row][col][0] |= DOT[(dx, dy)]
    canvas[row][col][1] = order
