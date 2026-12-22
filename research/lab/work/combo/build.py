"""Build the sleeves (all but the learned one) and check them against the logged trials. No combined number is printed here."""
import sys, pickle, time; from sleeves import *; from lab import load, summarize
from concurrent.futures import ProcessPoolExecutor
d = load(); nxt = d.split == "dev_next"; base = 1000 if nxt else 0
F = {"month_end_stocks": lambda: month_end_stocks(d, base), "eta": lambda: eta(d, base), "block_day": lambda: block_day(d, base), "scarce_reversal": lambda: scarce_reversal(d)}
if not nxt: F["month_end_policy"] = lambda: month_end_policy(d.ret)
def go(k): t = time.time(); w = F[k](); w.astype("float32").to_parquet(f"{d.split}_{k}.parquet"); return k, w, round(time.time() - t)
if __name__ == "__main__":
    for x in ("ret", "gap", "intra", "stocks", "rank", "cost_bps", "adv", "volume", "vwap", "trades", "px"): getattr(d, x)
    with ProcessPoolExecutor(4) as ex:
        for k, w, s in ex.map(go, F): print(k, w.shape, "days held", int(w.abs().sum(axis=1).gt(0).sum()), f"{s}s", flush=True)
