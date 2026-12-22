"""One pre-registered replication of rule 2c on ranks 1,001-2,000 (LAB_PANEL=dev_next). See notes/learning.md section 7."""
import os,sys,pickle,time; assert os.environ["LAB_PANEL"]=="dev_next"; sys.path[:0]=["../..","."]
t0=time.time(); import feats; from lab import load
if not os.path.exists("D.pkl"): D0=feats.build(load()); pickle.dump(D0,open("D.pkl","wb"),protocol=4); del D0; print("features",round(time.time()-t0)); 
import hurdle; import numpy as np
if not os.path.exists("Y.npy"): np.save("Y.npy",hurdle.target())
from t5 import *
print("design",X.shape,round(time.time()-t0)); L=ridge_lcb(X,Y); np.save("L.npy",L); sg=np.nan_to_num(sig,nan=.1)
Wl,nt=policy(np.where(L>0,L,0).astype(float),sg,c,mask,1.,H,.02,.03,1.); print("trades",nt,"gross",Wl[T0:].sum(1).mean(),round(time.time()-t0))
np.save("Wl.npy",Wl)
dec=np.nan_to_num(np.ceil(pd.DataFrame(np.where(mask,sg,np.nan)).rank(axis=1,pct=True).to_numpy()*10),nan=0); V=Wl.copy()
for t in range(T0,T):
    for q in range(1,11):
        a=dec[t]==q; h=Wl[t,a].sum()
        if h>0: V[t,a]-=h/a.sum()
r=test("hurdle-2c-REPLICATION-ranks-1001-2000",pd.DataFrame(V,index=IDX,columns=D["cols"]),d,who="head",hypothesis="pre-registered: identical rule on unseen stocks, 20 bps a side; pass = net > 0.5, alpha t > 2, both halves positive")
print(r["betas"],"mean short",V.clip(max=0).sum(1)[T0:].mean(),"seconds",round(time.time()-t0)); r["series"].to_parquet("series.parquet")
