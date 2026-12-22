from sim import *
V=pd.read_parquet(O/'volidx.parquet').loc[:END]; F=pd.read_parquet(O/'fred.parquet')
vix=F['VIXCLS'].combine_first(V['^VIX']).reindex(CL.index).ffill(limit=3); v3=V['^VIX3M'].combine_first(F['VXVCLS']).reindex(CL.index).ffill(limit=3)
fwd=np.sqrt(((93*v3**2-30*vix**2)/63).clip(lower=25))
def ar_forecast(h=21,minobs=750):
    """expanding regression of ln VIX(t+h) on ln VIX(t) and its 63d mean, refit monthly, only completed targets"""
    x=np.log(pd.read_parquet(O/'fred.parquet')['VIXCLS'].dropna()); X=pd.DataFrame({'c':1.,'x':x,'m':x.rolling(63).mean()}).dropna(); y=x.shift(-h).reindex(X.index)
    out=pd.Series(np.nan,X.index); XX=X.to_numpy(); yy=y.to_numpy()
    for i in range(minobs,len(X),21):
        j=i-h; b=np.linalg.lstsq(XX[:j],yy[:j],rcond=None)[0]; res=yy[:j]-XX[:j]@b
        out.iloc[i:i+21]=XX[i:i+21]@b+0.5*res.var()   # E[VIX], lognormal
    return out.reindex(CL.index).ffill(limit=3)
prem=np.log(fwd)-ar_forecast()
slope=np.log(v3/vix)
rs,rx,rv=RET['SPY'],RET['SVXY'],RET['VIXY']
if __name__=='__main__':
    j=pd.DataFrame({'p':prem,'sl':slope,'f':rv.rolling(21).sum().shift(-22),'spy':rs.rolling(21).sum().shift(-22)}).loc['2011-02':].dropna()
    print(prem.loc['2011':].describe().round(3).to_dict())
    lab.log_trial({'who':'macro','name':'m3-premium-buckets','hypothesis':'VIXY 21d return monotone decreasing in premium','sharpe':float('nan')})
    q=pd.qcut(j.p,5,labels=False); print(j.groupby(q).mean().round(3))
    q=pd.qcut(j.sl,5,labels=False); print(j.groupby(q).mean().round(3))
    # beta-hedged short-vol: vol instrument at fixed ex-ante risk, SPY beta offset
    def book(sig,hedge=True,tv=.10,cap=.25):
        w=pd.DataFrame(0.,CL.index,['SVXY','VIXY','SPY'])
        for t,s in (('SVXY',sig.clip(lower=0)),('VIXY',(-sig).clip(lower=0))):
            r=RET[t]; sd=r.ewm(halflife=21,min_periods=42).std()*np.sqrt(252); be=(r.ewm(halflife=63,min_periods=42).cov(rs)/rs.ewm(halflife=63,min_periods=42).var())
            x=(s*tv/sd).clip(upper=cap).fillna(0); w[t]=x
            if hedge: w['SPY']-=x*be.fillna(0)
        # weekly rebalance to hold cost down
        k=pd.Series(CL.index.dayofweek,CL.index); keep=(k.diff()<0)|(np.sign(sig).diff()!=0)
        return w.where(keep,np.nan).ffill().fillna(0)
    one=pd.Series(1.,CL.index)
    lin=(prem/prem.expanding(500).std()).clip(-1,1)
    for nm,s in {'always':one,'premium-lin':lin,'premium-sign':np.sign(prem),'slope-sign':np.sign(slope),'premium-longonly-short':lin.clip(lower=0),'premium-only-longvol':lin.clip(upper=0)}.items():
        for h in (False,True):
            for lo,hi in (('2011-12-01','2015-12-31'),('2016-01-01',END)):
                run(f"m3-{nm}-{'hedged' if h else 'raw'}",'M3 insurance premium with equity beta '+('removed' if h else 'kept'),book(s,h),lo,hi)
