from net import *
rng = np.random.default_rng(2)
def rs(x, n, lag=0): return pd.DataFrame(x).rolling(n, min_periods=n - 1).sum().shift(lag).to_numpy("float32") / np.sqrt(n)
for k in (1, 15):
    d, stk, e, eg, eh, G = prep(k)
    sg, H, Gp, av, ts = feats(d, e, eg, eh)
    av21 = pd.DataFrame(av).rolling(21, min_periods=15).mean().to_numpy("float32")
    av5 = pd.DataFrame(av).rolling(5, min_periods=4).mean().to_numpy("float32")
    X = {}
    for nm, n, lag, a in (("5d", 5, 0, av5), ("6-21d", 16, 5, av21)):
        h_, g_ = rs(H, n, lag), rs(Gp, n, lag)
        X[f"intra_{nm}"], X[f"gap_{nm}"] = h_, g_
        X[f"intra*vol_{nm}"], X[f"gap*vol_{nm}"] = h_ * a, g_ * a
        X[f"nb_intra_{nm}"], X[f"nb_gap_{nm}"] = neigh(h_, G), neigh(g_, G)
    X["vol5"], X["vol21"] = av5, av21
    for h in (5, 20):
        fama_macbeth(f"H1H2-fm-cum-k{k}-h{h}", X, fwd(e, eh, h) / sg, overlap=h, hyp="Same as H1/H2 with moves accumulated over a week and a month (more power than one-day shocks)")
