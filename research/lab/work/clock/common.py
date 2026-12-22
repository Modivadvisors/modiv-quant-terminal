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
