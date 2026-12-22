from wf import *
import hh, sys
d=load(); R,days,syms=hh.build(days=d.close.index); S=list(syms); etf=d.meta["etf"].astype(bool).reindex(S).to_numpy()
V=R["volume"]; early=np.nanmedian(np.nansum(V[:,7:],1)/np.nansum(V,1),1)<.12; print(len(S),"names; early closes",early.sum(),[str(x)[:10] for x in days[early]][:4])
O,C=R["open"].astype(float),R["close"].astype(float); r=C/O-1; r[:, 1:]=C[:,1:]/C[:,:-1]-1; r[early,7:]=np.nan
r=np.where(np.abs(r)<.25,r,np.nan); sp=S.index("SPY"); st=~etf
x=r-np.nanmedian(r[:,:,st],axis=2,keepdims=True)                      # excess of the median stock, slot by slot
sd=pd.DataFrame(np.nanstd(x,axis=1)).rolling(21,min_periods=10).mean().shift(1).to_numpy()[:,None,:]; e=np.clip(x/sd,-4,4)[:,:,st]
DF=lambda a: pd.DataFrame(a,days,np.array(S)[st])
mk=d.stocks[DF(e[:,0]).columns]&d.rank[DF(e[:,0]).columns].le(300)
# H1 same-slot continuation v. adjacent slot (bps per 1 sd, day-clustered)
out={}; xb=x[:,:,st]*1e4; M=mk.to_numpy()[:,None,:]
for lag in (1,2,3,5):
    for sh in (-1,0,1):
        rows=[]
        for g,sl in (("open",[0]),("mid",range(1,12)),("last",[12]),("all",range(13))):
            q=[]
            for s in sl:
                if 0<=s+sh<13: q.append(np.where(M[lag:,0],e[:-lag,s+sh]*xb[lag:,s],np.nan))
            if q: day=np.nanmean(np.stack(q,1),axis=(1,2)); out[f"lag{lag}|shift{sh}|{g}"]=[float(np.nanmean(day)),float(nw(day,5))]; rows.append(f"{g} {np.nanmean(day):5.2f} (t {nw(day,5):4.1f})")
        print("lag",lag,"slot shift",sh,"; ".join(rows))
desc("H1-same-slot-continuation","Heston et al.: same half hour continues day to day, neighbouring half hours do not (placebo)",out)
# H2 closing pressure
rest=np.nansum(e[:,:12],1)/np.sqrt(12); L=e[:,12]; b=np.nansum(rest*L)/np.nansum(rest**2*np.isfinite(L)); res=DF(L-0*rest); print("last v rest-of-day slope",round(b,3), "(end-of-day reversal if <0)")
q=.2
T("H2-fade-last-half-hour-1d", neutral(-res,mk,q=q), d, "closing flow is price-insensitive: fade the last half hour from the next open, hold 1 day")
T("H2-fade-last-half-hour-5d", smooth(neutral(-res.fillna(0).rolling(3).sum(),mk,q=q),5), d, "same, 3-day sum, hold 5 days")
# H3 programme signature
def sig(shift):
    a=e; p=np.full(a.shape,np.nan); 
    if shift==0: p[1:]=a[1:]*a[:-1]
    else: p[1:,1:]=a[1:,1:]*a[:-1,:-1]
    return DF(np.nanmean(p,1)).rolling(5,min_periods=4).mean()
R5=DF(np.nansum(e,1)).rolling(5).sum()
for nm,sf in (("H3-programme-signature",0),("H3-placebo-shifted-clock",1)):
    c=sig(sf); T(nm, smooth(neutral(c.rank(axis=1,pct=True).sub(.5)*np.sign(R5)*R5.abs().rank(axis=1,pct=True),mk,q=q),5), d, "a live split order (same-slot autocovariance) continues the 5-day move, a dead one reverses; placebo shifts the clock one bar")
# H4 which part of the day bounces, equity ETFs
E=[s for s in ("SPY","QQQ","IWM","EEM","XLF","EFA","XLE","DIA") if s in S]; ix=[S.index(s) for s in E]; o=(d.px*(d.open/d.close))[E]
def Z(a): a=pd.DataFrame(a[:,ix],days,E); return a.fillna(0).rolling(5).sum()/(a.rolling(252,min_periods=120).std().shift(1)*np.sqrt(5))
F={"night":Z(d.gap[S].to_numpy()),"open30":Z(np.nansum(r[:,:1],1)),"midday":Z(np.nansum(r[:,1:11],1)),"lasthour":Z(np.nansum(r[:,11:],1))}
import statsmodels.api as sm; out={}
for H in (5,10):
    y=(o.shift(-H-1)/o.shift(-1)-1)*1e4; X=pd.concat({k:v.clip(upper=0).stack() for k,v in F.items()},axis=1); X["night_up_x_day"]=((F["night"]>0)*(F["midday"]+F["lasthour"]).clip(upper=0)).stack(); j=pd.concat([y.stack().rename("y"),X],axis=1).dropna()
    g=j.groupby(level=0).mean(); f=sm.OLS(g.y,sm.add_constant(g.drop(columns="y"))).fit(cov_type="HAC",cov_kwds={"maxlags":H+3}); print("H4",E,H,"bps per sd of FALL (negative = bounce):",f.params.round(1).to_dict(),"t",f.tvalues.round(1).to_dict()); out[H]=[*f.params,*f.tvalues]
desc("H4-day-leg-split","forced day selling: the bounce comes from midday and last hour falls, not the open or night",out)
