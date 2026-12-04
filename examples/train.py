import time, random
from tplt import tqdm

for step in (pbar:=tqdm(range(50))):
    time.sleep(.03)
    loss = random.uniform(1, 2) / (1 + step)
    acc = 100 / (1 + loss)
    pbar.log(loss=loss, acc=acc)  # optional: plots below the bar
