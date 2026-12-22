from h6 import *
from lab import test, neutral
d, stk, e, eg, eh, G = prep(15)
sg = pd.DataFrame(e).clip(-.25, .25).rolling(63, min_periods=40).std().shift(1).to_numpy("float32")
s5 = -pd.DataFrame(np.clip(e / sg, -5, 5)).rolling(5, min_periods=4).sum().to_numpy("float32")
ok = np.isfinite(s5)
x = pd.DataFrame(rank_fast(s5, ok)).ewm(span=3).mean().where(ok).to_numpy()
base = neutral(frame(x, d).where(ok), d.stocks & ok, q=0.1)
disp = pd.Series(np.nanstd(np.clip(e, -.25, .25), 1), d.close.index).rolling(10).mean(); med = disp.rolling(252, min_periods=126).median()
hot = (disp / med - 1).clip(0, 1).fillna(0); cold = (disp < med).astype(float)
print("mean hot gross", hot.mean(), hot.groupby(hot.index.year).mean().round(2).to_dict())
HY = "H7: residual reversal pays only when liquidity is scarce (high residual dispersion)"
test("H7-resid-rev-always", base, d, who="network", hypothesis=HY + "; unconditional reference")
test("H7-resid-rev-hot", base.mul(hot, axis=0), d, who="network", hypothesis=HY)
test("H7-resid-rev-cold", base.mul(cold, axis=0), d, who="network", hypothesis="Contrast: calm times, expect zero gross")
P = policy(np.load(CACHE / "mu_15_20.npy"), d)
test("H6-k15-h20-long-SPYhedge", book(np.maximum(P, 0), d), d, who="network", hypothesis="Long leg hedged with the index ETF only: how much alpha survives")
n = pd.Series(np.maximum(P, 0).sum(1)).rolling(21, min_periods=1).mean().clip(lower=20).to_numpy()
lo = np.maximum(P, 0) / n[:, None]; lo /= np.maximum(lo.sum(1), 1)[:, None]
test("H6-k15-h20-long-only", frame(lo, d), d, who="network", hypothesis="Long-only tilt of the H6 book; alpha t must carry it, not the market")
