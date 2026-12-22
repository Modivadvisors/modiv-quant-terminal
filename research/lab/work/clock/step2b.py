from wf import *
d = load(); m = d.stocks & d.rank.le(600) & d.open.notna() & d.close.notna()
N, D = xs(d.gap, m), xs(d.intra, m); sig = d.ret.rolling(63, min_periods=40).std().shift(1).clip(lower=.005)
n, dd = (N/sig).clip(-5,5), (D/sig).clip(-5,5); 
# E verdict on news
v = np.log(d.volume/d.volume.shift(1).rolling(21, min_periods=15).median()).replace([np.inf,-np.inf],np.nan)
g = (N/sig); r = (D/sig); ev = m & (g.abs()>3)
print("events/day", ev.sum(axis=1).mean()); out={}
for H in (1,5,10,21,42):
    Y = xs(fwd_open(d,H), m, .5)
    for nm, mk in (("gap3",ev),("nogap",m&(g.abs()<1))):
        k = mk & Y.notna() & r.notna() & g.notna(); yy = Y.where(k).stack().dropna(); rr = r.clip(-4,4).where(k).stack().dropna().reindex(yy.index); gg = np.sign(g).where(k).stack().dropna().reindex(yy.index)
        X = np.column_stack([np.ones(len(yy)), rr, gg]); b,*_ = np.linalg.lstsq(X, yy, rcond=None); e = yy - X@b
        day = yy.index.get_level_values(0); S = pd.DataFrame(X*e.to_numpy()[:,None]).groupby(day).sum()
        c = S.T@S
        for L in range(1,H+1): q = S.iloc[L:].to_numpy().T@S.iloc[:-L].to_numpy(); c = c + (1-L/(H+1))*(q+q.T)
        XI = np.linalg.inv(X.T@X); se = np.sqrt(np.diag(XI@c.to_numpy()@XI)); out[f"{nm}|{H}"]=[float(x) for x in np.r_[b*1e4,b/se]]
        print(nm, H, len(yy), "bps: day %.1f (t %.1f)  gapsign %.1f (t %.1f)" % (b[1]*1e4, b[1]/se[1], b[2]*1e4, b[2]/se[2]))
desc("verdict-E-events", "after a 3 sd gap the day-session return continues; without a gap it does not", out)
