from hurdle import *
d=load(); names,X=design(); Y=target(); np.save("Y.npy",Y); E,co=ridge(X,Y); np.save("E.npy",E)
print(pd.DataFrame({"first":co[0],"mid":co[len(co)//2],"last":co[-1]},index=names).round(3).T.to_string())
c=D["cost"]; q=np.abs(E)/(2*c); print("share of stock-days above hurdle by year",{y:round(float(np.nanmean(q[(IDX.year==y)]>1)),4) for y in range(2018,2024)})
HY="hurdle reversal: trade only dislocations whose learned payoff exceeds the round-trip cost"
for h in (1.,2.):
    W_,nt=policy(E.astype(float),np.nan_to_num(sig,nan=.1),c.astype(float),mask,h,H,.02,.03,1.); print("trades",nt,"gross",np.abs(W_[T0:]).sum(1).mean().round(3))
    r=test(f"hurdle-ridge-h{h:g}",frame(W_),d,who="learning",hypothesis=HY); print(gates(r),r["betas"])
rng=np.random.default_rng(0); Yp=Y.copy()
for t in range(T):
    a=np.flatnonzero(mask[t]); Yp[t,a]=Y[t,rng.permutation(a)]
Ep,_=ridge(X,Yp); print("placebo share above hurdle",float(np.nanmean(np.abs(Ep[T0:])/(2*c[T0:])>1)))
W_,nt=policy(Ep.astype(float),np.nan_to_num(sig,nan=.1),c.astype(float),mask,1.,H,.02,.03,1.); print("placebo trades",nt)
if nt>50: test("hurdle-ridge-h1-PLACEBO-shuffled",frame(W_),d,who="learning",hypothesis="placebo: must not earn")
