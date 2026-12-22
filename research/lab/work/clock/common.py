import os, sys
os.environ.setdefault("OMP_NUM_THREADS","1"); os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
sys.path.insert(0, "/home/user/modiv-quant-terminal/research/lab")
import numpy as np, pandas as pd, lab
from lab import load, neutral, test, gates
def xs(r, mask, clip=0.15):
    """excess of the cross-sectional median, winsorised, only where in the universe"""
    r = r.where(mask).clip(-clip, clip)
    return r.sub(r.median(axis=1), axis=0)
def ew(x, hl):  # EWMA sum-like (missing = 0)
    return x.fillna(0).ewm(halflife=hl, adjust=False).mean()
def z(x, mask):
    x = x.where(mask); return x.sub(x.mean(axis=1), axis=0).div(x.std(axis=1), axis=0).clip(-4, 4)
def smooth(w, k):  # overlapping k-day holding
    return w.rolling(k, min_periods=1).mean() if k > 1 else w
def T(name, w, d, hyp, ex="open", **kw):
    r = test(name, w, d, who="clock", hypothesis=hyp, execution=ex, **kw)
    print("    gates:", gates(r) or "PASS", "| betas", r.get("betas")); sys.stdout.flush()
    return r

def desc(name, hyp, table, looks=None):
    """descriptive regressions / correlations also go on the ledger (sharpe = nan)"""
    n = lab.log_trial({"who":"clock","name":name,"hypothesis":hyp,"execution":"none","descriptive":True,"sharpe":float("nan"),"looks":looks or max(1,len(table)),"table":table}); print(f"[trial {n}] {name} (descriptive)")
def nw(x, L):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; e = x-x.mean(); v = e@e
    for k in range(1, L+1): v += 2*(1-k/(L+1))*(e[k:]@e[:-k])
    return x.mean()/np.sqrt(v)*len(x)
def fm(feats, y, mask, L):
    """Fama-MacBeth: mean coefficient (bps per 1 sd) and Newey-West t, full and by half"""
    F = [f.to_numpy() for f in feats.values()]; Y = y.to_numpy(); M = mask.to_numpy(); B = []
    for t in range(130, len(M)):
        ok = M[t] & np.isfinite(Y[t])
        for f in F: ok = ok & np.isfinite(f[t])
        if ok.sum() < 60: B.append([np.nan]*len(F)); continue
        X = np.column_stack([np.ones(ok.sum())]+[f[t][ok] for f in F]); B.append(np.linalg.lstsq(X, Y[t][ok], rcond=None)[0][1:])
    B = np.array(B); h = len(B)//2
    return pd.DataFrame({"bps": np.nanmean(B,0)*1e4, "t": [nw(b,L) for b in B.T], "t1": [nw(b,L) for b in B[:h].T], "t2": [nw(b,L) for b in B[h:].T]}, index=list(feats)).round(2)
