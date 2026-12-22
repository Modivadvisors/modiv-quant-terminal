"""Turn the downloaded bars into the research panels and seal the exam period.

    python research/lab/build.py

``panel/dev``    : 2016-01-01 .. 2023-12-31. The only data researchers may look at.
``panel/exam``   : full history through 2026-12-18. Read only by ``lab.exam`` (once per finalist).

Universe: on each day, the 1,000 names (stocks and ETFs) with the highest median dollar volume over the
previous 63 sessions, price of at least $5 on the day before, and 126 sessions of history. It is rebuilt
from what was knowable on that day, and delisted names stay in, so there is no survivorship bias from
picking today's winners. Known limit: tickers reused by a new company are stitched together by the vendor.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2] / "engine" / ".cache" / "research"
DEV_END = "2023-12-31"
FIELDS = ("open", "high", "low", "close", "volume", "vwap", "trades")
TOP = 1000


def etf_mask(a: pd.DataFrame) -> pd.Series:
    n = a["name"].fillna("").str.upper()
    word = n.str.contains(r"\bETF\b|\bETN\b|\bFUND\b|ISHARES|PROSHARES|DIREXION|SPDR|INVESCO QQQ|VANGUARD|WISDOMTREE|VANECK|"
                          r"GLOBAL X|FIRST TRUST .*(?:INDEX|ALPHADEX)|ULTRAPRO|GRAYSCALE|GRANITESHARES|\bLEVERAGE SHARES\b")
    return word | a["exchange"].isin(["ARCA", "BATS"])


def duplicates(V: pd.DataFrame, status: pd.Series) -> list[str]:
    """Old and new tickers of one company carry the same history (FB and META). Keep the active one."""
    v = V.to_numpy(dtype="float64")
    drop: set[str] = set()
    seen: dict[tuple, list[int]] = {}
    for t in range(60, len(V), 40):  # equal volume on a probe day is a match worth checking
        row = pd.Series(range(len(V.columns))).groupby(v[t]).agg(list)
        for ix in row[row.str.len() > 1]:
            seen.setdefault(tuple(ix), ix)
    for ix in seen.values():
        for a in ix:
            for b in ix:
                if a < b and not {V.columns[a], V.columns[b]} & drop:
                    both = ~np.isnan(v[:, a]) & ~np.isnan(v[:, b])
                    if both.sum() > 40 and (v[both, a] == v[both, b]).mean() > 0.95:
                        old = min((V.columns[a], V.columns[b]),
                                  key=lambda s: (status.get(s) == "active", V[s].notna().sum()))
                        drop.add(old)
    return sorted(drop)


def main() -> None:
    long = pd.concat([pd.read_parquet(p) for p in sorted((ROOT / "daily").glob("*.parquet"))], ignore_index=True)
    long["date"] = long["ts"].dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    long = long.drop_duplicates(["symbol", "date"], keep="last")
    print("rows", len(long), "symbols", long["symbol"].nunique())
    dv = (long["close"] * long["volume"]).astype("float64")
    ever = long.assign(dv=dv).groupby("symbol")["dv"].quantile(0.9)
    keep = ever.nlargest(5000).index  # anything outside this can't reach the daily top 1,000 for long
    long = long[long["symbol"].isin(keep)].astype({"volume": "float64"})
    P = {f: long.pivot(index="date", columns="symbol", values=f).sort_index() for f in FIELDS}
    spy = P["close"]["SPY"].notna()
    P = {f: x[spy] for f, x in P.items()}
    status = pd.read_parquet(ROOT / "assets.parquet").drop_duplicates("symbol").set_index("symbol")["status"]
    twins = duplicates(P["volume"], status)
    print("duplicate tickers removed", len(twins), twins)
    P = {f: x.drop(columns=twins) for f, x in P.items()}
    C = P["close"]
    med = (C * P["volume"]).rolling(63, min_periods=42).median().shift(1)
    # the 'all'-adjusted price is below the real one for dividend payers, so this $5 floor is slightly strict
    ok = (C.shift(1) >= 5) & (C.notna().cumsum().shift(1) >= 126)
    rank = med.where(ok).rank(axis=1, ascending=False)
    member = rank <= TOP
    syms = member.columns[member.any()]
    P = {f: x[syms].astype("float32") for f, x in P.items()}
    P["member"], P["adv"], P["rank"] = member[syms], med[syms].astype("float32"), rank[syms].astype("float32")
    a = pd.read_parquet(ROOT / "assets.parquet").drop_duplicates("symbol").set_index("symbol")
    a["etf"] = etf_mask(a)
    meta = a.reindex(syms)[["name", "exchange", "status", "etf", "shortable", "easy_to_borrow"]]
    for split, end in (("dev", DEV_END), ("exam", None)):
        d = ROOT / "panel" / split
        d.mkdir(parents=True, exist_ok=True)
        for f, x in P.items():
            y = x.loc[:end]
            live = P["member"].loc[:end].any()
            y.loc[:, live].to_parquet(d / f"{f}.parquet")
        meta.loc[P["member"].loc[:end].any()].to_parquet(d / "meta.parquet")
        print(split, y.loc[:, live].shape, y.index[0].date(), y.index[-1].date())
    stock = ~meta["etf"].astype(bool)
    dev_rank = P["rank"].loc[:DEV_END]
    top = dev_rank.columns[(dev_rank <= 200).sum() >= 60]
    names = ROOT / "liquid_intraday.txt"
    if not names.exists():  # the downloaded chunks are numbered by this list, so it is written once
        names.write_text("\n".join(top))
    print("stocks", int(stock.sum()), "etfs", int((~stock).sum()), "intraday names", len(top))
    r = C[syms].pct_change(fill_method=None).where(member[syms])
    print("members/day", member.sum(axis=1).iloc[200::400].tolist(), "|r|>50%:", int((r.abs() > 0.5).sum().sum()),
          "nan share", float(np.isnan(r.where(member[syms]).to_numpy())[member[syms].to_numpy()].mean()))


if __name__ == "__main__":
    main()
