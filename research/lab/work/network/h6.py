from net import *
def rs(x, n, lag=0): return pd.DataFrame(x).rolling(n, min_periods=n - 1).sum().shift(lag).to_numpy("float32") / np.sqrt(n)
def cumfeats(d, e, eg, eh, G):
    sg, H, Gp, av, ts = feats(d, e, eg, eh)
    a21, a5 = (pd.DataFrame(av).rolling(n, min_periods=m).mean().to_numpy("float32") for n, m in ((21, 15), (5, 4)))
    X = {}
    for nm, n, lag, a in (("5", 5, 0, a5), ("21", 16, 5, a21)):
        h_, g_ = rs(H, n, lag), rs(Gp, n, lag)
        X.update({"i" + nm: h_, "g" + nm: g_, "iv" + nm: h_ * a, "gv" + nm: g_ * a, "ni" + nm: neigh(h_, G), "ng" + nm: neigh(g_, G)})
    X["v5"], X["v21"] = a5, a21
    return sg, X
def forecast(sg, X, y, h, burn=252):
    """Walk-forward forecast in return units: coefficients of day s enter only once their h-day outcome is known."""
    T, N = sg.shape; K = list(X); B = np.full((T, len(K)), np.nan); mu = np.full((T, N), np.nan, "float32")
    for t in range(T):
        A = np.stack([X[k][t] for k in K], 1); ok = np.isfinite(A).all(1) & np.isfinite(sg[t])
        if ok.sum() < 100: continue
        a = A[ok].astype("float64"); a = np.clip((a - a.mean(0)) / (a.std(0) + 1e-9), -5, 5)
        past = B[:max(t - h, 0)]; past = past[np.isfinite(past[:, 0])]     # outcome of day s ends at close s+h <= t-1
        if len(past) >= burn:
            m = past.mean(0); se = past.std(0) * np.sqrt(h / len(past)); t2 = (m / se) ** 2
            mu[t, ok] = sg[t, ok] * (a @ (m * t2 / (1 + t2)))
        q = y[t, ok]; g = np.isfinite(q)
        if g.sum() > 100: B[t] = np.linalg.lstsq(np.column_stack([a[g], np.ones(g.sum())]), np.clip(q[g], -8, 8), rcond=None)[0][:-1]
    return mu
def policy(mu, d, so=1.0, sc=0.0):
    c = 2 * np.nan_to_num(d.cost_bps.to_numpy(), nan=12.0) / 1e4
    return al_positions(-(mu / c).astype("float32"), np.ones_like(mu), 0.0, so, sc)
