"""Shared features for researcher `info`. All values at t use data up to t's close."""
import os
os.environ.setdefault("OMP_NUM_THREADS", "1"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import sys
sys.path.insert(0, "/home/user/modiv-quant-terminal/research/lab")
import warnings; warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
from lab import load, neutral, test, gates, log_trial, simulate, sharpe

def lagmean(x, n, mp=None): return x.rolling(n, min_periods=mp or n * 2 // 3).mean().shift(1)
def lagstd(x, n, mp=None): return x.rolling(n, min_periods=mp or n * 2 // 3).std().shift(1)

def good_trades(d):
    """Trade counts without vendor faults: below 5% of the trailing 21-day median (2021-10-25 has ~490 such names)."""
    n = d.trades.where(d.trades > 0)
    return n.where(~(n < 0.05 * n.rolling(21, min_periods=5).median().shift(1)))

def eta_frame(d, n=63):
    """Fragmentation residual, own-history and invariance adjusted. Returns eta (log units), w (abnormal log risk)."""
    r = d.ret
    sig = r.rolling(63, min_periods=40).std().shift(1)
    dv = (d.close * d.volume).where(d.volume > 0)
    nt = good_trades(d)
    lw = np.log(dv * sig.clip(lower=1e-4)); ln = np.log(nt)
    w = lw - lagmean(lw, n); x = ln - lagmean(ln, n)
    m = d.stocks
    wm, xm = w.where(m), x.where(m)
    wm = wm.sub(wm.mean(axis=1), axis=0); xm = xm.sub(xm.mean(axis=1), axis=0)
    ok = wm.notna() & xm.notna()
    num = (wm * xm).where(ok).sum(axis=1).rolling(252, min_periods=60).sum()
    den = (wm ** 2).where(ok).sum(axis=1).rolling(252, min_periods=60).sum()
    b = num / den
    eta = x.sub(w.mul(b, axis=0))
    return eta, w, b, sig

def nw_t(s, lags):
    s = s.dropna().to_numpy(); n = len(s); e = s - s.mean(); v = e @ e
    for k in range(1, lags + 1): v += 2 * (1 - k / (lags + 1)) * (e[k:] @ e[:-k])
    return s.mean() / np.sqrt(v / n / n)

def opx(d):
    """Clean index marked at each open (px of the day before times the overnight step)."""
    return (d.px.shift(1) * (1 + d.gap.fillna(0))).where(d.open.ffill(limit=5).notna())

def fwd(d, h):
    """Return from the open of t+1 to the open of t+1+h (tradable), built from the clean index."""
    o = opx(d)
    return o.shift(-1 - h) / o.shift(-1) - 1

def fm(y, X, mask):
    """Daily cross-section regression of y on z-scored-by-day columns X. Returns DataFrame of slopes."""
    names = list(X); ok = mask & y.notna()
    for x in X.values(): ok &= x.notna()
    ok = ok.to_numpy(); Y = y.to_numpy(); Z = [X[k].to_numpy() for k in names]
    out = np.full((len(y), len(names)), np.nan)
    for i in range(len(y)):
        k = ok[i]
        if k.sum() < 50: continue
        A = np.column_stack([z[i, k] for z in Z]).astype(float)
        A = np.clip((A - A.mean(0)) / (A.std(0) + 1e-12), -4, 4)
        A = np.column_stack([np.ones(k.sum()), A]); yy = np.clip(Y[i, k], -.5, .5)
        out[i] = np.linalg.lstsq(A, yy, rcond=None)[0][1:]
    return pd.DataFrame(out, index=y.index, columns=names)

def logged_fm(name, hyp, y, X, mask, h):
    s = fm(y, X, mask)
    res = {k: {"bps_per_sd": round(float(s[k].mean() * 1e4), 2), "t": round(float(nw_t(s[k], max(h, 5))), 2),
               "halves_bps": [round(float(a[k].mean() * 1e4), 2) for a in (s.loc[:"2019-12-31"], s.loc["2020-01-01":])]} for k in X}
    n = log_trial({"who": "info", "name": name, "hypothesis": hyp, "kind": "fama_macbeth", "horizon": h, "sharpe": float("nan"), "result": res})
    print(f"[trial {n}] {name} h={h}: " + " | ".join(f"{k} {v['bps_per_sd']} bps t={v['t']} {v['halves_bps']}" for k, v in res.items()), flush=True)
    return s

def common_block(d):
    """x_t: log median trade size of all stocks against its own previous 21-day median. Known at t's close."""
    ats = np.log((d.volume / good_trades(d)).where(d.stocks).median(axis=1))
    return ats - ats.rolling(21, min_periods=10).median().shift(1)

def event_weights(d, score, days, hold, mask=None, q=None):
    """Neutral book formed on event days and held `hold` sessions (a newer event replaces the old book)."""
    w = neutral(score, d.stocks if mask is None else mask, q=q)
    ev = days.to_numpy(); out = np.zeros(w.shape); W = w.to_numpy(); last = -10**9
    for i in range(len(ev)):
        if ev[i]: last = i
        if i - last < hold: out[i] = W[last]
    return pd.DataFrame(out, index=w.index, columns=w.columns)
