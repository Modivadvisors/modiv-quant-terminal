from base6 import *; from lab import simulate,sharpe,attribution
sgf=np.where(mask,sg,np.nan); dec=np.nan_to_num(np.ceil(pd.DataFrame(sgf).rank(axis=1,pct=True).to_numpy()*10),nan=0)
gp=np.nan_to_num(d.gap[D["cols"]].to_numpy()); it=np.nan_to_num(d.intra[D["cols"]].to_numpy()); fu=np.zeros((T,N)); fu[:-1]=it[1:]; fu[:-2]+=gp[2:]
ex=np.zeros((T,N))
for t in range(T0,T):
    for q in range(1,11):
        a=dec[t]==q
        if a.any(): ex[t,a]=fu[t,a]-fu[t,a].mean()
C=Wl*ex; cost=np.abs(np.diff(Wl,axis=0,prepend=0))*D["cost"]; net=pd.Series((C-cost).sum(1),index=IDX).shift(1).fillna(0)
s=net.iloc[T0+1:]; a=attribution(s,d); nw=lambda u:u.mean()/np.sqrt(((u-u.mean())@(u-u.mean())+2*sum((1-k/11)*((u-u.mean())[k:]@(u-u.mean())[:-k]) for k in range(1,11)))/len(u)**2)
print("selection only: SR",round(sharpe(s),2),"ann",round(s.mean()*252,4),"NW10 t",round(nw(s.to_numpy()),2),"alpha t",round(a["alpha_t"],2),"years",{int(y):(round(sharpe(g),2),round(g.sum(),3)) for y,g in s.groupby(s.index.year)})
by=pd.Series(C.sum(0),index=D["cols"]).sort_values(); print("top names",by.tail(8).round(3).to_dict(),"worst",by.head(5).round(3).to_dict(),"total",by.sum().round(3))
for k in (5,10,20): print("drop best",k,"days: ann",round(s.sort_values()[:-k].sum()/len(s)*252,4),"| drop best",k,"names:",round((by.iloc[:-k].sum()-cost.sum())/len(s)*252,4))
g=np.abs(Wl).sum(1)[T0:]; print("gross quantiles",np.quantile(g,[.1,.5,.9,.99]).round(2),"max",g.max().round(2),"days top10 share gross",round(np.sort(g)[::-1][:len(g)//10].sum()/g.sum(),2))
log_trial({"who":"learning","name":"hurdle-longonly-selection-vs-decile","hypothesis":"selection alpha of the long-only hurdle book against same-day same-volatility stocks","execution":"open","looks":7,"sharpe":float(sharpe(s)),"alpha_t":a["alpha_t"]})
E5=np.load("E_lgb5.npy"); D["f"]={"s":E5}; Q=books.run(D,["s"],hl=(21,),irf=0,stats=False); TH=np.zeros((T,1)); TH[T0:]=1; W0=books.combine(D,Q["P"],TH,hl=(21,)); W0/=np.maximum(np.abs(W0).sum(1,keepdims=True),1e-9)
r=test("lgbm5-31f-hl21-noband",pd.DataFrame(W0,index=IDX,columns=D["cols"]),d,who="learning",hypothesis="separates seed luck from the no-trade band"); print(gates(r))
