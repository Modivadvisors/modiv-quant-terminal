"""Sleeve 2 on the same nine ETFs, 2008-2015 (Yahoo prices, 5 bps a side): never looked at before."""
from sleeves import *; from lab import log_trial, summarize, ROOT
import fl; fl.CAL = fl.sessions("2005-01-01")   # the shared calendar starts in 2015: the first run (trial 396) held nothing before that
O, C = (pd.read_parquet(ROOT / "macro" / f"y_{x}.parquet")[POL].loc["2007-04-11":"2015-12-31"].dropna(how="all") for x in ("open", "close"))
R = C / C.shift(1) - 1; gap, intra = O / C.shift(1) - 1, C / O - 1; w = month_end_policy(R); h = w.shift(1).fillna(0)
g = ((h.shift(1).fillna(0) * gap).sum(axis=1) + (h * intra).sum(axis=1)).loc["2008":]; to = h.diff().abs().sum(axis=1).loc["2008":]; net = g - to * 5e-4 - h.clip(upper=0).abs().sum(axis=1).loc["2008":] * .005 / 252
k = len(g) // 2; row = dict(who="head", name="combination-REPLICATION-month-end-policy-2008-2015-calendar-fixed", hypothesis="pre-registered: sleeve 2 on unseen years; pass = gross Sharpe > 0", execution="open", days=len(g), sharpe=sharpe(net), sharpe_gross=sharpe(g), t=sharpe(g) * np.sqrt(len(g) / 252), sharpe_halves=[sharpe(net[:k]), sharpe(net[k:])], start="2008", end="2015")
print("trial", log_trial(row), {a: (round(b, 2) if isinstance(b, float) else b) for a, b in row.items() if a in ("sharpe", "sharpe_gross", "t", "days")}, "gross halves", round(sharpe(g[:k]), 2), round(sharpe(g[k:]), 2))
