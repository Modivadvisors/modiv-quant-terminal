from sim import *
from m3 import vix
V=pd.read_parquet(O/'volidx.parquet').loc[:END]; F=pd.read_parquet(O/'fred.parquet').loc[:END]
def ew(a,lam=.94): return (RET[a]**2).where(RET[a].notna()).ewm(alpha=1-lam,min_periods=42).mean()*252
def norm(f,cap=1.5): return (f/f.expanding(252).mean()).clip(upper=cap)
def variants(a,iv,lam=.94):
    v=ew(a,lam); iv2=(iv.reindex(CL.index).ffill(limit=3)/100)**2
    return {'kelly':norm(iv2/v),'mm':norm(1/v),'iv2':norm(iv2),'hold':pd.Series(1.,CL.index).where(v.notna())}
def pre(w,step=.10):   # trade only when the target moves by more than 10% of the position
    x=w.to_numpy(); o=np.zeros(len(x)); cur=0.
    for i,t in enumerate(x):
        if np.isfinite(t) and abs(t-cur)>step: cur=t
        o[i]=cur
    return pd.Series(o,w.index)
if __name__=='__main__':
    H='M8 option-implied Kelly'
    IV={'SPY':vix,'GLD':V['^GVZ'],'USO':V['^OVX'],'EEM':F['VXEEMCLS']}
    for a,iv in IV.items():
        per=(('1994-01-01','2002-12-31'),('2003-01-01','2015-12-31'),('2016-01-01',END)) if a=='SPY' else (('2009-07-01','2015-12-31'),('2016-01-01',END))
        vv=variants(a,iv)
        for lo,hi in per:
            for k,w in vv.items(): run(f'm8-{a}-{k}',H,pd.DataFrame({a:pre(w)}),lo,hi)
            run(f'm8-{a}-overlay',H,pd.DataFrame({a:pre(vv["kelly"]-1)}).loc[lo:hi],lo,hi)
    for lam in (.90,.97):
        w=variants('SPY',vix,lam)['kelly']; run(f'm8-SPY-kelly-lam{lam}',H,pd.DataFrame({'SPY':pre(w)}),'1994-01-01',END); run(f'm8-SPY-overlay-lam{lam}',H,pd.DataFrame({'SPY':pre(w-1)}),'1994-01-01',END)
