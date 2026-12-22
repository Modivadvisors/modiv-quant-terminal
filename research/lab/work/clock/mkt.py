from wf import *
d=load(); out={}
import statsmodels.api as sm
o=(d.px*(d.open/d.close))
for s in ("SPY","QQQ","IWM","TLT","GLD","XLE","EEM"):
    n,dd=d.gap[s],d.intra[s]; sg=d.ret[s].rolling(63).std().shift(1)
    for H in (1,5):
        y=(o[s].shift(-H-1)/o[s].shift(-1)-1)/sg
        X=pd.DataFrame({"N1":n/sg,"D1":dd/sg,"N5":n.rolling(5).sum()/sg,"D5":dd.rolling(5).sum()/sg}).clip(-5,5)
        j=pd.concat([y.rename("y"),X],axis=1).dropna(); f=sm.OLS(j.y,sm.add_constant(j.drop(columns="y"))).fit(cov_type="HAC",cov_kwds={"maxlags":H+3})
        out[f"{s}|{H}"]=[*f.params.round(3),*f.tvalues.round(2)]; print(s,H,"t:",f.tvalues.round(1).to_dict())
desc("diag-market-slots","index and macro ETFs: do night and day returns predict the next 1/5 days in time series",out)
