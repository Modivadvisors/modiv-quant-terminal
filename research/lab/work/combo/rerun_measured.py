"""The one rerun fixed in notes/costs.md section 3: same six sleeves, same weights, same gates, measured costs.
python rerun_measured.py (ranks 1-1,000)  |  LAB_PANEL=dev_next python rerun_measured.py (ranks 1,001-2,000)"""
from sleeves import *; from lab import load, test, gates; d = load(); nxt = d.split == "dev_next"
K = ["month_end_stocks", *([] if nxt else ["month_end_policy"]), "eta", "block_day", "scarce_reversal", "learned"]; p = "dev_next" if nxt else "dev"
S = {k: pd.read_parquet(f"{p}_{k}.parquet") for k in K}; w = blend(S, d)   # sized on gross returns only, so costs can't change the weights
if not nxt: o = pd.read_parquet("dev_mix.parquet").reindex_like(w).fillna(0); print("largest weight difference from the first run", float((w - o).abs().max().max()))
r = test("combination-six-sleeves-measured-costs" + ("-REPLICATION-ranks-1001-2000" if nxt else ""), w, d, "head", "notes/costs.md section 3: the single rerun with measured costs; same weights, same gates")
s = r["series"]; s = s[s["exposure"].gt(0).cummax()]; g = s["gross"]; h = len(g) // 2; print("GATES FAILED:", gates(r), "| gross t", round(sharpe(g) * np.sqrt(len(g) / 252), 2), "gross halves", round(sharpe(g[:h]), 2), round(sharpe(g[h:]), 2), "net", round(r["sharpe"], 2), "gross", round(sharpe(g), 2))
on = s.index; print("each sleeve alone, net:", {k: round(sharpe(simulate(blend({k: S[k]}, d), d)["net"].loc[on]), 2) for k in K})
