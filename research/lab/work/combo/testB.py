"""Test B: the identical mix on stocks ranked 1,001-2,000 (LAB_PANEL=dev_next). One run."""
from sleeves import *; from lab import load, test; d = load(); assert d.split == "dev_next"
K = ["month_end_stocks", "eta", "block_day", "scarce_reversal", "learned"]; S = {k: pd.read_parquet(f"dev_next_{k}.parquet") for k in K}
w = blend(S, d); r = test("combination-REPLICATION-ranks-1001-2000", w, d, "head", "pre-registered: identical five stock sleeves on unseen stocks, 20 bps a side; pass = gross t > 2, both halves positive gross, net Sharpe > 0.3")
s = r["series"]; s = s[s["exposure"].gt(0).cummax()]; g = s["gross"]; h = len(g) // 2
print("gross t", round(sharpe(g) * np.sqrt(len(g) / 252), 2), "gross halves", round(sharpe(g[:h]), 2), round(sharpe(g[h:]), 2), "net", round(r["sharpe"], 2))
for k in K:   # single sleeves as their authors sized them
    q = simulate(S[k].reindex(columns=d.close.columns).fillna(0), d); q = q[q["exposure"].gt(0).cummax()]; g = q["gross"]; h = len(g) // 2
    print(f"  {k:17s} gross {sharpe(g):5.2f} (t {sharpe(g)*np.sqrt(len(g)/252):4.1f}, halves {sharpe(g[:h]):.2f} {sharpe(g[h:]):.2f})  net {sharpe(q['net']):.2f}  breakeven {g.mean()/q['turnover'].mean()*1e4:.1f} bps")
