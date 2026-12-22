"""Diagnosis of test A: how much did sizing and the move to the open cost? Single sleeves only, no new mix."""
import sleeves as M; from sleeves import *; from lab import load; d = load()
def line(tag, w, ex="open"):
    q = simulate(w.reindex(columns=d.close.columns).fillna(0), d, ex); q = q[q["exposure"].gt(0).cummax()]; print(f"{tag:42s} gross {sharpe(q['gross']):5.2f} net {sharpe(q['net']):5.2f} exposure {q['exposure'].mean():.2f} max {q['exposure'].max():.2f} vol {q['gross'].std()*252**.5:.3f}")
for k in ("month_end_stocks", "month_end_policy", "scarce_reversal", "block_day"):
    w = pd.read_parquet(f"dev_{k}.parquet"); line(k + ", author's size, open", w); line(k + ", as sized in the mix", blend({k: w}, d))
o = M.cal_ahead; M.cal_ahead = lambda i, n: o(i, 2); line("month_end_policy, logged version, close", month_end_policy(d.ret), "close")
b = blend({"x": pd.read_parquet("dev_scarce_reversal.parquet")}, d).abs().sum(axis=1); print("scarce reversal gross in the mix by year", b.groupby(b.index.year).mean().round(2).to_dict())
