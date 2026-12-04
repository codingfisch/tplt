# tplt

`pip install tplt` for terminal plotting and tqdm with [live plots & logs](#live-plots--logs)!

<p align="center"><img alt="Code and plots" src="https://raw.githubusercontent.com/codingfisch/tplt/assets/assets/plot.svg" width="494"></p>

Works with `numpy`, `torch`, `tinygrad`, Python `list`s and anything else that has `.tolist()` while having no dependencies.

## Usage
The **syntax is matplotlib-like**:
```python
import tplt
import numpy as np

x = np.arange(100) / 10
y0 = x + np.random.randn(100)
y1 = 2 * x + np.random.randn(100) + 10
tplt.plot(x+1970, 2**x, title='Moores Law').show()
tplt.scatter(x, y0).show()
tplt.hist(y0).show()
```
Plot multiple data in one plot with `plots`, `scatters` or `hists` and multiple plots with `grid`:
```python
tplt.grid(
    tplt.plots([x, x], [np.sin(x), np.cos(x)], labels=['sin', 'cos']),
    tplt.hists([y0, y1]),
    cols=40,
)
```

<details><summary><b>plot options</b></summary>

- `title`, `xlabel`, `ylabel`: text around the plot
- `xmin`, `xmax`, `ymin`, `ymax`: the axes' limits
- `xlog`, `ylog`: enables log scaling
- `cols`, `rows`: plot width (line length) and height (line count)
- `labels` (`plots`, `scatters`, `hists`): adds a legend
- `plt.fill_between(x, lower, upper, label='±0.3')`: a fill band, e.g. a confidence interval

</details>

## Live plots & logs
<p align="center"><img alt="tqdm with live plots" src="https://raw.githubusercontent.com/codingfisch/tplt/assets/assets/tqdm.svg" width="571"></p>

A [tqdm](https://github.com/tqdm/tqdm)-like progress bar that plots whatever you `log`:
```python
import time, random
from tplt import tqdm

for step in (pbar:=tqdm(range(60))):
    time.sleep(1/60)
    loss = random.uniform(1, 2) / (1 + step)
    acc = 100 / (1 + loss)
    pbar.log(loss=loss, acc=acc)
```

<details><summary><b>tqdm options</b></summary>

`desc`, `total`, `unit`, `unit_scale`, `smoothing`, `ncols` and `disable` work like in [tqdm](https://tqdm.github.io/docs/tqdm/).

- `pbar.plots = ['loss']`: plot only these metrics
- `plot_x='seconds'`: plot against elapsed seconds (or any logged metric) instead of the iteration
- `plot_rows`, `plot_grid_cols`: plot height and plots per row
- `plot_min_cols=40`: min plot width, picks the plots per row if `plot_grid_cols` is not set
- `pbar.log(loss=[...])`: a list plots several runs at once, e.g. one per seed
- `plot_labels=['a', 'a', 'b']`: names those runs, repeats of a label are drawn as mean with a min/max band
- `plot_xlabel='steps'`: the x-axis label (default: `plot_x` or `iteration`)
- `plot_xlog`, `plot_ylog`: log axes
- `plot_smooth=.9`: smooth the plotted lines
- `plot_logs=1` or `plot_logs='logs/*cat*'`: also plot the script's last n runs (needs `log`) or the matching logs
- `pbar.write('msg')`: print above the bar
- `pbar.side = lines`: show lines next to the plots, then `pbar.refresh()`

</details>

Add `log='logs'` to log runs...
```python
...
for step in (pbar:=tqdm(range(60), log='logs')):
...
```
...and browse them with `tbrd logs` (a minimal [tensorboard](https://github.com/tensorflow/tensorboard) alternative):
<p align="center"><img alt="tbrd" src="https://raw.githubusercontent.com/codingfisch/tplt/assets/assets/tbrd.svg" width="571"></p>

<details><summary><b>log options</b></summary>

- `log='logs'`: writes each run to `logs/<script>_<name>.tsv`, named e.g. `001-shy-cat`, with the logged values, the
  command, git commit, package versions and the source code of the script and its local modules
- `log_env=['BS', 'LR']`: log environment variables
- `tplt.tqdm.load('logs/*.tsv').show()`: plot logs like a progress bar

</details>

<details><summary><b>tbrd keys</b></summary>

- arrows or hjkl move, `?` shows all keys, `/` filters runs by name, command or environment, q quits
- **script, x, y** tabs: ←/→ pick, enter shows only the metric under the cursor, space adds or removes it; `seconds`
  (wall-clock time per step) as x compares runs by time
- **table**: ←/→ pick the sort column, r reverses, t shows the top 3, 10 or all runs; enter pins the cursor's run as
  run 1, space plots it too
- **diff**: the code diff from run 1 to the cursor's run, d shows all of it in less
- **plots**: a toggles log axes, s smooths, shift+↑/↓ (or +/-) zoom, shift+←/→ (or </>) pan, 0 resets

</details>
