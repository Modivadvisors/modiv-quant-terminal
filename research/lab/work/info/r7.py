from feat import *
d=load(); m=d.stocks; etf=d.member&~m; eta,w,b,sig=eta_frame(d); x=common_block(d); reb=(x>.25)
def filt(mask,win=504,hl=5):
    r=d.ret.sub(d.ret.where(mask).mean(axis=1),axis=0); zz=(r/sig).clip(-6,6)
    late=np.log(d.close/d.vwap.where(d.vwap>0)); late=late.sub(late.where(mask).mean(axis=1),axis=0)/sig
    E=eta.sub(eta.where(mask).mean(axis=1),axis=0)
    X=dict(z=zz,w=w,eta=E,late=late,z_w=zz*w,z_eta=zz*E,blk=(-E).clip(lower=0)*np.exp(w).clip(upper=20),eta10=E.rolling(10,min_periods=7).mean())
    S=fm(fwd(d,5),X,mask); assert S.abs().max().max()<1, "slopes exploded"
    B=S.where(~reb).shift(6).rolling(win,min_periods=win//2).mean()          # ordinary days
    zb=S["z"].where(reb).shift(6).expanding(min_periods=1).mean().ffill()     # move slope on block days, all past ones
    nb=reb.shift(6,fill_value=False).cumsum()
    B["z"]=B["z"].where(~(reb&(nb>=6)),zb)
    f=0.
    for c in X:
        v=X[c].where(mask); v=((v.sub(v.mean(axis=1),axis=0)).div(v.std(axis=1)+1e-12,axis=0)).clip(-4,4); f=f+v.mul(B[c],axis=0)
    return f.ewm(halflife=hl,min_periods=5,ignore_na=True).mean().where(mask),S
H="Section 6 (z_x bug fixed): one linear Kyle filter over move, volume, fragmentation, late pressure and common blocks predicts 5-day returns"
def show(R): print("   betas",R["betas"],gates(R))
f,S=filt(m); print("slopes bps,t:",{c:(round(float(S[c].mean()*1e4),1),round(float(nw_t(S[c],5)),1)) for c in S})
show(test("kyle-filter-fixed",neutral(f,m),d,"info",H))
show(test("kyle-filter-fixed-top300",neutral(f,m&(d.rank<=300)),d,"info",H+"; liquid names"))
show(test("kyle-filter-fixed-etf-placebo",neutral(filt(etf)[0],etf),d,"info","Placebo A for the fixed filter: ~0 in ETFs"))
G="POST HOC eta effect: "
def sm(hl,mask): return eta.where(mask).ewm(halflife=hl,min_periods=10,ignore_na=True).mean().where(mask)
show(test("eta-ewm20-rank-top300",neutral(sm(20,m),m&(d.rank<=300)),d,"info",G+"flatness of smoothing"))
show(test("eta-ewm10-etf-placebo",neutral(sm(10,etf),etf),d,"info",G+"must be ~0 in ETFs"))
