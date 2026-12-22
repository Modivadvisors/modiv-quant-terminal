"""Turn the downloaded bars into the research panels and seal the exam period.

    python research/lab/build.py          # panel/dev and panel/exam
    python research/lab/build.py next     # panel/dev_next: ranks 1,001-2,000, for replications

``panel/dev``    : 2016-01-01 .. 2023-12-31. The only data researchers may look at.
``panel/exam``   : full history through 2026-12-18. Read only by ``lab.exam`` (once per finalist).

Universe: on each day, the 1,000 names (stocks and ETFs) with the highest median dollar volume over the
previous 63 sessions, price of at least $5 on the day before, and 126 sessions of history. It is rebuilt
from what was knowable on that day, and delisted names stay in, so there is no survivorship bias from
picking today's winners. Known limit: tickers reused by a new company are stitched together by the vendor.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2] / "engine" / ".cache" / "research"
DEV_END = "2023-12-31"
FIELDS = ("open", "high", "low", "close", "volume", "vwap", "trades")
TOP = 1000
NEXT = (1001, 2000)  # a second, disjoint universe: replication on stocks the first tests never saw


def etf_mask(a: pd.DataFrame) -> pd.Series:
    n = a["name"].fillna("").str.upper()
    word = n.str.contains(r"\bETF\b|\bETN\b|\bFUND\b|ISHARES|PROSHARES|DIREXION|SPDR|INVESCO QQQ|VANGUARD|WISDOMTREE|VANECK|"
                          r"GLOBAL X|FIRST TRUST .*(?:INDEX|ALPHADEX)|ULTRAPRO|GRAYSCALE|GRANITESHARES|\bLEVERAGE SHARES\b")
    return word | a["exchange"].isin(["ARCA", "BATS"])


def twins(V: pd.DataFrame, status: pd.Series) -> dict[str, pd.Series]:
    """Old and new tickers of one company carry the same history (FB and META). Returns, for the ticker to blank,
    the days to blank. Day by day, because the old ticker can later belong to another company (FB is now an ETF)."""
    v = V.to_numpy(dtype="float64")
    pairs = set()
    for t in range(60, len(V), 40):  # equal volume on a probe day is a match worth checking
        groups = pd.Series(range(V.shape[1])).groupby(v[t]).agg(list)
        for ix in groups[groups.str.len() > 1]:
            pairs |= {(a, b) for a in ix for b in ix if a < b}
    out: dict[str, pd.Series] = {}
    for a, b in sorted(pairs):
        same = v[:, a] == v[:, b]
        if same.sum() <= 40:
            continue
        hit = np.flatnonzero(same)
        end, span = hit[-1], slice(hit[0], hit[-1] + 1)
        both = np.isfinite(v[span, a]) & np.isfinite(v[span, b])
        if same.sum() < 0.9 * both.sum() or np.median(v[same, a]) < 5000:  # chance matches between thinly traded names
            continue
        after = slice(end + 1, end + 6)  # the ticker that carries on is the one to keep

        def score(i: int, after: slice = after) -> tuple:
            return (np.isfinite(v[after, i]).sum(), status.get(V.columns[i]) == "active", np.isfinite(v[:, i]).sum())

        old = V.columns[min((a, b), key=score)]
        out[old] = out.get(old, False) | pd.Series(same, V.index)
    return out


def main() -> None:
    second = len(sys.argv) > 1 and sys.argv[1] == "next"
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
    dup = twins(P["volume"], status)
    print("duplicate tickers blanked", {k: int(x.sum()) for k, x in dup.items()})
    for x in P.values():
        for sym, days in dup.items():
            x.loc[days, sym] = np.nan
    C = P["close"]
    med = (C * P["volume"]).rolling(63, min_periods=42).median().shift(1)
    # the 'all'-adjusted price is below the real one for dividend payers, so this $5 floor is slightly strict
    ok = (C.shift(1) >= 5) & (C.notna().cumsum().shift(1) >= 126)
    rank = med.where(ok).rank(axis=1, ascending=False)
    member = (rank >= NEXT[0]) & (rank <= NEXT[1]) if second else rank <= TOP
    if second:
        member["SPY"] = rank["SPY"].notna()  # the hedge and the market factor
    syms = member.columns[member.any()]
    P = {f: x[syms].astype("float32") for f, x in P.items()}
    P["member"], P["adv"], P["rank"] = member[syms], med[syms].astype("float32"), rank[syms].astype("float32")
    a = pd.read_parquet(ROOT / "assets.parquet").drop_duplicates("symbol").set_index("symbol")
    a["etf"] = etf_mask(a)
    meta = a.reindex(syms)[["name", "exchange", "status", "etf", "shortable", "easy_to_borrow"]]
    for split, end in ((("dev_next", DEV_END),) if second else (("dev", DEV_END), ("exam", None))):
        d = ROOT / "panel" / split
        d.mkdir(parents=True, exist_ok=True)
        for f, x in P.items():
            y = x.loc[:end]
            live = P["member"].loc[:end].any()
            y.loc[:, live].to_parquet(d / f"{f}.parquet")
        meta.loc[P["member"].loc[:end].any()].to_parquet(d / "meta.parquet")
        print(split, y.loc[:, live].shape, y.index[0].date(), y.index[-1].date())
    if second:
        return
    stock = ~meta["etf"].astype(bool)
    dev_rank = P["rank"].loc[:DEV_END].where(P["member"].loc[:DEV_END])
    top = dev_rank.median()[dev_rank.notna().sum() > 1000].nsmallest(160).index
    names = ROOT / "liquid_intraday.txt"
    if not names.exists():  # the downloaded chunks are numbered by this list, so it is written once
        names.write_text("\n".join(top))
    print("stocks", int(stock.sum()), "etfs", int((~stock).sum()), "intraday names", len(top))
    r = C[syms].pct_change(fill_method=None).where(member[syms])
    print("members/day", member.sum(axis=1).iloc[200::400].tolist(), "|r|>50%:", int((r.abs() > 0.5).sum().sum()),
          "nan share", float(np.isnan(r.where(member[syms]).to_numpy())[member[syms].to_numpy()].mean()))


if __name__ == "__main__":
    main()
