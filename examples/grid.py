import tplt
import numpy as np

x = np.arange(100) / 10
y0 = x + np.random.randn(100)
y1 = 2 * x + np.random.randn(100) + 10
tplt.grid(
    tplt.plot(x+1970, 2**x, title='Moores Law', xlabel='Year'),
    tplt.plots([x, x], [np.sin(x), np.cos(x)], labels=['sin', 'cos']),
    tplt.scatters([x, x], [y0, y1]),
    tplt.hists([y0, y1]),
)
