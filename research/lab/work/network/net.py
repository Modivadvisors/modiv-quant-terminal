"""Shared tools for the `network` researcher. All arrays are (days, names) float32, aligned to d.close."""
import os
os.environ.setdefault("OMP_NUM_THREADS", "1"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import sys
from pathlib import Path
import numpy as np, pandas as pd
from numba import njit
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
CACHE = HERE / "cache"; CACHE.mkdir(exist_ok=True)

def eig_loadings(R, k):
    """R: T x N returns (0-filled). Correlation eigenvectors by the T x T Gram trick. Returns sigma, V (N x k), eigenvalues."""
    s = R.std(0) + 1e-8
    Z = (R - R.mean(0)) / s
    lam, U = np.linalg.eigh(Z @ Z.T / len(Z))
    lam, U = lam[::-1][:k], U[:, ::-1][:, :k]
    V = Z.T @ U / np.sqrt(np.maximum(lam * len(Z), 1e-9))
    return s, V.astype("float32"), lam

def residuals(r, mask, adv, k=15, win=252, step=5, parts=None, knn=10, dup=0.95):
    """One-step-ahead residuals: loadings use days < t only. ``parts``: other return pieces (gap, intra), same projection.
    Drops the less liquid of any two names whose trailing correlation exceeds ``dup`` (share classes, stock-for-stock deals).
    Also returns the kNN graph of residual correlation at each re-estimation: (step index per day, neighbours, weights)."""
    T, N = r.shape
    r0 = np.nan_to_num(r)
    out = [np.full((T, N), np.nan, "float32") for _ in range(1 + len(parts or []))]
    pieces = [r0] + [np.nan_to_num(p) for p in (parts or [])]
    idx, snap, NB, WT = None, np.full(T, -1, "int32"), [], []
    fin = np.isfinite(r)
    for t in range(win, T):
        if idx is None or t % step == 0:  # anchored to the calendar index, so truncated histories agree
            idx = np.flatnonzero(mask[t] & (fin[t - win:t].mean(0) > 0.9))
            if len(idx) < 100:
                idx = None; continue
            w = np.clip(r0[t - win:t, idx], -0.25, 0.25)
            Z = (w - w.mean(0)) / (w.std(0) + 1e-8)
            C = Z.T @ Z / win
            liq = np.nan_to_num(adv[t, idx]); hi = np.argwhere(np.triu(C, 1) > dup)
            drop = {i if liq[i] < liq[j] else j for i, j in hi}
            keep = np.array([q not in drop for q in range(len(idx))])
            idx, w, Z = idx[keep], w[:, keep], Z[:, keep]
            s, V, lam = eig_loadings(w, k)
            E = Z - (Z @ V) @ V.T
            E /= E.std(0) + 1e-8
            C = E.T @ E / win; np.fill_diagonal(C, -1)
            top = np.argpartition(-C, knn, axis=1)[:, :knn]
            val = np.maximum(np.take_along_axis(C, top, 1), 0.0)
            nb = np.zeros((N, knn), "int16"); wt = np.zeros((N, knn), "float32")
            nb[idx], wt[idx] = idx[top], val
            NB.append(nb); WT.append(wt)
        snap[t] = len(NB) - 1
        for o, p in zip(out, pieces):
            z = p[t, idx] / s
            e = s * (z - V @ (V.T @ z))
            o[t, idx] = np.where(fin[t, idx], e, np.nan)
    return out, snap, np.array(NB), np.array(WT)

@njit(cache=True)
def band(target, b):
    """No-trade band: move only to the nearest edge of target +- b. A zero target closes the position."""
    T, N = target.shape
    w = np.zeros((T, N), np.float32)
    for t in range(T):
        for i in range(N):
            p = w[t - 1, i] if t else 0.0
            x = target[t, i]
            if x == 0.0: w[t, i] = 0.0
            elif p < x - b: w[t, i] = x - b if x - b > 0 or x < 0 else 0.0
            elif p > x + b: w[t, i] = x + b if x + b < 0 or x > 0 else 0.0
            else: w[t, i] = p
    return w

def rank_fast(s, mask):
    """Cross-sectional centred percentile rank in [-0.5, 0.5], NaN outside the mask."""
    x = pd.DataFrame(np.where(mask, s, np.nan)).rank(axis=1, pct=True)
    return x.sub(x.mean(axis=1), axis=0).to_numpy("float32")

@njit(cache=True)
def ou_scores(eps, L=60):
    """Avellaneda-Lee: AR(1) on the cumulated residual of the last L days. Returns s-score and kappa (per day)."""
    T, N = eps.shape
    S = np.full((T, N), np.nan, np.float32); K = np.full((T, N), np.nan, np.float32)
    X = np.zeros(L)
    for i in range(N):
        for t in range(L - 1, T):
            c = 0.0; ok = True
            for j in range(L):
                v = eps[t - L + 1 + j, i]
                if not np.isfinite(v): ok = False; break
                c += v; X[j] = c
            if not ok: continue
            x, y = X[:-1], X[1:]
            mx, my = x.mean(), y.mean()
            b = ((x - mx) * (y - my)).sum() / max(((x - mx) ** 2).sum(), 1e-12)
            if b <= 0 or b >= 0.9999: continue
            a = my - b * mx
            v = ((y - a - b * x) ** 2).mean()
            sd = np.sqrt(v / (1 - b * b))
            S[t, i] = (X[-1] - a / (1 - b)) / max(sd, 1e-9); K[t, i] = -np.log(b)
    return S, K

@njit(cache=True)
def al_positions(S, K, kmin, so, sc):
    """Open at |s|>so, close when s crosses back inside sc. +1 long (s low), -1 short."""
    T, N = S.shape
    P = np.zeros((T, N), np.float32)
    for i in range(N):
        p = 0.0
        for t in range(T):
            s = S[t, i]
            if not np.isfinite(s): p = 0.0
            elif p == 0.0:
                if K[t, i] > kmin:
                    if s < -so: p = 1.0
                    elif s > so: p = -1.0
            elif p > 0 and s > -sc: p = 0.0
            elif p < 0 and s < sc: p = 0.0
            P[t, i] = p
    return P

def frame(w, d): return pd.DataFrame(w, index=d.close.index, columns=d.close.columns).fillna(0.0)

def book(P, d, gross=1.0, floor=60):
    """Scale raw positions to at most ``gross`` (at least ``floor`` names' worth), hedge the net with SPY."""
    n = pd.Series(np.abs(P).sum(1)).rolling(21, min_periods=1).mean().clip(lower=floor).to_numpy()
    w = P / n[:, None] * gross
    w = w / np.maximum(np.abs(w).sum(1) / (1.2 * gross), 1.0)[:, None]
    w = frame(w, d); w["SPY"] = w.get("SPY", 0.0) - w.sum(axis=1)
    return w

def prep(k=15, step=5):
    """Residuals of the total / gap / intraday return, masks and graph; cached on disk (dev data only)."""
    from lab import load
    d = load(); f = CACHE / f"resid_{k}_{step}.npz"
    stk = d.stocks.to_numpy()
    if not f.exists():
        r, g, h = (x.to_numpy("float32") for x in (d.ret, d.gap, d.intra))
        # member[t] and adv[t] use data to t-1, so the loadings and universe of day t are known before day t
        (e, eg, eh), snap, nb, wt = residuals(r, stk, d.adv.to_numpy("float32"), k=k, step=step, parts=[g, h])
        np.savez(f, e=e, eg=eg, eh=eh, snap=snap, nb=nb, wt=wt)
    z = np.load(f); G = (z["snap"], z["nb"], z["wt"])
    return d, stk, z["e"], z["eg"], z["eh"], G

def neigh(x, G):
    """Weighted mean of x over each name's graph neighbours, day by day (graph known before the day)."""
    snap, nb, wt = G; out = np.full(x.shape, np.nan, "float32")
    for t in np.flatnonzero(snap >= 0):
        n, w = nb[snap[t]].astype(int), wt[snap[t]]
        v = x[t][n]; ok = np.isfinite(v); q = (w * ok).sum(1)
        out[t] = np.where(q > 0.1, np.where(ok, v * w, 0).sum(1) / np.maximum(q, 1e-9), np.nan)
    return out

def fwd(e, eh, h, skip=0):
    """Residual return from the open of t+1+skip, h days."""
    T = len(e); out = np.full(e.shape, np.nan, "float32")
    c = np.cumsum(np.nan_to_num(e).astype("float64"), 0)
    a = 1 + skip
    if T > a + h:
        out[:T - a - h + 1] = eh[a:T - h + 1] + (c[a + h - 1:] - c[a:T - h + 1])
    return out

def ic_log(name, s, fwd, mask, hyp, show=True, **extra):
    """Daily rank IC of a signal with a forward return, logged to the ledger as a trial (a look is a test)."""
    from lab import log_trial
    m = mask & np.isfinite(s) & np.isfinite(fwd)
    a, b = rank_fast(s, m), rank_fast(fwd, m)
    ic = np.nansum(a * b, 1) / np.sqrt(np.nansum(a * a, 1) * np.nansum(b * b, 1) + 1e-12)
    ic = ic[m.sum(1) > 50]
    L = extra.pop("overlap", 1); n = len(ic)
    x = ic - ic.mean(); v = (x @ x) / n
    for j in range(1, L + 1): v += 2 * (1 - j / (L + 1)) * (x[j:] @ x[:-j]) / n
    t = ic.mean() / np.sqrt(max(v, 1e-12) / n)
    h = n // 2
    row = dict(who="network", name=name, hypothesis=hyp, execution="ic", sharpe=float("nan"), ic=float(ic.mean()), ic_t=float(t),
               ic_halves=[float(ic[:h].mean()), float(ic[h:].mean())], **extra)
    k = log_trial(row)
    if show: print(f"[trial {k}] IC {name}: {ic.mean():+.4f} t {t:+.1f} halves {ic[:h].mean():+.4f}/{ic[h:].mean():+.4f}", flush=True)
    return ic

def feats(d, e, eg, eh):
    """Features in units of trailing residual vol; everything known at the close of day t."""
    sg = pd.DataFrame(e).clip(-.25, .25).rolling(63, min_periods=40).std().shift(1).to_numpy("float32")
    v = d.volume; av = np.log(v / v.rolling(63, min_periods=40).median().shift(1)).clip(-2, 3)
    ts = np.log((v * d.vwap / d.trades).where(d.trades > 0)); ts = (ts - ts.rolling(63, min_periods=40).median().shift(1)).clip(-2, 2)
    cl = lambda x: np.clip(x / sg, -5, 5)
    def cz(x, m):
        x = np.where(m, x, np.nan); return ((x - np.nanmean(x, 1, keepdims=True)) / (np.nanstd(x, 1, keepdims=True) + 1e-9)).astype("float32")
    m = np.isfinite(e) & np.isfinite(sg)
    return sg, cl(eh), cl(eg), cz(av.to_numpy(), m), cz(ts.to_numpy(), m)

def fama_macbeth(name, X, y, hyp, overlap=1, sub=None, **extra):
    """Daily cross-sectional regressions of y on the dict of features X. Logged as one trial. y in vol units."""
    from lab import log_trial
    K = list(X); T = len(y); B = np.full((T, len(K)), np.nan)
    for t in range(T):
        A = np.stack([X[k][t] for k in K], 1); ok = np.isfinite(A).all(1) & np.isfinite(y[t])
        if sub is not None: ok &= sub[t]
        if ok.sum() < 100: continue
        a = A[ok].astype("float64"); a = np.clip((a - a.mean(0)) / (a.std(0) + 1e-9), -5, 5); q = np.clip(y[t, ok].astype("float64"), -8, 8)
        B[t] = np.linalg.lstsq(np.column_stack([a, np.ones(len(a))]), q, rcond=None)[0][:-1]
    B = B[np.isfinite(B).all(1)]; n = len(B); x = B - B.mean(0); v = (x * x).mean(0)
    for j in range(1, overlap + 1): v += 2 * (1 - j / (overlap + 1)) * (x[j:] * x[:-j]).mean(0)
    tt = B.mean(0) / np.sqrt(v / n); h = n // 2
    res = {k: [round(float(B[:, i].mean() * 100), 3), round(float(tt[i]), 1), round(float(B[:h, i].mean() * 100), 3), round(float(B[h:, i].mean() * 100), 3)] for i, k in enumerate(K)}
    k = log_trial(dict(who="network", name=name, hypothesis=hyp, execution="fama-macbeth", sharpe=float("nan"), coef=res, **extra))
    print(f"[trial {k}] FM {name} (coef x100 in vol units per 1 sd, t, half1, half2)"); [print(f"    {a:16s} {b[0]:+7.3f}  t {b[1]:+5.1f}   {b[2]:+7.3f} {b[3]:+7.3f}") for a, b in res.items()]
    return B
