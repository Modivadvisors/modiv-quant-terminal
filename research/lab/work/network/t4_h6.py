from h6 import *
from lab import test, neutral
HY = "H6: walk-forward mix of all residual features, open only when the forecast pays its own round trip"
for k in (15, 1):
    d, stk, e, eg, eh, G = prep(k); sg, X = cumfeats(d, e, eg, eh, G)
    for h in (5, 20):
        mu = forecast(sg, X, fwd(e, eh, h) / sg, h); np.save(CACHE / f"mu_{k}_{h}.npy", mu)
        P = policy(mu, d); print(f"k={k} h={h} median |mu| {np.nanmedian(np.abs(mu))*1e4:.1f} bps, names held {np.abs(P).sum(1)[600:].mean():.0f}, net {P.sum(1)[600:].mean():.0f}")
        test(f"H6-k{k}-h{h}", book(P, d), d, who="network", hypothesis=HY)
