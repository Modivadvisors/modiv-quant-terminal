"""Own simulator for ETF weights on 2002-2023 Yahoo data. Same convention as lab.simulate(execution='open')."""
import sys, json, warnings; warnings.filterwarnings('ignore')
sys.path.insert(0,'/home/user/modiv-quant-terminal/research/lab')
import numpy as np, pandas as pd, lab
O=lab.ROOT/'macro'; END='2023-12-31'
def px():
    o=pd.read_parquet(O/'y_open.parquet').loc[:END]; c=pd.read_parquet(O/'y_close.parquet').loc[:END]
    days=c['SPY'].dropna().index
    return o.reindex(days), c.reindex(days)
OP,CL=px(); RET=CL/CL.shift(1)-1; GAP=OP/CL.shift(1)-1; INTRA=CL/OP-1
class Y:  # stand-in so that lab.summarize / attribution work: factors are market + bond + gold + credit + overnight
    split='dev'
    factors=pd.DataFrame({'SPY':RET['SPY'],'TLT':RET['TLT'],'GLD':RET['GLD'].fillna(0),'HYG':RET['HYG'].fillna(0),'on':GAP['SPY']})
D=Y()
def sim(w,bps=5.,borrow=.005):
    w=w.reindex(index=CL.index).fillna(0.); c=w.columns
    ok=OP[c].notna()&CL[c].notna(); h=w.shift(1).fillna(0.).where(ok,0.)
    g=(h.shift(1).fillna(0)*GAP[c].fillna(0)).sum(axis=1)+(h*INTRA[c].fillna(0)).sum(axis=1)
    dw=h.diff().fillna(h).abs().sum(axis=1); cost=dw*bps/1e4+h.clip(upper=0).abs().sum(axis=1)*borrow/252
    return pd.DataFrame({'gross':g,'cost':cost,'net':g-cost,'turnover':dw,'exposure':h.abs().sum(axis=1)})
def run(name,hyp,w,lo=None,hi=None,**extra):
    s=sim(w).loc[lo:hi]; r=lab.summarize(s,D)
    n=lab.log_trial({'who':'macro','name':name,'hypothesis':hyp,'factors_used':'SPY,TLT,GLD,HYG,overnight',**extra,**r})
    print(f"[{n}] {name:34s} {r['start'][:4]}-{r['end'][:4]} SR {r['sharpe']:.2f} g{r['sharpe_gross']:.2f} 2x{r['sharpe_2x_cost']:.2f} aT {r.get('alpha_t',float('nan')):.1f} ret {r['ret_ann']:.1%} vol {r['vol_ann']:.1%} dd {r['max_dd']:.1%} to {r['turnover_day']:.2f} h{r['sharpe_halves']}",flush=True)
    return s,r
def mclock(idx=None):
    """(days to month end: 0=last, -1..; days after: 1=first). Needs only the exchange calendar, known in advance."""
    from pandas.tseries.holiday import USFederalHolidayCalendar
    idx=CL.index if idx is None else idx; p=idx.to_period('M'); s=pd.Series(range(len(idx)),idx)
    g=s.groupby(p); return (g.transform('max')-s)*-1, g.cumcount()+1
