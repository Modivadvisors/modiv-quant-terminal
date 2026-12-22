from wf import *; from lab import load,test,gates
d=load(); H="cost-cone policy learner: netted bundle of weak signals, kernels per signal, abstains inside cost+ignorance cones"
t=time.time(); TH,l=path(verbose=True); print(time.time()-t)
if TH.any():
    w=W(TH); print("gross",w.abs().sum(axis=1).iloc[T0::200].round(2).tolist()); r=test("costcone-main",w,d,who="learning",hypothesis=H); print(gates(r),r["betas"])
    k=np.abs(TH[-1]).reshape(4,-1); print("kernel mass",k.sum(1)/k.sum()); s=TH[-1].reshape(4,-1); o=np.argsort(-k.sum(0))[:12]
    for i in o: print(R["names"][i],(s[:,i]/k.sum()).round(3))
else: print("abstains always")
# equal weight prior-sign blend at each kernel (benchmark 0)
for h,hl in enumerate(R["hl"]):
    B=np.zeros_like(TH); B[T0:,h*K:(h+1)*K]=1/K; w=W(B); w=w.div(w.abs().sum(axis=1).replace(0,np.nan),axis=0).fillna(0)
    test(f"bench-equal-priorsign-hl{hl}",w,d,who="learning",hypothesis="equal-weight blend of 31 published/prior-signed signals")
