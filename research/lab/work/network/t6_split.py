from h6 import *
from lab import test, neutral
d, stk, e, eg, eh, G = prep(15)
sg = pd.DataFrame(e).clip(-.25, .25).rolling(63, min_periods=40).std().shift(1).to_numpy("float32")
disp = pd.Series(np.nanstd(np.clip(e, -.25, .25), 1), d.close.index).rolling(10).mean(); hot = (disp / disp.rolling(252, min_periods=126).median() - 1).clip(0, 1).fillna(0)
for nm, z in (("intraday", eh), ("gap", eg)):
    s5 = -pd.DataFrame(np.clip(z / sg, -5, 5)).rolling(5, min_periods=4).sum().to_numpy("float32"); ok = np.isfinite(s5)
    x = pd.DataFrame(rank_fast(s5, ok)).ewm(span=3).mean().where(ok).to_numpy()
    test(f"H7-hot-{nm}-part", neutral(frame(x, d).where(ok), d.stocks & ok, q=0.1).mul(hot, axis=0), d, who="network", hypothesis="In scarce liquidity the intraday part reverts, the gap (news) part does not")
# size of the simulator's missing-day rule (not a strategy test): member-days without a bar and the move after them
m = d.stocks.to_numpy(); na = d.close.isna().to_numpy() & m
c = d.close; jump = (c / c.ffill(limit=5).shift(1) - 1).abs().to_numpy()
back = np.zeros_like(na); back[1:] = na[:-1] & ~na[1:]
print("member days", m.sum(), "without a bar", na.sum(), "returns after a missing day", back.sum(), "median |move|", np.nanmedian(jump[back]), "mean", np.nanmean(jump[back]))
last = c.notna().to_numpy()[::-1].argmax(0); gone = (last > 5).sum(); print("names that stop trading before the end", gone)
