from net import *
from lab import test
for k in (5, 15):
    d, stk, e, eg, eh = prep(k)
    S, K = ou_scores(e)
    P = al_positions(S, K, 252 / 30 / 252, 1.25, 0.6)
    test(f"H0-AL-pca{k}", book(P, d), d, who="network", hypothesis="Baseline: public PCA+OU s-score reversal; expect gross>0, net<=0")
    if k == 15:
        test("H0-AL-pca15-close", book(P, d), d, who="network", execution="close", hypothesis="Baseline traded at next close")
        S2, K2 = ou_scores(e); top = (d["rank"] if False else d.rank).to_numpy() <= 300
        P2 = al_positions(np.where(top, S2, np.nan), K2, 252 / 30 / 252, 1.25, 0.6)
        test("H0-AL-pca15-top300", book(P2, d), d, who="network", hypothesis="Baseline in the 300 most liquid names")
