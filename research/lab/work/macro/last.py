from sim import *
g=pd.read_parquet(O/'gspc_long.parquet')['^GSPC']; r=g/g.shift(1)-1; n,q=mclock(g.index); on=((n>=-3)|(q<=3))
import statsmodels.api as sm
for lo,hi in (('1970-01-01','1995-06-06'),('1995-06-07','2015-12-31'),('2016-01-01',END),('1970-01-01',END)):
    for nm,m in (('real',on),('mid-month placebo',on.shift(10,fill_value=False))):
        x=r.loc[lo:hi].dropna(); f=sm.OLS(x,sm.add_constant(m.loc[x.index].astype(float).rename('w'))).fit(cov_type='HAC',cov_kwds={'maxlags':5}); print(lo[:4],hi[:4],nm,f"inside-outside {f.params['w']*1e4:.1f} bp/day t {f.tvalues['w']:.1f}")
lab.log_trial({'who':'macro','name':'m1-window-dummy-1970-2023','hypothesis':'S&P mean return higher on days -3..+3','sharpe':float('nan')})
