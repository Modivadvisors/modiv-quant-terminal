from feat import *
d = load(); eta, w, b, sig = eta_frame(d); m = d.stocks
r = d.ret.sub(d.ret.where(m).mean(axis=1),axis=0); z=r/sig
rng = np.log(d.high/d.low); rs = rng/lagmean(rng,63)
hyp="POST HOC after wrong sign in P2: eta (breadth of participation) positive beyond |move|, abnormal range, volume, vol, reversal, momentum"
r21=d.px/d.px.shift(21)-1; mom=d.px.shift(21)/d.px.shift(252)-1
C=dict(eta=eta, absz=z.abs(), rs=np.log(rs.clip(lower=.05)), w=w, z=z, r21=r21, mom=mom, sig=sig)
for h in (5,21): logged_fm("eta-controls",hyp,fwd(d,h),C,m,h)
f=fwd(d,21)
def two(X): return {k:X[k] for k in X}
logged_fm("eta-controls-top300",hyp+"; Merton: stronger in less-known names",f,C,m&(d.rank<=300),21)
logged_fm("eta-controls-rank600+",hyp+"; Merton: stronger in less-known names",f,C,m&(d.rank>600),21)
C2=dict(C); C2["eta"]=eta.shift(126)
logged_fm("eta-placeboB-lag126","Placebo B: eta from 126 days earlier must be ~0",f,C2,m,21)
# decile means of demeaned forward 21d return, controls removed from eta (one logged diagnostic)
E=eta.where(m); p=E.rank(axis=1,pct=True); y=f.where(m); y=y.sub(y.mean(axis=1),axis=0)
dec={k:round(float(y.where((p>k/10)&(p<=(k+1)/10)).mean(axis=1).mean()*1e4),1) for k in range(10)}
yr=y.where(p>.9).mean(axis=1)-y.where(p<=.1).mean(axis=1)
n=log_trial({"who":"info","name":"eta-deciles","hypothesis":"shape of eta effect","kind":"deciles","sharpe":float("nan"),"result":dec})
print(n,"decile 21d excess bps",dec); print("D10-D1 by year bps",(yr.groupby(yr.index.year).mean()*1e4).round(0).to_dict())
lo=p<=.02
print("lowest eta names on worst... day-of-month concentration", E.where(m).stack().nsmallest(400).reset_index().iloc[:,0].dt.strftime('%Y-%m').value_counts().head(8).to_dict())
