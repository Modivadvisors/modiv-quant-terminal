"""One pre-registered replication of rule I4 (last-hour selling in index ETFs) on eight unseen ETFs. See notes/clock.md section 6.
Written independently of work/clock. `python i4rep.py old` first reproduces the original six (0.71) to show that the two versions agree."""
import sys; sys.path.insert(0,"../.."); import numpy as np, pandas as pd, lab, statsmodels.api as sm
OLD="SPY QQQ IWM EEM XLF EFA".split(); NEW="DIA VOO XLE XLK XLV XLI XLU FXI".split(); E=OLD if sys.argv[1]=="old" else NEW
d=lab.load(); days=d.close.index; names=(lab.ROOT/"liquid_intraday.txt").read_text().split(); L={};M={}
for s in dict.fromkeys(E+["SPY"]):
    x=pd.read_parquet(lab.ROOT/f"halfhour/{names.index(s):04d}.parquet"); assert set(x.symbol)=={s}
    t=x.ts.dt.tz_convert("America/New_York"); x["day"]=t.dt.tz_localize(None).dt.normalize(); x["slot"]=(t.dt.hour*60+t.dt.minute-570)//30
    x=x[x.slot.between(0,12)&(x.day<=lab.DEV_END)] if hasattr(lab,"DEV_END") else x[x.slot.between(0,12)&(x.day<="2023-12-31")]
    c=x.pivot_table(index="day",columns="slot",values="close",aggfunc="last").reindex(index=days,columns=range(13)); v=x.pivot_table(index="day",columns="slot",values="volume",aggfunc="sum").reindex(index=days,columns=range(13))
    r=c.pct_change(axis=1,fill_method=None).where(lambda q:q.abs()<.25); early=v.loc[:,8:].sum(axis=1)/v.sum(axis=1)<.08; r.loc[early,7:]=np.nan
    L[s]=r[[11,12]].sum(axis=1); M[s]=r[list(range(1,11))].sum(axis=1)
Z=lambda a:(lambda q:q.fillna(0).rolling(5).sum()/(q.rolling(252,min_periods=120).std().shift(1)*5**.5))(pd.DataFrame(a))
zl,zm=Z(L),Z(M); o=d.px*(d.open/d.close); fwd=(o.shift(-1)/o-1)           # open to next open
def book(z,cols): c=(z[cols]<-1).astype(float)/len(cols); return c.rolling(5,min_periods=1).mean()
def pooled(z,cols):
    h=(z[cols]<-1).astype(float).rolling(5,min_periods=1).mean().shift(1).fillna(0); f=fwd[cols]; f=(f-f.mean())*1e4
    n=h.sum(axis=1); y=(h*f).sum(axis=1)[n>0]; n=n[n>0]                    # cluster by date, days weighted by positions held
    m=y.sum()/n.sum(); u=(y-m*n); k=u.reindex(days).fillna(0).to_numpy(); s=k@k+2*sum((1-j/6)*(k[j:]@k[:-j]) for j in range(1,6)); return m,m/(s**.5/n.sum()),int((n>0).sum())
print(E); print("last hour: bps per held day over the ETF's average day, t, days:",[round(q,2) for q in pooled(zl,E)]," midday placebo:",[round(q,2) for q in pooled(zm,E)])
each={s:(round(pooled(zl,[s])[0],1),round(pooled(zm,[s])[0],1)) for s in E}; print("per ETF (last hour, midday):",each,"last hour wins in",sum(a>b for a,b in each.values()),"of",len(E))
tag="I4-reproduction-six" if sys.argv[1]=="old" else "I4-REPLICATION-eight-new-ETFs"
r=lab.test(tag,book(zl,E),d,who="head",hypothesis="pre-registered in notes/clock.md section 6" if E==NEW else "independent rewrite of I4 on the original six"); print("   betas",r["betas"])
p=lab.test(tag+"-placebo-midday",book(zm,E),d,who="head",hypothesis="placebo")
if E==NEW:
    y=fwd[E].mul((zl[E]<-1).astype(float).rolling(5,min_periods=1).mean().shift(1)).mean(axis=1).fillna(0); X=pd.DataFrame({"mkt":fwd["SPY"],"spy_i4":fwd["SPY"]*(zl["SPY"]<-1).astype(float).rolling(5,min_periods=1).mean().shift(1)}).fillna(0)
    f=sm.OLS(y*1e4,sm.add_constant(X*1e4)).fit(cov_type="HAC",cov_kwds={"maxlags":5}); print("beyond SPY's own signal: bps/day",round(f.params["const"],2),"t",round(f.tvalues["const"],2),"| loading on SPY's I4",round(f.params["spy_i4"],2))
