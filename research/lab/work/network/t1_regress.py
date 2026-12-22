from net import *
rng = np.random.default_rng(1)
for k in (15, 1):
    d, stk, e, eg, eh, G = prep(k)
    sg, H, Gp, av, ts = feats(d, e, eg, eh)
    X = {"own_intra": H, "own_gap": Gp, "intra*vol": H * av, "gap*vol": Gp * av, "intra*size": H * ts, "gap*size": Gp * ts, "vol": av, "size": ts}
    if k == 1:
        NH, NG = neigh(H, G), neigh(Gp, G)
        X.update({"nb_intra": NH, "nb_gap": NG, "nb_intra*ownvol": NH * av, "nb_gap*ownvol": NG * av})
        snap, nb, wt = G; perm = rng.permutation(e.shape[1])
        # placebo: relabel nodes among names alive that day by using a random neighbour list of another live name
        nb2 = nb.copy()
        for s in range(len(nb)):
            live = np.flatnonzero(wt[s].sum(1) > 0); m = np.arange(nb.shape[1]); m[live] = rng.permutation(live); nb2[s] = m[nb[s]]
        X["PLACEBO_nb_intra"], X["PLACEBO_nb_gap"] = neigh(H, (snap, nb2, wt)), neigh(Gp, (snap, nb2, wt))
    for h in (1, 5, 20):
        y = fwd(e, eh, h) / sg
        fama_macbeth(f"H1H2-fm-k{k}-h{h}", X, y, overlap=h, hyp="Intraday, normal-volume residual moves revert; gap/heavy-volume ones do not; neighbours' information moves spill over (k=1)")
