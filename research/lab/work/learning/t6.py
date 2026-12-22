from t5 import *; import lightgbm as lgb, scipy.special as sp
L=np.load("L.npy"); sg=np.nan_to_num(sig,nan=.1)
for dl in (1.,3.): go(f"hurdle-lcb{dl:g}-neutral",ridge_lcb(X,Y,delta=dl))
W_,_=policy(L.astype(float),sg,c,mask,1.,H,.02,.03,1.); test("hurdle-lcb2-neutral-delayed-to-close",frame(neutralize(W_),hedge=False),d,who="learning",hypothesis=HY+" (one-session delay)",execution="close")
Wl,nt=policy(np.where(L>0,L,0).astype(float),sg,c,mask,1.,H,.02,.03,1.); w=frame(Wl); w["SPY"]=w["SPY"].clip(lower=-.25); print("long only trades",nt,"gross",Wl[T0:].sum(1).mean())
r=test("hurdle-lcb2-longonly-spyhedge25",w,d,who="learning",hypothesis=HY+" (implementable: longs, SPY short up to 25%)"); print(gates(r),r["betas"])
# --- complexity: same information, same book
fn=list(f); Z=np.zeros((T,N,len(fn)+2),F)
for j,k in enumerate(fn): Z[:,:,j]=np.nan_to_num(pd.DataFrame(f[k]).rank(axis=1,pct=True).to_numpy()-.5)
Z[:,:,-2]=X[:,:,names.index("r1_v")]*0+np.nan_to_num(pd.Series(d.ret["SPY"].to_numpy()).rolling(10).std().to_numpy()*16)[:,None]
Z[:,:,-1]=np.nan_to_num(pd.DataFrame(np.where(mask,np.abs(x),np.nan)).mean(axis=1).to_numpy()*20)[:,None]
def fc(kind):
    E=np.full((T,N),np.nan,F)
    for s in range(T0,T,252):
        days=np.arange(START,s-H-1,3); m=mask[days]&np.isfinite(sig[days]); A=Z[days][m]; y=np.clip(Y[days][m],-10,10)
        if kind=="ridge":
            A=A[:,:-2]; G=A.T.astype(float)@A; b=np.linalg.solve(G+.01*np.diag(np.diag(G)),A.T@y.astype(float)); g=lambda q:q[:,:-2]@b
        else:
            mdl=lgb.train(dict(objective="l2",learning_rate=.05,num_leaves=15,min_data_in_leaf=3000,feature_fraction=.5,bagging_fraction=.5,bagging_freq=1,lambda_l2=50,num_threads=1,seed=1,verbosity=-1,deterministic=True),lgb.Dataset(A,y),150); g=mdl.predict
        for t in range(s,min(T,s+252)):
            a=np.flatnonzero(mask[t]&np.isfinite(sig[t])); E[t,a]=g(Z[t,a])
    return E
for kind in ("ridge","lgbm"):
    D["f"]={"s":fc(kind)}; Q=books.run(D,["s"],hl=(5,21),irf=0,stats=False)
    for i,hl in enumerate((5,21)):
        TH=np.zeros((T,2)); TH[T0:,i]=1; w=pd.DataFrame(books.combine(D,Q["P"],TH,hl=(5,21)),index=IDX,columns=D["cols"]); w=w.div(w.abs().sum(axis=1).replace(0,np.nan),axis=0).fillna(0)
        r=test(f"forecast-{kind}-31f-hl{hl}",w,d,who="learning",hypothesis="P3: does a complex learner beat the linear one, same features and same book, after costs?")
