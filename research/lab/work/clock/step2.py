from wf import *
d = load(); m = d.stocks & d.rank.le(600) & d.open.notna() & d.close.notna()
N, D = xs(d.gap, m), xs(d.intra, m); sig = d.ret.rolling(63, min_periods=40).std().shift(1).clip(lower=.005)
n, dd = (N/sig).clip(-5,5), (D/sig).clip(-5,5); H=5
y = (xs(fwd_open(d,H), m, .5)/sig).clip(-8,8)
feats = {f"{k}{h}": z(ew(v,h),m) for k,v in (("N",n),("D",dd)) for h in (1,5,21)}
s, co = walk(feats, y, m, H)
T("relay-A-top600-clean", smooth(neutral(s,m,q=.1),5), d, "Relay A rerun on the clean panel")
E_ = m & d.ret.notna()
me = d.member & d.meta["etf"].astype(bool).reindex(d.member.columns).to_numpy() & d.open.notna() & d.close.notna()
Ne, De = xs(d.gap, me), xs(d.intra, me); out={}
for H in (1,5):
    t = fm({"N1":z(Ne/sig,me),"D1":z(De/sig,me),"N21":z(ew(Ne/sig,21),me),"D21":z(ew(De/sig,21),me)}, xs(fwd_open(d,H),me,.5), me, H+2); print("ETF",H); print(t.to_string()); out[H]=t.to_dict("index")
desc("relay-A4-placebo-ETF", "slot kernels on ETFs should be zero", out)
# E verdict on news
v = np.log(d.volume/d.volume.shift(1).rolling(21, min_periods=15).median()).replace([np.inf,-np.inf],np.nan)
g = (N/sig); r = (D/sig); ev = m & (g.abs()>3)
print("events/day", ev.sum(axis=1).mean()); out={}
for H in (1,5,10,21,42):
    Y = xs(fwd_open(d,H), m, .5)
    for nm, mk in (("gap3",ev),("nogap",m&(g.abs()<1))):
        k = mk & Y.notna(); yy = Y.where(k).stack(); rr = r.clip(-4,4).where(k).stack().reindex(yy.index); gg = np.sign(g).where(k).stack().reindex(yy.index); vv = v.where(k).stack().reindex(yy.index)
        X = np.column_stack([np.ones(len(yy)), rr, gg]); b,*_ = np.linalg.lstsq(X, yy, rcond=None); e = yy - X@b
        day = yy.index.get_level_values(0); S = pd.DataFrame(X*e.to_numpy()[:,None]).groupby(day).sum()
        c = S.T@S
        for L in range(1,H+1): q = S.iloc[L:].to_numpy().T@S.iloc[:-L].to_numpy(); c = c + (1-L/(H+1))*(q+q.T)
        XI = np.linalg.inv(X.T@X); se = np.sqrt(np.diag(XI@c.to_numpy()@XI)); out[f"{nm}|{H}"]=[float(x) for x in np.r_[b*1e4,b/se]]
        print(nm, H, len(yy), "bps: day %.1f (t %.1f)  gapsign %.1f (t %.1f)" % (b[1]*1e4, b[1]/se[1], b[2]*1e4, b[2]/se[2]))
desc("verdict-E-events", "after a 3 sd gap the day-session return continues; without a gap it does not", out)
