"""Base strategy library (SPEC §8.1). Each family has:

- a builder ``make(params, universe) -> Strategy``
- default parameter sets (textbook values, not fitted)
- an Optuna search space (fitted only on data up to ``validation.search_end``)
- a plain-English hypothesis: *why* it should work, not just the rule

Intraday (§8.1 #5) lives in ``quant.strategies.intraday`` and the LightGBM ranker (#12) in
``quant.strategies.ml_ranker``; they plug into the same research pipeline.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from statsmodels.tsa.stattools import coint

from quant.data.panel import MarketData
from quant.features import primitives as F
from quant.features.primitives import FeatureStore
from quant.features.regime import regime_labels
from quant.strategies.base import (
    Strategy,
    apply_short_policy,
    hold_between_rebalances,
    hold_from_rules,
    rebalance_mask,
    size_positions,
)

US_SECTORS = ["XLK", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLU", "XLB", "XLRE", "XLC", "SMH"]
CA_SECTORS = ["ZEB.TO", "XFN.TO", "XEG.TO", "XGD.TO", "XRE.TO"]
CA_ENERGY = ["XEG.TO", "CNQ.TO", "SU.TO", "CVE.TO", "IMO.TO"]
CA_EXPORTERS = ["CNQ.TO", "SU.TO", "CVE.TO", "IMO.TO", "NTR.TO", "CP.TO", "CNR.TO", "AEM.TO", "WPM.TO"]
GOLD = ["XGD.TO", "AEM.TO", "WPM.TO"]
PAIRS = [("RY.TO", "TD.TO"), ("BMO.TO", "BNS.TO"), ("CNQ.TO", "SU.TO"), ("CP.TO", "CNR.TO"),
         ("XOM", "CVX"), ("KO", "PEP"), ("V", "MA"), ("JPM", "BAC"), ("HD", "WMT"), ("MRK", "ABBV")]
# Themed pair baskets (D-038). Every pair is two close economic substitutes in the same currency:
# same products, customers or rate exposure, so a widening price gap is more likely noise than news.
PAIR_BASKETS: dict[str, list[tuple[str, str]]] = {
    "us_staples": [("KO", "PEP"), ("PG", "CL"), ("MO", "PM"), ("HSY", "MDLZ"), ("WMT", "COST")],
    "us_financials": [("JPM", "BAC"), ("V", "MA"), ("GS", "MS"), ("WFC", "C"), ("CME", "ICE")],
    "us_industrial_energy": [("XOM", "CVX"), ("COP", "EOG"), ("UNP", "CSX"), ("UPS", "FDX"), ("CAT", "DE"),
                             ("LMT", "NOC"), ("ADP", "PAYX")],
    "us_consumer_other": [("HD", "LOW"), ("MCD", "YUM"), ("T", "VZ"), ("DUK", "SO"), ("MRK", "ABBV"), ("ABT", "MDT")],
    "ca": [("RY.TO", "TD.TO"), ("BMO.TO", "BNS.TO"), ("CM.TO", "NA.TO"), ("CNQ.TO", "SU.TO"), ("CVE.TO", "IMO.TO"),
           ("ENB.TO", "TRP.TO"), ("CP.TO", "CNR.TO"), ("MFC.TO", "SLF.TO"), ("T.TO", "BCE.TO"), ("FTS.TO", "EMA.TO"),
           ("AEM.TO", "WPM.TO")],
    "etf": [("GLD", "SLV"), ("IEF", "TLT"), ("LQD", "HYG"), ("XLU", "XLRE"), ("XLE", "USO"), ("EFA", "EEM"),
            ("XLB", "XLI")],
}
ALL_PAIRS: list[tuple[str, str]] = [pr for b in PAIR_BASKETS.values() for pr in b]
RISKPARITY = ["SPY", "IEF", "GLD", "EFA", "XIU.TO", "ZAG.TO", "TLT"]


@dataclass
class Family:
    name: str
    make: Callable[[dict, list[str]], Strategy]
    defaults: list[tuple[dict, list[str]]]
    space: dict = field(default_factory=dict)  # param -> list of choices
    shadow_only: bool = False


def _not_risk_off(md: MarketData) -> pd.Series:
    return (regime_labels(md) != "RISK-OFF").astype(float)


# ---- 1. Trend / time-series momentum ---------------------------------------------------------
def make_trend_ma(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        fast = md.px("close")[cols].rolling(p["fast"], min_periods=p["fast"]).mean()
        slow = md.px("close")[cols].rolling(p["slow"], min_periods=p["slow"]).mean()
        held = hold_from_rules(md, cols, fast > slow, fast < slow, atr_k=p["atr_k"])
        return size_positions(held, md, "invvol", p.get("max_pos", 8), score=F.ret_n(md, 63)[cols])
    return Strategy("trend_ma", f"MA {p['fast']}/{p['slow']} trend", p, universe, fn,
                    hypothesis=(f"Hold assets whose {p['fast']}-day average is above their {p['slow']}-day average; exit on the "
                                f"cross back or a {p['atr_k']}×ATR stop. Rationale: investors under-react to news and then herd, so "
                                "established trends persist for months (time-series momentum, Moskowitz-Ooi-Pedersen 2012)."),
                    exit_rules={"opposite": True, "atr_k": p["atr_k"]}, expected_hold_days=40)


def make_donchian(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        ent = F.breakout_high(md, p["n_entry"])[cols] > 0
        ext = md.px("close")[cols] < md.px("low")[cols].shift(1).rolling(p["n_exit"]).min()
        held = hold_from_rules(md, cols, ent, ext, atr_k=p["atr_k"])
        return size_positions(held, md, "invvol", 8, score=F.ret_n(md, 63)[cols])
    return Strategy("donchian", f"Donchian {p['n_entry']}/{p['n_exit']}", p, universe, fn,
                    hypothesis=(f"Buy a close above the prior {p['n_entry']}-day high; sell below the {p['n_exit']}-day low or on a "
                                f"{p['atr_k']}×ATR stop. Rationale: a breakout to new highs means new information is being priced in "
                                "and the adjustment tends to continue (the classic turtle-trading channel rule)."),
                    exit_rules={"channel_exit": p["n_exit"], "atr_k": p["atr_k"]}, expected_hold_days=30)


def make_tsmom(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        mom = F.mom_skip(md, p["lookback"], 21)[cols]
        held = (mom > 0)
        w = size_positions(held, md, "invvol", p["max_pos"], score=mom)
        return hold_between_rebalances(w, rebalance_mask(md.dates, "monthly"))
    return Strategy("tsmom", f"TSMOM {p['lookback']}-1", p, universe, fn,
                    hypothesis=(f"Each month, hold assets with a positive {p['lookback'] // 21}-1 month return, sized by inverse "
                                "volatility. Rationale: time-series momentum, slow-moving capital and under-reaction make "
                                "past 12-month winners keep drifting; skipping the last month avoids short-term reversal."),
                    exit_rules={"rebalance": "monthly"}, expected_hold_days=63)


# ---- 2. Cross-sectional momentum on sector ETFs ---------------------------------------------
def make_xs_mom(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        score = F.mom_blend(md)[cols]
        rank = score.rank(axis=1, ascending=False)
        held = (rank <= p["top_n"]) & score.notna()
        if p.get("abs_filter", True):
            held &= score > 0
        w = held.astype(float) / p["top_n"]
        return hold_between_rebalances(w, rebalance_mask(md.dates, "weekly"))
    return Strategy("xs_momentum", f"Sector momentum top {p['top_n']}", p, universe, fn,
                    hypothesis=(f"Weekly, hold the {p['top_n']} sector ETFs with the best 3/6/12-month momentum (skipping the last "
                                "month), only if that momentum is positive. Rationale: industry momentum (Moskowitz-Grinblatt 1999); "
                                "sector news diffuses slowly, and skipping a month sidesteps the 1-month reversal effect."),
                    exit_rules={"rebalance": "weekly"}, expected_hold_days=20)


# ---- 3. Short-term mean reversion --------------------------------------------------------------
def make_rsi2(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        r2 = F.rsi(md, 2)[cols]
        above = md.px("close")[cols] > md.px("close")[cols].rolling(200, min_periods=200).mean()
        ext = md.px("close")[cols] > md.px("close")[cols].rolling(5).mean()
        held = hold_from_rules(md, cols, (r2 < p["thr"]) & above, ext, time_stop=p["max_hold"])
        return size_positions(held, md, "equal", p["max_pos"], score=-r2)
    return Strategy("rsi2", f"RSI(2)<{p['thr']} above 200DMA", p, universe, fn,
                    hypothesis=(f"Buy when RSI(2) drops below {p['thr']} while price is above its 200-day average; exit when price "
                                f"closes above its 5-day average or after {p['max_hold']} days. Rationale: in an uptrend, sharp "
                                "2-3 day selloffs are mostly liquidity-driven and revert (Connors); the 200DMA filter avoids "
                                "catching falling knives."),
                    exit_rules={"close_above_ma5": True, "time_stop": p["max_hold"]}, expected_hold_days=4,
                    single_stock_short_horizon=any(u.endswith("stock") for u in universe))


def make_ibs(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        x = F.ibs(md)[cols]
        held = hold_from_rules(md, cols, x < p["thr"], x > 0.8, time_stop=3)
        return size_positions(held, md, "equal", p["max_pos"], score=-x)
    return Strategy("ibs", f"IBS<{p['thr']}", p, universe, fn,
                    hypothesis=(f"Buy ETFs that close in the bottom {int(p['thr'] * 100)}% of their daily range; exit when they close "
                                "in the top 20% or after 3 days. Rationale: closing near the low reflects end-of-day selling "
                                "pressure that tends to reverse the next session in broad, liquid ETFs."),
                    exit_rules={"ibs_exit": 0.8, "time_stop": 3}, expected_hold_days=2)


def make_bollz(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        z = F.boll_z(md, 20)[cols]
        above = md.px("close")[cols] > md.px("close")[cols].rolling(200, min_periods=200).mean()
        held = hold_from_rules(md, cols, (z < -p["z"]) & above, z > 0, time_stop=10)
        return size_positions(held, md, "equal", p["max_pos"], score=-z)
    return Strategy("boll_z", f"Bollinger z<-{p['z']}", p, universe, fn,
                    hypothesis=(f"Buy names more than {p['z']} standard deviations below their 20-day mean while above the 200DMA; "
                                "exit back at the mean or after 10 days. Rationale: temporary dislocations in quality large caps "
                                "revert as liquidity providers step in."),
                    exit_rules={"exit_z": 0, "time_stop": 10}, expected_hold_days=5,
                    single_stock_short_horizon=any(u.endswith("stock") for u in universe))


def make_reversal(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        r5 = F.ret_n(md, 5)[cols]
        q = r5.rank(axis=1, pct=True)
        held = q <= p["quantile"]
        w = size_positions(held, md, "equal", p["max_pos"], score=-r5)
        return hold_between_rebalances(w, rebalance_mask(md.dates, "weekly"))
    return Strategy("reversal_5d", f"5-day reversal bottom {int(p['quantile'] * 100)}%", p, universe, fn,
                    hypothesis=("Each week, buy the large caps with the worst 5-day returns. Rationale: short-term (weekly) return "
                                "reversal from liquidity provision; losers that fell on non-fundamental flow bounce back "
                                "(Lehmann 1990, Lo-MacKinlay 1990)."),
                    exit_rules={"rebalance": "weekly"}, expected_hold_days=5, single_stock_short_horizon=True)


# ---- 4. Pairs -------------------------------------------------------------------------------
_COINT_CACHE: dict[tuple, pd.Series] = {}


def _coint_pvalues(md: MarketData, a: str, b: str, la: pd.Series, lb: pd.Series) -> pd.Series:
    """Engle-Granger p-value on the trailing 252 days, re-tested at each month end (NaN elsewhere).
    Memoised per (pair, panel span) because parameter searches reuse it many times."""
    key = (a, b, len(md.dates), md.dates[0], md.dates[-1])
    if key not in _COINT_CACHE:
        out = pd.Series(np.nan, index=md.dates)
        month_end = rebalance_mask(md.dates, "monthly")
        both = pd.concat([la, lb], axis=1).dropna()
        for d in md.dates[month_end.to_numpy()]:
            win = both.loc[:d].tail(252)
            if len(win) < 200:
                continue
            try:
                out.loc[d] = coint(win.iloc[:, 0], win.iloc[:, 1])[1]
            except Exception:
                out.loc[d] = 1.0
        _COINT_CACHE[key] = out
    return _COINT_CACHE[key]


def _pair_signals(md: MarketData, a: str, b: str, p: dict) -> tuple[pd.Series, pd.Series, pd.Series]:
    """Rolling hedge ratio (OLS on log prices, 252d) and spread z-score (60d); cointegration gate
    re-tested monthly on the trailing 252 days (Engle-Granger p < max_p)."""
    la, lb = np.log(md.px("close")[a]), np.log(md.px("close")[b])
    cov = la.rolling(252, min_periods=200).cov(lb)
    var = lb.rolling(252, min_periods=200).var()
    beta = cov / var
    spread = la - beta * lb
    z = (spread - spread.rolling(60, min_periods=40).mean()) / spread.rolling(60, min_periods=40).std()
    pvals = _coint_pvalues(md, a, b, la, lb)
    gate = (pvals < p["max_p"]).astype(float).where(pvals.notna()).ffill().fillna(0.0)
    return z, beta, gate


def _pair_list(p: dict) -> list[tuple[str, str]]:
    if p.get("pair"):
        a, _, b = p["pair"].partition("/")
        return [(a, b)]
    if p.get("basket"):
        return PAIR_BASKETS[p["basket"]]
    return PAIRS


def make_pairs(p, universe):
    long_short = p.get("long_short", False)
    wanted = _pair_list(p)

    def fn(md, st, s):
        w = pd.DataFrame(0.0, index=md.dates, columns=md.symbols)
        syms = set(s.symbols(md))
        pairs = [(a, b) for a, b in wanted if a in md.px("close") and b in md.px("close") and a in syms and b in syms]
        if not pairs:
            return w
        slot = 1.0 / len(pairs)
        for a, b in pairs:
            z, beta, gate = _pair_signals(md, a, b, p)
            ok = gate > 0
            # z < -entry: A cheap vs B → long A (laggard); z > +entry: B cheap → long B
            long_a = hold_from_rules(md, [a], pd.DataFrame({a: (z < -p["entry_z"]) & ok}),
                                     pd.DataFrame({a: z > -p["exit_z"]}), time_stop=p["max_hold"])[a]
            long_b = hold_from_rules(md, [b], pd.DataFrame({b: (z > p["entry_z"]) & ok}),
                                     pd.DataFrame({b: z < p["exit_z"]}), time_stop=p["max_hold"])[b]
            if long_short:
                w[a] += slot * 0.5 * (long_a.astype(float) - long_b.astype(float))
                w[b] += slot * 0.5 * (long_b.astype(float) - long_a.astype(float))
            else:
                w[a] += slot * long_a.astype(float)
                w[b] += slot * long_b.astype(float)
        return w
    tag = "L/S" if long_short else "long laggard"
    if p.get("pair"):
        family, label = ("pair_ls" if long_short else "pair"), f"Pair {p['pair']} {tag} z{p['entry_z']}"
        what = f"{p['pair'].replace('/', ' and ')}, close economic substitutes,"
    else:
        family = "pairs_ls" if long_short else "pairs"
        label = f"Pairs {p.get('basket', 'core')} {tag} z{p['entry_z']}"
        what = (f"the pairs in the '{p.get('basket', 'core')}' basket ("
                + ", ".join(f"{a}/{b}" for a, b in wanted[:4]) + (", ..." if len(wanted) > 4 else "") + ")")
    return Strategy(family, label, p, universe, fn,
                    hypothesis=(f"When {what} test as cointegrated (Engle-Granger p<{p['max_p']} on the last year, re-tested "
                                f"monthly), buy the laggard once the spread is {p['entry_z']}σ stretched and exit as it closes back "
                                f"to {p['exit_z']}σ or after {p['max_hold']} days. Rationale: substitutes share demand, costs and "
                                "rate exposure, so a relative-price gap is more often flow or noise than news, and it tends to close."
                                + (" Long/short version: also shorts the leader, so it earns from the gap closing "
                                   "whichever side moves. It trades with capital only when US shorting is on and "
                                   "both legs are US-listed (D-044); otherwise shadow only." if long_short else "")),
                    exit_rules={"exit_z": p["exit_z"], "time_stop": p["max_hold"]}, expected_hold_days=10,
                    shadow_only=long_short, long_short=long_short, single_stock_short_horizon=True)


# ---- 6. Overnight anomaly ---------------------------------------------------------------------
def make_overnight(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        w = pd.DataFrame(1.0 / len(cols), index=md.dates, columns=cols)
        if p.get("regime_filter"):
            w = w.mul(_not_risk_off(md), axis=0)
        return w
    return Strategy("overnight", "Overnight hold" + (" (regime filter)" if p.get("regime_filter") else ""), p, universe, fn,
                    hypothesis=("Buy at the close, sell at the next open. Rationale: most of the equity premium has historically "
                                "accrued overnight (Cooper-Cliff-Gulen 2008; Lou-Polk-Skouras 2019), but it trades twice a day, so "
                                "this tests whether real costs eat the anomaly."),
                    execution="close", exit_rules={"exit": "next open"}, expected_hold_days=1)


# ---- 7. Calendar effects ----------------------------------------------------------------------
def make_calendar(p, universe):
    kind = p["kind"]

    def fn(md, st, s):
        cols = s.symbols(md)
        if kind == "tom":
            flag = F.turn_of_month(md, p.get("before", 1), p.get("after", 3)).iloc[:, 0]
        elif kind == "pre_holiday":
            flag = F.pre_holiday(md, "US").iloc[:, 0]
        else:
            flag = F.december_window(md, 15).iloc[:, 0]
        return pd.DataFrame(np.repeat(flag.to_numpy()[:, None] / len(cols), len(cols), axis=1), index=md.dates, columns=cols)
    text = {"tom": "the last trading day of the month and the first three of the next",
            "pre_holiday": "the session before a market holiday",
            "december": "the second half of December"}[kind]
    why = {"tom": "month-end pension, payroll and index-rebalancing inflows are predictable (Ariel 1987; Lakonishok-Smidt 1988)",
           "pre_holiday": "short sellers cover and sentiment improves before holidays (Ariel 1990)",
           "december": "tax-loss selling ends mid-December and year-end window dressing/inflows lift prices"}[kind]
    return Strategy("calendar", f"Calendar: {kind}", p, universe, fn,
                    hypothesis=f"Hold the index only during {text}. Rationale: {why}. Tested, not assumed.",
                    exit_rules={"calendar": kind}, expected_hold_days=3)


# ---- 8. Low-volatility anomaly ----------------------------------------------------------------
def make_lowvol(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        v = F.realized_vol(md, p["lookback"])[cols]
        rank = v.rank(axis=1)
        held = (rank <= p["n"]) & v.notna()
        w = held.astype(float) / p["n"]
        return hold_between_rebalances(w, rebalance_mask(md.dates, "monthly"))
    return Strategy("low_vol", f"Low vol {p['n']} ({p['lookback']}d)", p, universe, fn,
                    hypothesis=(f"Monthly, hold the {p['n']} least volatile names by {p['lookback']}-day realized vol. Rationale: the "
                                "low-volatility anomaly: leverage-constrained investors overpay for high-beta stocks, so low-risk "
                                "stocks earn better risk-adjusted returns (Frazzini-Pedersen 2014)."),
                    exit_rules={"rebalance": "monthly"}, expected_hold_days=21)


# ---- 9. Canada-specific cross-asset -----------------------------------------------------------
def make_ca_energy(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        trend = F.aux_trend(md, "CL=F", p["n"]).iloc[:, 0]
        on = (trend > 0) & (_not_risk_off(md) > 0) if p.get("regime_filter", True) else (trend > 0)
        held = pd.DataFrame(np.repeat(on.to_numpy()[:, None], len(cols), axis=1), index=md.dates, columns=cols)
        return size_positions(held, md, "invvol", len(cols))
    return Strategy("ca_energy_wti", f"CA energy on WTI>{p['n']}DMA", p, universe, fn,
                    hypothesis=(f"Hold Canadian energy names (XEG, CNQ, SU, CVE, IMO) only when WTI is above its {p['n']}-day average "
                                "and the regime is not RISK-OFF. Rationale: TSX energy equities have high oil beta, so the commodity "
                                "trend should lead them; stepping aside in oil downtrends cuts the worst drawdowns."),
                    exit_rules={"condition": "WTI trend turns negative"}, expected_hold_days=30)


def make_ca_banks(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        m = md.macro
        if "BOC_GOC_10Y" not in m or "BOC_GOC_2Y" not in m:
            return pd.DataFrame(0.0, index=md.dates, columns=cols)
        slope = (m["BOC_GOC_10Y"] - m["BOC_GOC_2Y"]).reindex(md.dates).ffill()
        on = slope > slope.rolling(p["n"], min_periods=p["n"] // 2).mean()
        return pd.DataFrame(np.repeat(on.to_numpy(float)[:, None] / len(cols), len(cols), axis=1), index=md.dates, columns=cols)
    return Strategy("ca_banks_curve", f"CA banks on GoC steepening ({p['n']}d)", p, universe, fn,
                    hypothesis=(f"Hold Canadian bank ETFs (ZEB) when the GoC 10y-2y slope is above its {p['n']}-day average. "
                                "Rationale: banks borrow short and lend long, so a steepening curve widens net interest margins, "
                                "which the market tends to price in with a lag."),
                    exit_rules={"condition": "curve slope falls below average"}, expected_hold_days=40)


def make_cad_regime(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        exporters = [c for c in cols if c in CA_EXPORTERS]
        trend = F.aux_trend(md, "CAD=X", p["n"]).iloc[:, 0]  # USDCAD above MA → CAD weakening
        w = pd.DataFrame(0.0, index=md.dates, columns=cols)
        if exporters:
            w[exporters] = np.repeat(((trend > 0).to_numpy(float) / len(exporters))[:, None], len(exporters), axis=1)
        if "XIU.TO" in cols:
            w["XIU.TO"] = (trend <= 0).astype(float)
        return w
    return Strategy("ca_cad_regime", f"CAD regime tilt ({p['n']}d)", p, universe, fn,
                    hypothesis=(f"When USDCAD is above its {p['n']}-day average (CAD weakening), hold TSX exporters (energy, "
                                "fertilizer, rails, gold); otherwise hold the broad XIU. Rationale: exporters earn USD and report in "
                                "CAD, so a weaker loonie lifts their margins."),
                    exit_rules={"condition": "USDCAD trend flips"}, expected_hold_days=30)


def make_gold_miners(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        g = F.aux_trend(md, "GC=F", p["n"]).iloc[:, 0] > 0
        if p.get("real_yield_filter", True) and "DGS10" in md.macro:
            ry = md.macro["DGS10"].reindex(md.dates).ffill()
            g &= (ry - ry.shift(20)) < 0  # nominal 10y falling over 20d ≈ real-yield pressure easing
        held = pd.DataFrame(np.repeat(g.to_numpy()[:, None], len(cols), axis=1), index=md.dates, columns=cols)
        return size_positions(held, md, "invvol", len(cols))
    return Strategy("ca_gold_miners", f"Gold miners on gold>{p['n']}DMA", p, universe, fn,
                    hypothesis=(f"Hold XGD/AEM/WPM when gold is above its {p['n']}-day average"
                                + (" and US 10y yields are falling" if p.get("real_yield_filter", True) else "") +
                                ". Rationale: miners are leveraged to the gold price (high operating leverage), and falling real "
                                "yields lower the opportunity cost of holding gold."),
                    exit_rules={"condition": "gold trend / yield filter fails"}, expected_hold_days=30)


# ---- 10b. Added families (D-038) --------------------------------------------------------------
SECTOR_ETF = {
    "US": {"Information Technology": "XLK", "Financials": "XLF", "Energy": "XLE", "Health Care": "XLV",
           "Consumer Discretionary": "XLY", "Consumer Staples": "XLP", "Industrials": "XLI",
           "Communication Services": "XLC", "Materials": "XLB", "Utilities": "XLU", "Real Estate": "XLRE"},
    "CA": {"Financials": "XFN.TO", "Energy": "XEG.TO", "Real Estate": "XRE.TO"},
}
CA_BROAD = "XIU.TO"


def _sector_etf(md: MarketData, sym: str) -> str | None:
    mkt, sec = md.meta.at[sym, "market"], md.meta.at[sym, "sector"]
    etf = SECTOR_ETF.get(mkt, {}).get(sec) or (CA_BROAD if mkt == "CA" else "SPY")
    return etf if etf in md.close.columns else None


def make_sector_rel(p, universe):
    """Stock vs its sector ETF: buy names whose idiosyncratic (sector-hedged) move is stretched down."""
    def fn(md, st, s):
        cols = s.symbols(md)
        rets = md.px("close").pct_change(fill_method=None)
        k = p["lookback"]
        z = pd.DataFrame(np.nan, index=md.dates, columns=cols)
        for c in cols:
            etf = _sector_etf(md, c)
            if etf is None or etf == c:
                continue
            beta = rets[c].rolling(252, min_periods=126).cov(rets[etf]) / rets[etf].rolling(252, min_periods=126).var()
            resid = rets[c] - beta * rets[etf]
            rk = resid.rolling(k, min_periods=k).sum()
            z[c] = rk / (resid.rolling(252, min_periods=126).std() * np.sqrt(k))
        held = hold_from_rules(md, cols, z < -p["entry_z"], z > -p["exit_z"], time_stop=p["max_hold"])
        return size_positions(held, md, "equal", p["max_pos"], score=-z)
    return Strategy("sector_rel", f"Sector-relative reversion {p['lookback']}d z<-{p['entry_z']}", p, universe, fn,
                    hypothesis=(f"Hedge each stock against its sector ETF (rolling 1-year beta) and buy it when its {p['lookback']}-day "
                                f"sector-relative return is {p['entry_z']}σ below normal; exit back near {p['exit_z']}σ or after "
                                f"{p['max_hold']} days. Rationale: a stock that lags its own sector without company news has usually "
                                "been hit by flow (fund selling, index trades); the sector link pulls it back (residual reversal, "
                                "Blitz et al. 2013)."),
                    exit_rules={"exit_z": p["exit_z"], "time_stop": p["max_hold"]}, expected_hold_days=8,
                    single_stock_short_horizon=True)


def make_dual_mom(p, universe):
    """Antonacci dual momentum: best risky asset by relative momentum, if it beats cash; else bonds."""
    def fn(md, st, s):
        cols = s.symbols(md)
        risky = [c for c in p["risky"] if c in cols]
        safe, cash = p["safe"], p["cash"]
        w = pd.DataFrame(0.0, index=md.dates, columns=cols)
        if not risky or safe not in cols or cash not in cols:
            return w
        m = F.ret_n(md, p["lookback"])
        best_ret = m[risky].max(axis=1)
        best = m[risky].fillna(-np.inf).idxmax(axis=1).where(best_ret.notna())
        go = (best_ret > m[cash]) & best_ret.notna()
        for c in risky:
            w[c] = ((best == c) & go).astype(float)
        w[safe] = ((~go) & m[safe].notna()).astype(float)
        return hold_between_rebalances(w, rebalance_mask(md.dates, "monthly"))
    return Strategy("dual_momentum", f"Dual momentum {'/'.join(p['risky'])} {p['lookback']}d", p, universe, fn,
                    hypothesis=(f"Monthly, hold whichever of {', '.join(p['risky'])} has the best {p['lookback']}-day return, but "
                                f"only if it beats cash ({p['cash']}); otherwise hold bonds ({p['safe']}). Rationale: relative "
                                "momentum picks the strongest market and absolute momentum steps aside in bear markets, which cut "
                                "drawdowns historically (Antonacci 2014)."),
                    exit_rules={"rebalance": "monthly"}, expected_hold_days=63)


def make_vol_target(p, universe):
    """Volatility-managed exposure: scale a single index to a target volatility."""
    def fn(md, st, s):
        cols = s.symbols(md)
        w = pd.DataFrame(0.0, index=md.dates, columns=cols)
        if not cols:
            return w
        c = cols[0]
        rv = F.realized_vol(md, p["lookback"])[c]
        w[c] = (p["target"] / rv).clip(upper=1.0).fillna(0.0)
        return hold_between_rebalances(w, rebalance_mask(md.dates, "weekly"))
    return Strategy("vol_target", f"Vol target {int(p['target'] * 100)}% on {universe[0]}", p, universe, fn,
                    hypothesis=(f"Hold {universe[0]} at a weight of {int(p['target'] * 100)}% ÷ its {p['lookback']}-day realized "
                                "volatility (never above 100%), reset weekly. Rationale: volatility clusters but expected returns "
                                "don't rise as fast, so cutting exposure when vol is high improves risk-adjusted returns "
                                "(Moreira-Muir 2017, volatility-managed portfolios)."),
                    exit_rules={"rebalance": "weekly"}, expected_hold_days=20)


def make_high52(p, universe):
    """52-week-high momentum: hold stocks trading closest to their 1-year high."""
    def fn(md, st, s):
        cols = s.symbols(md)
        ratio = md.px("close")[cols] / md.px("close")[cols].rolling(252, min_periods=200).max()
        rank = ratio.rank(axis=1, ascending=False)
        held = (rank <= p["n"]) & (ratio >= p["min_ratio"])
        w = size_positions(held, md, "equal", p["n"], score=ratio)
        return hold_between_rebalances(w, rebalance_mask(md.dates, "monthly"))
    return Strategy("high52", f"52-week-high top {p['n']}", p, universe, fn,
                    hypothesis=(f"Monthly, hold the {p['n']} stocks closest to their 52-week high (at least "
                                f"{int(p['min_ratio'] * 100)}% of it). Rationale: investors anchor on the 52-week high and are slow "
                                "to push prices through it, so stocks near their highs keep drifting up as good news gets priced "
                                "in (George-Hwang 2004)."),
                    exit_rules={"rebalance": "monthly"}, expected_hold_days=21)


# ---- 11. Inverse-vol baseline -----------------------------------------------------------------
def make_invvol(p, universe):
    def fn(md, st, s):
        cols = s.symbols(md)
        held = pd.DataFrame(True, index=md.dates, columns=cols) & md.px("close")[cols].notna()
        w = size_positions(held, md, "invvol", len(cols), vol_n=p["lookback"])
        return hold_between_rebalances(w, rebalance_mask(md.dates, "monthly"))
    return Strategy("inverse_vol", "Inverse-vol baseline", p, universe, fn,
                    hypothesis=("Benchmark-style baseline: hold a diversified US/Canada stock, bond and gold mix weighted by inverse "
                                "volatility, rebalanced monthly. Every active strategy has to beat this to justify its turnover."),
                    exit_rules={"rebalance": "monthly"}, expected_hold_days=63)


def _basket_universe(b: str) -> list[str]:
    return sorted({x for pr in PAIR_BASKETS[b] for x in pr})


FAMILIES: dict[str, Family] = {
    "trend_ma": Family("trend_ma", make_trend_ma,
                       [({"fast": 20, "slow": 50, "atr_k": 3}, ["us_etf"]), ({"fast": 50, "slow": 200, "atr_k": 3}, ["us_etf"]),
                        ({"fast": 50, "slow": 200, "atr_k": 3}, ["ca_etf"])],
                       {"fast": [10, 20, 30, 50], "slow": [50, 100, 150, 200], "atr_k": [2.0, 3.0, 4.0]}),
    "donchian": Family("donchian", make_donchian,
                       [({"n_entry": 20, "n_exit": 10, "atr_k": 2}, ["us_etf"]), ({"n_entry": 55, "n_exit": 20, "atr_k": 3}, ["us_etf", "ca_etf"])],
                       {"n_entry": [20, 40, 55, 100], "n_exit": [10, 20], "atr_k": [2.0, 3.0, 4.0]}),
    "tsmom": Family("tsmom", make_tsmom,
                    [({"lookback": 252, "max_pos": 10}, ["us_etf"]), ({"lookback": 252, "max_pos": 6}, ["ca_etf"])],
                    {"lookback": [126, 189, 252], "max_pos": [5, 8, 10]}),
    "xs_momentum": Family("xs_momentum", make_xs_mom,
                          [({"top_n": 3}, US_SECTORS), ({"top_n": 2}, CA_SECTORS), ({"top_n": 4}, US_SECTORS + CA_SECTORS)],
                          {"top_n": [2, 3, 4, 5]}),
    "rsi2": Family("rsi2", make_rsi2,
                   [({"thr": 10, "max_hold": 5, "max_pos": 5}, ["us_etf"]), ({"thr": 10, "max_hold": 5, "max_pos": 8}, ["us_stock"]),
                    ({"thr": 10, "max_hold": 5, "max_pos": 6}, ["ca_stock"])],
                   {"thr": [5, 10, 15, 20], "max_hold": [3, 5, 8], "max_pos": [5, 8]}),
    "ibs": Family("ibs", make_ibs, [({"thr": 0.2, "max_pos": 5}, ["us_etf"]), ({"thr": 0.2, "max_pos": 4}, ["ca_etf"])],
                  {"thr": [0.1, 0.15, 0.2, 0.25], "max_pos": [3, 5]}),
    "boll_z": Family("boll_z", make_bollz, [({"z": 2.0, "max_pos": 8}, ["us_stock"]), ({"z": 2.0, "max_pos": 6}, ["ca_stock"])],
                     {"z": [1.5, 2.0, 2.5], "max_pos": [5, 8]}),
    "reversal_5d": Family("reversal_5d", make_reversal, [({"quantile": 0.2, "max_pos": 8}, ["us_stock"])],
                          {"quantile": [0.1, 0.2, 0.3], "max_pos": [5, 8, 10]}),
    "pairs": Family("pairs", make_pairs,
                    [({"entry_z": 2.0, "exit_z": 0.5, "max_hold": 20, "max_p": 0.05}, ["us_stock", "ca_stock"])]
                    + [({"basket": b, "entry_z": 2.0, "exit_z": 0.5, "max_hold": 20, "max_p": 0.10}, _basket_universe(b))
                       for b in PAIR_BASKETS],
                    {"entry_z": [1.5, 2.0, 2.5], "exit_z": [0.0, 0.5], "max_hold": [10, 20], "max_p": [0.05, 0.10]}),
    "pairs_ls": Family("pairs_ls", make_pairs,
                       [({"entry_z": 2.0, "exit_z": 0.5, "max_hold": 20, "max_p": 0.05, "long_short": True}, ["us_stock", "ca_stock"])]
                       + [({"basket": b, "entry_z": 2.0, "exit_z": 0.5, "max_hold": 20, "max_p": 0.10, "long_short": True},
                           _basket_universe(b)) for b in PAIR_BASKETS],
                       {}, shadow_only=True),
    # one strategy per pair, so each relationship (KO/PEP, HD/LOW, ...) earns its own record
    "pair": Family("pair", make_pairs,
                   [({"pair": f"{a}/{b}", "entry_z": 2.0, "exit_z": 0.5, "max_hold": 20, "max_p": 0.10}, [a, b])
                    for a, b in ALL_PAIRS], {}),
    "pair_ls": Family("pair_ls", make_pairs,
                      [({"pair": f"{a}/{b}", "entry_z": 2.0, "exit_z": 0.5, "max_hold": 20, "max_p": 0.10, "long_short": True},
                        [a, b]) for a, b in ALL_PAIRS], {}, shadow_only=True),
    "overnight": Family("overnight", make_overnight,
                        [({"regime_filter": False}, ["SPY", "QQQ"]), ({"regime_filter": True}, ["SPY", "QQQ"]),
                         ({"regime_filter": False}, ["XIU.TO"])], {}),
    "calendar": Family("calendar", make_calendar,
                       [({"kind": "tom"}, ["SPY"]), ({"kind": "tom"}, ["XIU.TO"]), ({"kind": "pre_holiday"}, ["SPY"]),
                        ({"kind": "december"}, ["SPY", "IWM"])], {}),
    "low_vol": Family("low_vol", make_lowvol, [({"n": 8, "lookback": 63}, ["us_stock"]), ({"n": 6, "lookback": 63}, ["ca_stock"])],
                      {"n": [5, 8, 10], "lookback": [21, 63, 126]}),
    "ca_energy_wti": Family("ca_energy_wti", make_ca_energy, [({"n": 50, "regime_filter": True}, CA_ENERGY)],
                            {"n": [20, 50, 100], "regime_filter": [True, False]}),
    "ca_banks_curve": Family("ca_banks_curve", make_ca_banks, [({"n": 63}, ["ZEB.TO"])], {"n": [21, 63, 126]}),
    "ca_cad_regime": Family("ca_cad_regime", make_cad_regime, [({"n": 50}, CA_EXPORTERS + ["XIU.TO"])], {"n": [20, 50, 100]}),
    "ca_gold_miners": Family("ca_gold_miners", make_gold_miners, [({"n": 50, "real_yield_filter": True}, GOLD)],
                             {"n": [20, 50, 100], "real_yield_filter": [True, False]}),
    "sector_rel": Family("sector_rel", make_sector_rel,
                         [({"lookback": 5, "entry_z": 2.0, "exit_z": 0.5, "max_hold": 10, "max_pos": 8}, ["us_stock"]),
                          ({"lookback": 5, "entry_z": 2.0, "exit_z": 0.5, "max_hold": 10, "max_pos": 6}, ["ca_stock"]),
                          ({"lookback": 10, "entry_z": 2.0, "exit_z": 0.5, "max_hold": 15, "max_pos": 8}, ["us_stock"])],
                         {"lookback": [3, 5, 10, 20], "entry_z": [1.5, 2.0, 2.5], "exit_z": [0.0, 0.5],
                          "max_hold": [5, 10, 15], "max_pos": [5, 8, 10]}),
    "dual_momentum": Family("dual_momentum", make_dual_mom,
                            [({"risky": ["SPY", "EFA"], "safe": "IEF", "cash": "SHY", "lookback": 252}, ["SPY", "EFA", "IEF", "SHY"]),
                             ({"risky": ["SPY", "EFA", "EEM"], "safe": "IEF", "cash": "SHY", "lookback": 252},
                              ["SPY", "EFA", "EEM", "IEF", "SHY"]),
                             ({"risky": ["SPY", "QQQ", "IWM"], "safe": "TLT", "cash": "SHY", "lookback": 126},
                              ["SPY", "QQQ", "IWM", "TLT", "SHY"])],
                            {"lookback": [63, 126, 189, 252]}),
    "vol_target": Family("vol_target", make_vol_target,
                         [({"target": 0.12, "lookback": 20}, ["SPY"]), ({"target": 0.15, "lookback": 20}, ["QQQ"]),
                          ({"target": 0.10, "lookback": 20}, ["XIU.TO"])],
                         {"target": [0.08, 0.10, 0.12, 0.15], "lookback": [10, 20, 63]}),
    "high52": Family("high52", make_high52,
                     [({"n": 10, "min_ratio": 0.9}, ["us_stock"]), ({"n": 6, "min_ratio": 0.9}, ["ca_stock"])],
                     {"n": [5, 8, 10, 15], "min_ratio": [0.85, 0.9, 0.95]}),
    "inverse_vol": Family("inverse_vol", make_invvol, [({"lookback": 63}, RISKPARITY)], {}),
}


def base_strategies(cfg: dict | None = None) -> list[Strategy]:
    out = []
    for fam in FAMILIES.values():
        for params, universe in fam.defaults:
            s = fam.make(dict(params), list(universe))
            out.append(apply_short_policy(s, cfg, fam.shadow_only))
    return out


def interlisted_gap(md: MarketData) -> pd.DataFrame:
    """Research/data-quality panel only (NOT a strategy): TSX price vs NYSE price × USDCAD."""
    fx = md.aux.get("CAD=X")
    rows = {}
    for ca, us in md.meta["interlisted_pair"].dropna().items():
        if ca.endswith(".TO") and us in md.close_raw and ca in md.close_raw and fx is not None:
            rows[ca] = md.close_raw[ca] / (md.close_raw[us] * fx) - 1
    return pd.DataFrame(rows)


_ = FeatureStore  # re-exported for type hints in callers
