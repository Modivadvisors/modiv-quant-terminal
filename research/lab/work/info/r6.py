from feat import *
d=load(); m=d.stocks; eta,w,b,sig=eta_frame(d); x=common_block(d); reb=x>.25
def resid(mask): return d.ret.sub(d.ret.where(mask).mean(axis=1),axis=0)
z=resid(m)/sig
# one-day effect: dose and tradability
sl=fm(fwd(d,1),dict(z=z),m)["z"]*1e4
g=sl.groupby(pd.cut(x,[-9,0,.1,.25,.45,9])).agg(['mean','count','std']); g['t']=g['mean']/g['std']*g['count']**.5
sh={k:(round(sl[reb.shift(k,fill_value=False).astype(bool)].mean(),1),round(nw_t(sl[reb.shift(k,fill_value=False).astype(bool)],1),2)) for k in (-5,-1,0,1,5)}
n=log_trial({"who":"info","name":"blockday-dose-h1","hypothesis":"R1/R2 at one day","kind":"dose","sharpe":float("nan"),"result":{"dose":{str(k):v for k,v in g['mean'].to_dict().items()},"shift":sh}})
print("trial",n); print(g.round(2)); print("shift",sh)
R=test("blockday-rev-h1-q10-top600",event_weights(d,-z,reb,1,mask=m&(d.rank<=600),q=.1),d,"info","one-day reversal after common block days, tails, liquid names: does it pay the round trip?")
def feats(mask):
    zz=(resid(mask)/sig).clip(-6,6); late=np.log(d.close/d.vwap.where(d.vwap>0)); late=late.sub(late.where(mask).mean(axis=1),axis=0)/sig
    E=eta.sub(eta.where(mask).mean(axis=1),axis=0); xp=x.clip(lower=0).fillna(0)
    return dict(z=zz,w=w,eta=E,late=late,z_w=zz*w,z_eta=zz*E,z_x=zz.mul(xp,axis=0),blk=(-E).clip(lower=0)*np.exp(w).clip(upper=20),eta10=E.rolling(10,min_periods=7).mean())
def combo(mask,win=504,hl=5):
    X=feats(mask); k="s" if mask is m else "e"
    if k not in cache: cache[k]=fm(fwd(d,5),X,mask)
    S=cache[k]
    B=S.shift(6).rolling(win,min_periods=win//2).mean()
    f=0.
    for c in X:
        v=X[c].where(mask); v=((v.sub(v.mean(axis=1),axis=0)).div(v.std(axis=1)+1e-12,axis=0)).clip(-4,4)
        f=f+v.mul(B[c],axis=0).fillna(0) if c=="z_x" else f+v.mul(B[c],axis=0)
    return f.ewm(halflife=hl,min_periods=5,ignore_na=True).mean().where(mask), S
cache={}
H="Section 6: one linear Kyle filter over move, volume, fragmentation, late pressure and common blocks predicts 5-day returns"
etf=d.member&~m
f,S=combo(m); print("slopes bps t:",{c:(round(S[c].mean()*1e4,1),round(float(nw_t(S[c],5)),1)) for c in S})
def show(R): print("   betas",R["betas"],gates(R))
show(test("kyle-filter",neutral(f,m),d,"info",H))
show(test("kyle-filter-top300",neutral(f,m&(d.rank<=300)),d,"info",H+"; liquid names"))
show(test("kyle-filter-win252",neutral(combo(m,252)[0],m),d,"info",H+"; flatness"))
show(test("kyle-filter-hl10",neutral(combo(m,504,10)[0],m),d,"info",H+"; flatness"))
show(test("kyle-filter-etf-placebo",neutral(combo(etf)[0],etf),d,"info","Placebo A: the filter must give ~0 in ETFs"))
