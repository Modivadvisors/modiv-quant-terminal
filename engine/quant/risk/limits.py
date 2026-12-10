"""Hard risk limits and kill switches (SPEC §9.1). Every limit is unit tested.

``apply_limits`` takes the allocator's book-level target weights (fraction of *consolidated* equity,
by symbol) and returns clipped weights plus one ``Intervention`` per change. Order of operations:

1. Long-only: negative weights → 0 (``allow_short_us: false``; shorts exist only in shadow books).
2. Single-name caps: ≤ 15% of total equity per stock, ≤ 25% per ETF.
3. Sector cap: ≤ 30% per sector across both countries (sector ETFs count toward their sector).
   Broad-market, bond and currency ETFs are exempt (``risk.sector_cap_exempt``); they aren't sectors.
4. Per-sleeve gross ≤ 100% of that sleeve's equity (no leverage), scaled down proportionally.

Kill switches (``KillSwitch.evaluate``): consolidated equity ≤ −3% on the day → flatten and halt until
the next session; ≤ −7% on the week → halt until Kai sets ``TRADING_ENABLED`` back to true.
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
                 total_equity_usd: float) -> tuple[dict[str, float], list[Intervention]]:
    w = {s: float(v) for s, v in target.items() if v}
    log: list[Intervention] = []

    # 1. long-only
    if not risk_cfg.get("allow_short_us", False):
        for s in list(w):
            if w[s] < 0:
                log.append(Intervention("long_only", s, w[s], 0.0, "short weights are not allowed with capital"))
                w.pop(s)

    # 2. single-name caps
    for s in list(w):
        at = meta.at[s, "asset_type"] if s in meta.index else "stock"
        cap = risk_cfg["max_single_etf"] if at == "etf" else risk_cfg["max_single_stock"]
        if w[s] > cap + 1e-12:
            log.append(Intervention("single_name_cap", s, w[s], cap, f"{at} cap {cap:.0%} of total equity"))
            w[s] = cap

    # 3. sector caps
    exempt = set(risk_cfg.get("sector_cap_exempt", []))
    by_sector: dict[str, list[str]] = {}
    for s in w:
        sec = meta.at[s, "sector"] if s in meta.index else "Unknown"
        if sec not in exempt:
            by_sector.setdefault(sec, []).append(s)
    for sec, syms in by_sector.items():
        tot = sum(w[s] for s in syms)
        if tot > risk_cfg["max_sector"] + 1e-12:
            k = risk_cfg["max_sector"] / tot
            for s in syms:
                log.append(Intervention("sector_cap", s, w[s], w[s] * k, f"{sec} at {tot:.1%} > {risk_cfg['max_sector']:.0%}"))
                w[s] *= k

    # 4. per-sleeve gross ≤ 100% of sleeve equity (weights are of total equity → convert)
    for sleeve in ("US", "CA"):
        syms = [s for s in w if _market(meta, s) == sleeve]
        eq = sleeve_equity_usd.get(sleeve, 0.0)
        dollars = sum(w[s] for s in syms) * total_equity_usd
        limit = risk_cfg["max_gross_per_sleeve"] * max(eq, 0.0)
        if syms and dollars > limit + 1e-6:
            k = limit / dollars if dollars > 0 else 0.0
            for s in syms:
                log.append(Intervention("sleeve_gross", s, w[s], w[s] * k,
                                        f"{sleeve} sleeve gross ${dollars:,.0f} > ${limit:,.0f} (no leverage)"))
                w[s] *= k
    return {s: v for s, v in w.items() if v > 1e-9}, log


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
