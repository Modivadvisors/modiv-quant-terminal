from feat import *
import time; t0=time.time()
d = load(); eta, w, b, sig = eta_frame(d); m = d.stocks
etf = d.member & ~d.stocks
print(d.close.shape, d.close.index[[0,-1]], "b by year", b.groupby(b.index.year).mean().round(3).to_dict())
e = eta.where(m); print("eta sd", e.stack().std().round(3), "ac1", e.corrwith(e.shift(1),axis=1).mean().round(3), "ac5", e.corrwith(e.shift(5),axis=1).mean().round(3),"ac21", e.corrwith(e.shift(21),axis=1).mean().round(3), "stocks/day", m.sum(axis=1).mean(), "etf/day", etf.sum(axis=1).mean())
g = np.log(d.close/d.vwap); print("vwap ok:", g.where(m).stack().describe().round(4).to_dict())
r = d.ret.sub(d.ret.where(m).mean(axis=1),axis=0); z = r/sig
a = r.abs()
def cc(x,y): return round(x.where(m).corrwith(y.where(m),axis=1).mean(),3)
print("corr eta with: |z|",cc(eta,z.abs())," w",cc(eta,w)," |close-vwap|",cc(eta,g.abs())," z",cc(eta,z)," log price",cc(eta,np.log(d.close)))
X1 = dict(z=z, w=w, zw=z*w, eta=eta, z_eta=z*eta)
hyp="P1: slope of future return on r*eta is negative beyond r, volume and r*volume; eta alone negative (P2)"
for h in (1,5,21): logged_fm("P1-fm", hyp, fwd(d,h), X1, m, h)
s21 = eta.rolling(21,min_periods=15).mean(); wbar = w.rolling(21,min_periods=15).mean(); r21=d.px/d.px.shift(21)-1; r5=d.px/d.px.shift(5)-1
X2 = dict(eta21=s21, w21=wbar, r21=r21, r5=r5, sig=sig)
for h in (5,21): logged_fm("P2-fm","P2: persistent rise in fragmentation (21d mean eta) predicts lower returns beyond volume, reversal, vol",fwd(d,h),X2,m,h)
logged_fm("P1-fm-ETF placebo","Placebo A: r*eta slope ~0 in ETFs",fwd(d,5),X1,etf,5)
print(time.time()-t0)
