from net import *
from lab import test, neutral
import sys
d, stk, e, eg, eh, G = prep(1)
sg, H, Gp, av, ts = feats(d, e, eg, eh)
rs = lambda x, n: pd.DataFrame(x).rolling(n, min_periods=n - 1).sum().to_numpy("float32")
ok = np.isfinite(e) & np.isfinite(sg)
def port(s, sm=10, q=None):
    x = pd.DataFrame(rank_fast(s, ok & np.isfinite(s))).ewm(span=sm, min_periods=1).mean().where(ok)
    return neutral(frame(x.to_numpy(), d).where(ok), d.stocks & ok, q=q)
g21, i21 = rs(Gp, 21), rs(H, 21)
snap, nb, wt = G; rng = np.random.default_rng(3); nb2 = nb.copy()
for s in range(len(nb)):
    live = np.flatnonzero(wt[s].sum(1) > 0); m = np.arange(nb.shape[1]); m[live] = rng.permutation(live); nb2[s] = m[nb[s]]
H5 = "Peers' overnight demand over a month is theme price pressure and reverses"
if "h5" in sys.argv: test("H5-peer-gap21", port(-neigh(g21, G)), d, who="network", hypothesis=H5)
if "h5" in sys.argv: test("H5-placebo-random-graph", port(-neigh(g21, (snap, nb2, wt))), d, who="network", hypothesis="Placebo: random graph, must be zero")
if "h5" in sys.argv: test("H5-peer-intra21", port(-neigh(i21, G)), d, who="network", hypothesis="Contrast: the intraday part should be weaker")

# H3 emergent modes
r = np.nan_to_num(d.ret.to_numpy("float32")); T, N = r.shape
S3 = {a: np.full((T, N), np.nan, "float32") for a in ("emergent", "bulk")}; win, L = 252, 21; st = []; s_ = None
for t in range(win + L, T):
    ix = np.flatnonzero(np.isfinite(e[t]) & np.isfinite(sg[t]))
    if len(ix) < 100: continue
    if t % 5 == 0 or s_ is None:
        w = np.clip(r[t - win - L + 1:t - L + 1], -.25, .25); s_, V, lam = eig_loadings(w, 15); s_ = np.maximum(s_, 1e-3)
    Z = np.clip(r[t - L + 1:t + 1] / s_, -5, 5)
    Y = (Z - (Z @ V) @ (V * (1 - 1 / np.sqrt(lam))).T)[:, ix]; Y /= np.sqrt((Y ** 2).mean() + 1e-9)
    lamS, U = np.linalg.eigh(Y @ Y.T / L); edge = (1 + np.sqrt(len(ix) / L)) ** 2
    P = U.T @ Y; c = U.sum(0)          # mode m: cumulative return c_m, pattern P_m
    up = lamS > edge; st.append((up.sum(), lamS[-1] / edge))
    S3["emergent"][t, ix] = -(c * up) @ P if up.any() else np.nan
    S3["bulk"][t, ix] = -(c * ~up) @ P
print("modes above the MP edge per day", np.mean([x[0] for x in st]), "top/edge quantiles", np.quantile([x[1] for x in st], [.1, .5, .9]))
np.save(CACHE / "emergent.npy", S3["emergent"])
test("H3-emergent-fade", port(S3["emergent"]), d, who="network", hypothesis="Modes that newly appear in the 21-day covariance are basket flows; their price move reverses")
test("H3-placebo-bulk-fade", port(S3["bulk"]), d, who="network", hypothesis="Contrast: the 21-day move outside emergent modes reverses less")

# H4 Hodge on lag-1 cross-covariances
F, C_ = (np.full((T, N), np.nan, "float32") for _ in range(2))
for t in range(win, T):
    ix = np.flatnonzero(np.isfinite(e[t]) & np.isfinite(sg[t]))
    if len(ix) < 100: continue
    w = np.clip(r[t - win:t + 1, ix], -.25, .25); w = (w - w.mean(0)) / (w.std(0) + 1e-6); a, b, z = w[:-1], w[1:], w[-1]
    full = (b.T @ (a @ z) - a.T @ (b @ z)) / win / 2           # A' z with A = antisymmetric part of lag-1 covariance
    phi = (a.T @ b.mean(1) - b.T @ a.mean(1)) / win / 2          # row mean of A
    grad = phi @ z - phi * z.sum()
    F[t, ix], C_[t, ix] = grad, full - grad
test("H4-hodge-gradient", port(F, sm=1), d, who="network", hypothesis="Gradient flow = delayed market beta; small gross, dies on costs")
test("H4-hodge-cyclic", port(C_, sm=1), d, who="network", hypothesis="Cyclic flow = noise at the daily scale; gross zero")
