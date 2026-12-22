from sim import *
from m3 import vix
def flow(r, iv2=None, h=21, tgt=.10, lam=(.94,.97), cap=1.5, use='iv'):
    r2=(r**2).fillna(0); v={l:r2.ewm(alpha=1-l,min_periods=100).mean()*252 for l in lam}
    rv21=r2.rolling(21).sum()*12
    if use=='iv':
        ratio=(rv21.shift(-21)/iv2).shift(22)   # realised after / implied before, completed only
        k=ratio.expanding(500).mean(); fv=k*iv2
    else: fv=r2.expanding(750).mean()*252       # placebo assets: long-run variance
    now=pd.concat(v,axis=1).max(axis=1); fut=pd.concat({l:l**h*v[l]+(1-l**h)*fv for l in lam},axis=1).max(axis=1)
    e=lambda s:(tgt/np.sqrt(s)).clip(upper=cap)
    return e(fut)-e(now), now, fv
iv2=(vix/100)**2
Fl,now,fv=flow(RET['SPY'],iv2)
def pos(F): return (F/F.expanding(500).std()).clip(-1,1).fillna(0)
if __name__=='__main__':
    r21=RET['SPY'].rolling(21).sum().shift(-22); r5=RET['SPY'].rolling(5).sum().shift(-6)
    for lo,hi in (('1996','2015'),('2004','2015'),('2016','2023')):
        j=pd.DataFrame({'F':Fl,'r5':r5,'r21':r21}).loc[lo:hi].dropna(); q=pd.qcut(j.F,5,labels=False); print(lo,hi,(j.groupby(q).mean()).round(4).T.to_string())
    lab.log_trial({'who':'macro','name':'m2-flow-buckets','hypothesis':'SPY 5/21d return increasing in predicted vol-control flow','sharpe':float('nan')})
    H='M2 predicted vol-control flow'
    vt=lambda a:(.10/(RET[a].ewm(halflife=21,min_periods=60).std()*np.sqrt(252))).clip(upper=1.5)
    for lo,hi in (('1996-01-01','2009-12-31'),('2010-01-01','2015-12-31'),('2016-01-01',END)):
        run('m2-flow-SPY',H,pd.DataFrame({'SPY':pos(Fl)*vt('SPY')}),lo,hi)
        run('m2-flow-SPY-h5',H,pd.DataFrame({'SPY':pos(flow(RET['SPY'],iv2,h=5)[0])*vt('SPY')}),lo,hi)
        run('m2-bench-voltarget-SPY',H,pd.DataFrame({'SPY':vt('SPY')}),lo,hi)
    for a in ('GLD','TLT','EEM','QQQ'):
        run(f'm2-placebo-{a}',H,pd.DataFrame({a:pos(flow(RET[a],use='lr')[0])*vt(a)}),'2006-01-01',END)
    run('m2-flow-SPY-lr',H,pd.DataFrame({'SPY':pos(flow(RET['SPY'],use='lr')[0])*vt('SPY')}),'2006-01-01',END)
