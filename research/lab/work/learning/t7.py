from base6 import *; from lab import simulate,sharpe
import os
Wl0=Wl.copy(); base=simulate(w,d); on=slice(IDX[T0],None); b0=sharpe(base["net"][on]); out=[]
rq=np.where(mask,pd.DataFrame(np.where(mask,sg,np.nan)).rank(axis=1,pct=True).to_numpy(),np.nan); dec=np.nan_to_num(np.ceil(rq*10),nan=0)
for s in range(20):
    rng=np.random.default_rng(s); V=np.zeros((T,N)); cur=np.full(N,-1)
    for t in range(T0,T):
        V[t]=0
        for i in np.flatnonzero(Wl0[t]):
            if Wl0[t-1,i]==0 or cur[i]<0: k=np.flatnonzero(dec[t]==dec[t,i]) if dec[t,i]>0 else np.array([i]); cur[i]=rng.choice(k)
            V[t,cur[i]]+=Wl0[t,i]
        cur[Wl0[t]==0]=-1
    v=frame(V); v["SPY"]=v["SPY"].clip(lower=-.25); q=simulate(v,d)["net"][on]; out.append((sharpe(q),q.mean()*252))
o=np.array(out); p=float((o[:,0]>=b0).mean()); print("long-only real",round(b0,2),"random-pick mean",o[:,0].mean().round(2),"sd",o[:,0].std().round(2),"max",o[:,0].max().round(2),"p",p,"ret real",round(base['net'][on].mean()*252,3),"random",o[:,1].mean().round(3),flush=True)
log_trial({"who":"learning","name":"hurdle-longonly-PLACEBO-random-same-vol","hypothesis":"selection or just volatile stocks in stress?","execution":"open","looks":20,"sharpe":float(o[:,0].mean()),"p_value":p})
_fc=fc; TR=lgb.train
def ens(n):
    acc=0
    for s in range(n):
        lgb.train=lambda pr,ds,k,s=s:TR({**pr,"seed":s+1},ds,k); acc=acc+_fc("lgbm")
    lgb.train=TR; return acc/n
def book(E,hl,band):
    D["f"]={"s":E}; Q=books.run(D,["s"],hl=(hl,),irf=0,stats=False); TH=np.zeros((T,1)); TH[T0:]=1; W0=books.combine(D,Q["P"],TH,hl=(hl,)); W0/=np.maximum(np.abs(W0).sum(1,keepdims=True),1e-9)
    if band:
        cur=np.zeros(N)
        for t in range(T0,T):
            bw=band/max(1,mask[t].sum()); z=W0[t]; bb=np.where(mask[t],bw,0); cur=np.clip(cur,z-bb,z+bb); W0[t]=cur
    return pd.DataFrame(W0,index=IDX,columns=D["cols"])
E5=ens(5); np.save("E_lgb5.npy",E5)
for hl in (21,42):
    r=test(f"lgbm5-31f-hl{hl}-band1",book(E5,hl,1.),d,who="learning",hypothesis="non-linear bundle, averaged seeds, no-trade band of one average position"); print("  gates",gates(r),r["betas"],flush=True)
rng=np.random.default_rng(0); Y0=Y; Y=Y0.copy()
for t in range(T): a=np.flatnonzero(mask[t]); Y[t,a]=Y0[t,rng.permutation(a)]
import base6; base6.Y=Y; test("lgbm-31f-hl21-PLACEBO-shuffled",book(_fc("lgbm"),21,0),d,who="learning",hypothesis="placebo: must have ~0 gross")
