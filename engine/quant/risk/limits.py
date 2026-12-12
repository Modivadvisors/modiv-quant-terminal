"""Hard risk limits and kill switches (SPEC §9.1, D-044). Every limit is unit tested.

``apply_limits`` takes the allocator's book-level target weights (fraction of *consolidated* equity,
by symbol; negative = short) and returns clipped weights plus one ``Intervention`` per change:

1. Shorts. With ``allow_short_us: false`` every negative weight → 0 (long-only). With it on (D-044,
   Kai's 130/30 choice): shorts only in the US sleeve (the TSX sim can't short) and only in symbols
   Alpaca reports as shortable and easy to borrow (``shortable``; unknown → not allowed).
2. Single-name caps: longs ≤ 15% of total equity per stock, ≤ 25% per ETF; shorts ≤ ``max_short_single``.
3. Sector caps: longs ≤ 30% per sector and shorts ≤ 30% per sector, across both countries (sector ETFs
   count toward their sector). Broad-market, bond and currency ETFs are exempt (``risk.sector_cap_exempt``).
4. Sleeve exposure. CA: longs ≤ 100% of the CA sleeve (no leverage). US, long-only: longs ≤ 100%.
   US with shorts: longs ≤ ``max_long_us`` (130%), shorts ≤ ``max_short_us`` (30%) and net (longs −
   shorts) ≤ ``max_net_us`` (100%) of the US sleeve, so the extra longs are paid for by short proceeds.

Kill switches (``KillSwitch.evaluate``): consolidated equity ≤ −3% on the day → flatten (shorts are
bought back) and halt until the next session; ≤ −7% on the week → halt until Kai sets
``TRADING_ENABLED`` back to true.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd


@dataclass
class Intervention:
    rule: str
    symbol: str | None
    before: float
    after: float
    detail: str

    def row(self) -> dict:
        return {"rule": self.rule, "symbol": self.symbol, "before": self.before, "after": self.after, "detail": self.detail}


def apply_limits(target: dict[str, float], meta: pd.DataFrame, risk_cfg: dict, sleeve_equity_usd: dict[str, float],
                 total_equity_usd: float, shortable: set[str] | None = None) -> tuple[dict[str, float], list[Intervention]]:
    w = {s: float(v) for s, v in target.items() if v}
    log: list[Intervention] = []
    shorts_on = bool(risk_cfg.get("allow_short_us", False))

    # 1. shorts
    for s in list(w):
        if w[s] >= 0:
            continue
        why = None
        if not shorts_on:
            why = "short weights are not allowed with capital (long-only)"
        elif _market(meta, s) != "US":
            why = "shorting is US-only (the TSX simulator can't short)"
        elif s not in (shortable or set()):
            why = "not shortable / not easy to borrow at Alpaca"
        if why:
            log.append(Intervention("long_only" if not shorts_on else "short_not_allowed", s, w[s], 0.0, why))
            w.pop(s)

    # 2. single-name caps
    for s in list(w):
        at = meta.at[s, "asset_type"] if s in meta.index else "stock"
        cap = risk_cfg["max_single_etf"] if at == "etf" else risk_cfg["max_single_stock"]
        if w[s] > cap + 1e-12:
            log.append(Intervention("single_name_cap", s, w[s], cap, f"{at} cap {cap:.0%} of total equity"))
            w[s] = cap
        scap = min(cap, risk_cfg.get("max_short_single", 0.05))
        if w[s] < -scap - 1e-12:
            log.append(Intervention("short_name_cap", s, w[s], -scap, f"short cap {scap:.0%} of total equity per name"))
            w[s] = -scap

    # 3. sector caps (longs and shorts separately)
    exempt = set(risk_cfg.get("sector_cap_exempt", []))
    for sign, label in ((1, "long"), (-1, "short")):
        by_sector: dict[str, list[str]] = {}
        for s in w:
            if w[s] * sign <= 0:
                continue
            sec = meta.at[s, "sector"] if s in meta.index else "Unknown"
            if sec not in exempt:
                by_sector.setdefault(sec, []).append(s)
        for sec, syms in by_sector.items():
            tot = sum(abs(w[s]) for s in syms)
            if tot > risk_cfg["max_sector"] + 1e-12:
                k = risk_cfg["max_sector"] / tot
                for s in syms:
                    log.append(Intervention("sector_cap", s, w[s], w[s] * k,
                                            f"{sec} {label}s at {tot:.1%} > {risk_cfg['max_sector']:.0%}"))
                    w[s] *= k

    # 4. sleeve exposure (weights are of total equity → dollars)
    def scale(syms: list[str], k: float, rule: str, detail: str) -> None:
        for s in syms:
            log.append(Intervention(rule, s, w[s], w[s] * k, detail))
            w[s] *= k

    for sleeve in ("US", "CA"):
        eq = max(sleeve_equity_usd.get(sleeve, 0.0), 0.0)
        longs = [s for s in w if _market(meta, s) == sleeve and w[s] > 0]
        shorts = [s for s in w if _market(meta, s) == sleeve and w[s] < 0]
        L = sum(w[s] for s in longs) * total_equity_usd
        if sleeve == "US" and shorts_on:
            S = -sum(w[s] for s in shorts) * total_equity_usd
            s_lim = risk_cfg.get("max_short_us", 0.30) * eq
            if shorts and S > s_lim + 1e-6:
                scale(shorts, s_lim / S, "sleeve_short", f"US shorts ${S:,.0f} > ${s_lim:,.0f} "
                                                         f"({risk_cfg.get('max_short_us', 0.30):.0%} of the sleeve)")
                S = s_lim
            l_lim = min(risk_cfg.get("max_long_us", 1.30) * eq, risk_cfg.get("max_net_us", 1.00) * eq + S)
            if longs and L > l_lim + 1e-6:
                scale(longs, l_lim / L if L > 0 else 0.0, "sleeve_long",
                      f"US longs ${L:,.0f} > ${l_lim:,.0f} (≤ {risk_cfg.get('max_long_us', 1.30):.0%} gross long, "
                      f"net ≤ {risk_cfg.get('max_net_us', 1.00):.0%} of the sleeve)")
        else:
            limit = risk_cfg["max_gross_per_sleeve"] * eq
            if longs and L > limit + 1e-6:
                scale(longs, limit / L if L > 0 else 0.0, "sleeve_gross",
                      f"{sleeve} sleeve gross ${L:,.0f} > ${limit:,.0f} (no leverage)")
    return {s: v for s, v in w.items() if abs(v) > 1e-9}, log


def _market(meta: pd.DataFrame, s: str) -> str:
    if s in meta.index:
        return meta.at[s, "market"]
    return "CA" if s.endswith(".TO") else "US"


def stale_symbols(quote_ages_min: dict[str, float], meta: pd.DataFrame, data_cfg: dict) -> set[str]:
    """Symbols whose latest price is older than the staleness limit (they must not trade)."""
    out = set()
    for s, age in quote_ages_min.items():
        lim = data_cfg["staleness_minutes_live_ca"] if _market(meta, s) == "CA" else data_cfg["staleness_minutes_live"]
        if age is None or not (age <= lim):
            out.add(s)
    return out


def in_earnings_blackout(symbol: str, today: pd.Timestamp, earnings: dict[str, list[pd.Timestamp]], days: int,
                         market: str = "US") -> bool:
    """True if ``symbol`` reports within ±``days`` trading sessions of ``today``."""
    from quant.calendars import get_calendar

    dates = earnings.get(symbol) or []
    if not dates:
        return False
    cal = get_calendar(market)
    t = pd.Timestamp(today).normalize()
    sess = cal.sessions_in_range(t - pd.Timedelta(days=days * 2 + 7), t + pd.Timedelta(days=days * 2 + 7))
    if len(sess) == 0:
        return False
    i = sess.searchsorted(t)
    lo = sess[max(i - days, 0)]
    hi = sess[min(i + days, len(sess) - 1)]
    return any(lo <= pd.Timestamp(d).normalize() <= hi for d in dates)


# ---- kill switches ---------------------------------------------------------------------------
@dataclass
class KillDecision:
    action: str  # none | flatten_daily | halt_weekly
    day_return: float
    week_return: float
    reason: str


def evaluate_kill(equity_now: float, equity_prev_close: float, equity_week_start: float, risk_cfg: dict) -> KillDecision:
    d = equity_now / equity_prev_close - 1 if equity_prev_close > 0 else 0.0
    w = equity_now / equity_week_start - 1 if equity_week_start > 0 else 0.0
    if w <= risk_cfg["weekly_loss_kill"]:
        return KillDecision("halt_weekly", d, w, f"weekly loss {w:.2%} ≤ {risk_cfg['weekly_loss_kill']:.0%}: "
                                                 "flatten and halt until TRADING_ENABLED is set back to true")
    if d <= risk_cfg["daily_loss_kill"]:
        return KillDecision("flatten_daily", d, w, f"daily loss {d:.2%} ≤ {risk_cfg['daily_loss_kill']:.0%}: "
                                                   "flatten and halt until the next session")
    return KillDecision("none", d, w, "")


def trading_allowed(settings: dict, now: pd.Timestamp) -> tuple[bool, str]:
    """Checks TRADING_ENABLED and the daily halt (``halt_until``, an ISO timestamp)."""
    if not settings.get("TRADING_ENABLED", True):
        return False, "TRADING_ENABLED is false"
    hu = settings.get("halt_until")
    if hu and pd.Timestamp(now) < pd.Timestamp(hu):
        return False, f"daily kill switch: halted until {hu}"
    return True, ""
