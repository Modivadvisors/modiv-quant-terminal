from feat import *
d=load(); eta,w,b,sig=eta_frame(d); m=d.stocks
r=d.ret.sub(d.ret.where(m).mean(axis=1),axis=0); z=r/sig
# portfolio form of the post-hoc eta effect: slow, so costs have a chance
e=eta.where(m); sm=e.ewm(halflife=10,min_periods=10,ignore_na=True).mean().where(m)
H="POST HOC (P2 sign reversed): rising breadth of participation (eta) predicts higher returns; portfolio form"
R=test("eta-ewm10-rank",neutral(sm,m),d,"info",H); print(R["betas"],gates(R))
R=test("eta-ewm10-rank-top300",neutral(sm,m&(d.rank<=300)),d,"info",H); print(R["betas"])
# common block days (index rebalances), detected point-in-time from trade size alone
ats=np.log((d.volume/good_trades(d)).where(m).median(axis=1)); x=ats-ats.rolling(21,min_periods=10).median().shift(1); reb=x>.25
print("rebalance-like days",int(reb.sum()))
block=(-eta).clip(lower=0)*np.exp(w).clip(upper=20)   # excess volume that came in blocks
hyp="Rival story declared before testing: on common block days (index rebalances) the flow is uninformed, so the move reverses in proportion to block volume"
X=dict(z=z,blk=block,z_blk=z*block)
for h in (1,5): 
    logged_fm("rebal-day-reversal",hyp,fwd(d,h),X,m&np.broadcast_to(reb.to_numpy()[:,None],m.shape),h)
logged_fm("other-day-blocks","P1 cleaned: off rebalance days, moves on idiosyncratic block volume continue (z_blk>0)",fwd(d,5),X,m&~np.broadcast_to(reb.to_numpy()[:,None],m.shape),5)
# information events from volume and move alone, drift by who traded
ev=(z.abs()>3)&(w>0.7)&m; pe=eta.where(ev); q=pe.rolling(1).mean()
thr=pe.stack().groupby(level=0).median().rolling(63,min_periods=20).median().shift(1).reindex(d.close.index).ffill()
hi=ev&pe.gt(thr,axis=0); lo=ev&pe.le(thr,axis=0); out={}
for h in (1,5,21,42):
    f=fwd(d,h); f=f.sub(f.where(m).mean(axis=1),axis=0)*np.sign(z)
    for k,mm in (("crowd",hi),("block",lo)):
        dm=f.where(mm).stack().clip(-.5,.5); day=dm.groupby(level=0).mean()
        out[f"{k}_{h}"]=(round(dm.mean()*1e4,1),round(float(nw_t(day,h)),2),len(dm))
    for sgn,name in ((1,"up"),(-1,"dn")):
        for k,mm in (("crowd",hi),("block",lo)):
            dm=f.where(mm&(np.sign(z)==sgn)).stack().clip(-.5,.5); out[f"{k}_{name}_{h}"]=(round(dm.mean()*1e4,1),round(float(nw_t(dm.groupby(level=0).mean(),h)),2),len(dm))
n=log_trial({"who":"info","name":"event-drift-by-eta","hypothesis":"(c)/P1 for large events |z|>3, w>0.7: drift continues after block-driven, reverses after crowd-driven events","kind":"event_study","sharpe":float("nan"),"result":out})
print("trial",n); [print(k,v) for k,v in out.items()]
