from wf import *
d = load(); m = d.stocks & d.rank.le(600) & d.open.notna() & d.close.notna()
N, D = xs(d.gap, m), xs(d.intra, m); sig = d.ret.rolling(63, min_periods=40).std().shift(1).clip(lower=.005)
n, dd = (N/sig).clip(-5,5), (D/sig).clip(-5,5)
v = np.log(d.volume/d.volume.shift(1).rolling(21, min_periods=15).median()).replace([np.inf,-np.inf],np.nan); va=v.sub(v.where(m).median(axis=1),axis=0).clip(-1.5,1.5)
quiet = n.abs().rolling(3).max() < 1
s = -ew(dd,2)
T("F-quiet-day-reversal", smooth(neutral(s, m&quiet, q=.1),5), d, "day-session moves without an overnight news gap are pressure and reverse in 5 days (E placebo leg traded)")
mv = d.ret["SPY"].rolling(21).std(); hi = (mv > mv.rolling(504,min_periods=252).median()).astype(float)
T("F-quiet-day-reversal-stress", smooth(neutral(s, m&quiet, q=.1).mul(hi,axis=0),5), d, "same, only when market volatility is above its 2-year median (liquidity supply scarce)")
T("G-attention-gap-reversal", smooth(neutral(-ew(n*va,5), m, q=.1),21), d, "overnight moves on heavy volume are attention buying and fade over a month (found in diag, 1 of ~60 coefficients)")
