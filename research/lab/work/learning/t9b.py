from base6 import *
dec=np.nan_to_num(np.ceil(pd.DataFrame(np.where(mask,sg,np.nan)).rank(axis=1,pct=True).to_numpy()*10),nan=0); V=Wl.copy()
for t in range(T0,T):
    for q in range(1,11):
        a=dec[t]==q; h=Wl[t,a].sum()
        if h>0: V[t,a]-=h/a.sum()
r=test("hurdle-lcb2-long-vs-samevol-basket-CORRECTED-TESTER",pd.DataFrame(V,index=IDX,columns=D["cols"]),d,who="learning",hypothesis="long picks hedged with the equal-weight basket of the same volatility decile, all costs paid (same rule, rerun after the tester was fixed: delisting losses, drift costs)")
print(gates(r),r["betas"],r["ret_ann"],"mean short",V.clip(max=0).sum(1)[T0:].mean(),"days short>30%",(V.clip(max=0).sum(1)[T0:]<-.3).mean())
