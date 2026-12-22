from sim import *
H='M4 credit/equity/rates error correction'
def resid(y,X,hl=63):
    """one-day-ahead residual of y on X with exponentially weighted beta known the day before"""
    d=pd.concat([RET[y],RET[X]],axis=1).dropna(); n=len(X); V=d.to_numpy(); S=np.zeros((n,n)); c=np.zeros(n); lam=.5**(1/hl); out=np.full(len(d),np.nan); B=np.zeros((len(d),n))
    for i in range(len(d)):
        x,yy=V[i,1:],V[i,0]
        if i>100: b=np.linalg.solve(S+1e-9*np.eye(n),c); out[i]=yy-x@b; B[i]=b
        S=lam*S+np.outer(x,x); c=lam*c+x*yy
    return pd.Series(out,d.index).reindex(CL.index),pd.DataFrame(B,d.index,X).reindex(CL.index).ffill()
if __name__=='__main__':
    import statsmodels.api as sm
    for y,X in (('HYG',['SPY','IEI']),('JNK',['SPY','IEI']),('LQD',['SPY','IEF']),('EMB',['SPY','IEF'])):
        e,B=resid(y,X)
        for hl in (2,5,21):
            z=e.fillna(0).ewm(halflife=hl).mean()*hl/np.log(2); z=z.where(e.notna()); zs=z/z.rolling(504,min_periods=250).std()
            res=[]
            for lo,hi in (('2008-06-01','2015-12-31'),('2016-01-01',END)):
                for t in (y,'SPY',X[1]):
                    f=RET[t].rolling(5).sum().shift(-6) if t!=y else e.rolling(5).sum().shift(-6)
                    j=pd.concat([f,zs],axis=1).loc[lo:hi].dropna(); m=sm.OLS(j.iloc[:,0],sm.add_constant(j.iloc[:,1])).fit(cov_type='HAC',cov_kwds={'maxlags':8}); res.append(f"{t} {m.params.iloc[1]*1e4:5.1f}bp t{m.tvalues.iloc[1]:4.1f}")
            print(y,hl,res)
            lab.log_trial({'who':'macro','name':f'm4-ecm-{y}-hl{hl}','hypothesis':H,'sharpe':float('nan'),'loadings':res})
        z=e.fillna(0).ewm(halflife=5).mean(); zs=(z/z.rolling(504,min_periods=250).std()).where(e.notna())
        p=-zs.clip(-2,2)/2; w=pd.DataFrame({y:p}); 
        for x in X: w[x]=-p*B[x]
        k=pd.Series(CL.index.dayofweek,CL.index); 
        for lo,hi in (('2009-06-01','2015-12-31'),('2016-01-01',END)): run(f'm4-{y}-credit-reverts',H,w,lo,hi)
