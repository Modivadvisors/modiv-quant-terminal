from feat import *
d=load(); m=d.stocks
r=d.ret.sub(d.ret.where(m).mean(axis=1),axis=0); sig=d.ret.rolling(63,min_periods=40).std().shift(1); z=r/sig
x=common_block(d); reb=x>.25
idx=x.index; ev=idx[reb]; print("events",len(ev),[str(t.date()) for t in ev])
H="Common block days (median trade size jump) carry mandated flow, so the day's residual move reverses within ~5 sessions"
def show(R): print("   beta",R.get("betas"),"exp",round(R["exposure"],2),"gates",gates(R))
R=test("blockday-rev-h5",event_weights(d,-z,reb,5),d,"info",H); show(R)
s=R["series"]["net"]; pos=np.flatnonzero(reb.to_numpy())
pe=pd.Series([s.iloc[i+1:i+7].sum()*1e4 for i in pos],index=ev); print("   per-event net bps mean",pe.mean().round(1),"t",round(pe.mean()/pe.std()*len(pe)**.5,2),"share>0",(pe>0).mean().round(2),"by month",pe.groupby(pe.index.month).agg(['mean','count']).round(0).T.to_dict('list'))
for k in (-5,5):
    R=test(f"blockday-placebo-shift{k:+d}",event_weights(d,-z,reb.shift(k,fill_value=False).astype(bool),5),d,"info","R2 placebo: same rule moved %+d sessions must give ~0"%k)
# R1 dose, R3 late part vs early part, all stock-days
xx=np.broadcast_to(x.clip(lower=0).fillna(0).to_numpy()[:,None],m.shape)
late=np.log(d.close/d.vwap.where(d.vwap>0)); late=late.sub(late.where(m).mean(axis=1),axis=0)/sig; early=z-late
b1=np.broadcast_to(reb.to_numpy()[:,None],m.shape)
logged_fm("blockday-late-vs-early","R3: close-vs-VWAP part reverses more than the rest",fwd(d,5),dict(late=late,early=early),m&b1,5)
sl=fm(fwd(d,5),dict(z=z),m)["z"]*1e4
bins=pd.cut(x,[-9,0,.1,.25,.45,9]); dose=sl.groupby(bins).agg(['mean','count','std']); dose['t']=dose['mean']/dose['std']*dose['count']**.5
n=log_trial({"who":"info","name":"blockday-dose","hypothesis":"R1: reversal slope grows with x_t","kind":"dose","sharpe":float("nan"),"result":{str(k):v for k,v in dose['mean'].to_dict().items()}}); print("trial",n); print(dose.round(2))
