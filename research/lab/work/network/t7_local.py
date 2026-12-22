from h6 import *
from lab import test, neutral
d, stk, e, eg, eh, G = prep(15)
ec = pd.DataFrame(np.clip(e, -.25, .25)); sg = ec.rolling(63, min_periods=40).std().shift(1).to_numpy("float32")
s5 = -pd.DataFrame(np.clip(eh / sg, -5, 5)).rolling(5, min_periods=4).sum().to_numpy("float32"); ok = np.isfinite(s5)
x = pd.DataFrame(rank_fast(s5, ok)).ewm(span=3).mean().where(ok).to_numpy()
base = neutral(frame(x, d).where(ok), d.stocks & ok, q=0.1).to_numpy()
a = ec.abs().rolling(10, min_periods=8).mean(); rho = (a / a.rolling(252, min_periods=126).median()).clip(upper=5).to_numpy("float32")
snap, nb, wt = G; rng = np.random.default_rng(5); nb2 = nb.copy()
for s in range(len(nb)):
    live = np.flatnonzero(wt[s].sum(1) > 0); m = np.arange(nb.shape[1]); m[live] = rng.permutation(live); nb2[s] = m[nb[s]]
L, Lr = neigh(rho, G), neigh(rho, (snap, nb2, wt)); glob = np.nanmean(rho, 1, keepdims=True)
def go(name, g, hyp):
    w = frame(base * np.nan_to_num(np.clip(g - 1, 0, 1)), d); w["SPY"] = w["SPY"] - w.sum(axis=1)
    return test(name, w, d, who="network", hypothesis=hyp)
HY = "H8: the price of immediacy is local; fade when the graph neighbours are stressed"
go("H8-neighbour-stress", L, HY)
go("H8-placebo-random-graph", Lr, "Placebo: random neighbours see only the global level")
go("H8-own-stress", rho, "Contrast: own stress is news, should be worse")
go("H8-neighbour-relative", L / glob, HY + "; global level divided out")
