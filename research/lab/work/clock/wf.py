"""walk-forward pooled ridge from daily cross-products (memory-light)."""
from common import *
def fwd_open(d, H):  # open t+1 -> open t+1+H
    o = (d.px*(d.open/d.close)).ffill(limit=3); return o.shift(-(H+1))/o.shift(-1)-1  # clean index at the open
def walk(feats, y, mask, H, start=504, refit=21, lam=1e-2, window=None):
    """feats dict of frames already cross-sectionally scaled. returns score frame and coef path"""
    M = mask.to_numpy(); Y = y.to_numpy(); F = [f.to_numpy(dtype="float32") for f in feats.values()]; K = len(F); n = len(M)
    XX = np.zeros((n, K, K)); XY = np.zeros((n, K))
    for t in range(n):
        ok = M[t] & np.isfinite(Y[t])
        for f in F: ok = ok & np.isfinite(f[t])
        if ok.sum() < 100: continue
        X = np.stack([f[t][ok] for f in F], 1).astype(float); X -= X.mean(0); yy = Y[t][ok]; yy = yy-yy.mean()
        XX[t] = X.T@X/len(yy); XY[t] = X.T@yy/len(yy)
    cX, cY = XX.cumsum(0), XY.cumsum(0); out = np.full(M.shape, np.nan, dtype="float32"); co = {}
    b = None
    for t in range(start, n):
        if (t-start) % refit == 0:
            e = t-H-2  # targets of day e are complete at open e+1+H <= t-1
            A, B = cX[e].copy(), cY[e].copy()
            if window and e-window > 0: A -= cX[e-window]; B -= cY[e-window]
            nn = max(1, (np.abs(XX[:e+1]).sum((1,2))>0).sum()); A/=nn; B/=nn
            b = np.linalg.solve(A+lam*np.eye(K)*np.trace(A)/K, B); co[mask.index[t]] = b
        s = sum(bi*f[t] for bi, f in zip(b, F)); out[t] = np.where(M[t], s, np.nan)
    return pd.DataFrame(out, mask.index, mask.columns), pd.DataFrame(co, index=list(feats)).T
