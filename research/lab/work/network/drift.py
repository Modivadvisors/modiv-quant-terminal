from h6 import *
from lab import simulate
d, stk, e, eg, eh, G = prep(15)
w = book(policy(np.load(CACHE / "mu_15_20.npy"), d), d); s = simulate(w, d)
h = w.shift(1).fillna(0); r = d.ret.fillna(0)
drift = (h.shift(1).fillna(0) * r).abs().sum(axis=1); on = s["exposure"] > 0
print("charged turnover/day", s["turnover"][on].mean(), "uncharged drift rebalancing/day", drift[on].mean(), "cost %/yr", ((h.shift(1).fillna(0) * r).abs() * d.cost_bps / 1e4).sum(axis=1)[on].mean() * 252 * 100, "vol", s.net[on].std() * 252**.5 * 100)
