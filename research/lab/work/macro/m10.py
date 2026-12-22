import sys,warnings; warnings.filterwarnings('ignore'); sys.path.insert(0,'/home/user/modiv-quant-terminal/research/lab')
import numpy as np,pandas as pd,lab; from lab import load,test,gates
import statsmodels.api as sm
d=load(); px=d.close; W0=lambda:pd.DataFrame(0.,px.index,['SPY'])
print(px.shape,px.index[0],px.index[-1],[t for t in ['SPY','TLT','SVXY','VIXM','VIXY','GLD','HYG'] if t in px])
st=d.stocks; r=d.ret; rk=d.rank; H=pd.Series(np.nan,px.index); av=H.copy(); ac=H.copy()
for i in range(63,len(px),1):
    if i%5: continue
    m=(st.iloc[i]&(rk.iloc[i]<=400)); cols=rk.iloc[i][m].nsmallest(260).index; X=r.iloc[i-62:i+1][cols].dropna(axis=1).iloc[:,:200].to_numpy()
    s=X.std(0); X=X[:,s>0]; s=s[s>0]; Z=(X-X.mean(0))/s; l=np.linalg.svd(Z,compute_uv=False)**2; q=l/l.sum(); q=q[q>1e-12]
    H.iloc[i]=-(q*np.log(q)).sum()/np.log(len(q)); av.iloc[i]=np.log((s**2).mean()); n=Z.shape[1]; ac.iloc[i]=((Z.sum(1)**2).mean()/n-1)/(n-1)
H=H.ffill();av=av.ffill();ac=ac.ffill(); spy=r['SPY']; ew=np.log((spy**2).ewm(alpha=.06).mean())
frv=np.log((spy**2)[::-1].rolling(21).mean()[::-1].shift(-2)); fr=spy[::-1].rolling(21).sum()[::-1].shift(-2)
Z=pd.DataFrame({'H':H,'avgvar':av,'ewma':ew}); Z=(Z-Z.mean())/Z.std()
for nm,y,c in (('future logRV',frv,['H','ewma']),('future logRV',frv,['H','avgvar','ewma']),('future ret21',fr,['H']),('future ret21',fr,['H','avgvar'])):
    j=pd.concat([y.rename('y'),Z[c]],axis=1).dropna(); f=sm.OLS(j.y,sm.add_constant(j[c])).fit(cov_type='HAC',cov_kwds={'maxlags':42}); print(nm,c,f.params.iloc[1:].round(4).to_dict(),'t',f.tvalues.iloc[1:].round(1).to_dict(),f'R2 {f.rsquared:.2f}')
lab.log_trial({'who':'macro','name':'m10-entropy-regressions','hypothesis':'low entropy predicts higher variance and higher return','sharpe':float('nan')})
hz=(H-H.expanding(250).mean())/H.expanding(250).std()
w=W0(); w['SPY']=(1-hz.clip(-1,1)*.5).where(hz.notna(),0); hold=W0(); hold['SPY']=1.*hz.notna()
a=test('m10-entropy-tilt',w,d,'macro','low cross-sectional entropy is paid risk'); b=test('m10-hold-benchmark',hold,d,'macro','benchmark'); 
o=W0(); o['SPY']=-hz.clip(-1,1).fillna(0); test('m10-entropy-overlay',o,d,'macro','low cross-sectional entropy is paid risk')
