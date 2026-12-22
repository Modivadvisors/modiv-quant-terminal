from sim import *
from m3 import vix,v3
c=CL['SPY']; rv=RET['SPY'].rolling(20).std()*np.sqrt(252)
cr=CL['HYG']/CL['IEF']
v=pd.DataFrame({'spy<200':c<c.rolling(200).mean(),'vix>25':vix>25,'inverted':vix/v3>1,'rv>25':rv>.25,'hyg/ief<50':cr<cr.rolling(50).mean()}).astype(float)
v['votes>=3']=(v.sum(axis=1)>=3).astype(float)
f=RET['SPY'].shift(-2)
for lo,hi in (('2008-01','2015-12'),('2016-01','2023-12')):
    for k in v:
        x=v[k].loc[lo:hi]; y=f.loc[lo:hi]; a,b=y[x==1],y[x==0]
        print(lo,f"{k:11s} on {x.mean():.0%}  on: ret {a.mean()*252:6.1%} vol {a.std()*15.87:5.1%} SR {a.mean()/a.std()*15.87:5.2f} | off: ret {b.mean()*252:6.1%} vol {b.std()*15.87:5.1%} SR {b.mean()/b.std()*15.87:5.2f}")
lab.log_trial({'who':'macro','name':'vote-audit','hypothesis':'fear-price votes cut exposure when best paid','sharpe':float('nan')})
