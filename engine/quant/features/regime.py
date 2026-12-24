"""Regime overlay (SPEC §8.1 #10): RISK-ON / NEUTRAL / RISK-OFF, recomputed daily.

Six transparent "stress votes", each 0 or 1:

1. SPY below its 200-day MA
2. Canada (EWC, the NYSE-listed MSCI Canada ETF) below its 200-day MA
3. VIX above ``vix_risk_off`` (25)
4. VIX/VIX3M above 1 (term structure in backwardation: near-term fear > longer-term)
5. SPY 20-day realized vol above ``realized_vol_risk_off`` (25% annualized)
6. HYG/IEF below its 50-day MA (credit appetite fading)

Label: RISK-OFF if ≥ 3 votes; RISK-ON if ≤ 1 vote and SPY is above its 200-day MA and VIX is
below ``vix_risk_on``; otherwise NEUTRAL. The allocator scales total exposure by the label
(config ``allocator.regime_scale``).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from quant.data.panel import MarketData

DEFAULTS = {"ma_days": 200, "vix_risk_off": 25.0, "vix_risk_on": 18.0, "vix_term_backwardation": 1.0,
            "realized_vol_days": 20, "realized_vol_risk_off": 0.25, "credit_ma_days": 50}


def regime_components(md: MarketData, cfg: dict | None = None) -> pd.DataFrame:
    c = {**DEFAULTS, **(cfg or {})}
    idx = md.dates
    nan = pd.Series(np.nan, index=idx)

    def below_ma(sym: str) -> pd.Series:
        if sym not in md.px("close"):
            return nan
        s = md.px("close")[sym].ffill()
        return (s < s.rolling(c["ma_days"], min_periods=c["ma_days"]).mean()).astype(float)

    vix = md.aux.get("^VIX", nan).reindex(idx).ffill()
    vix3m = md.aux.get("^VIX3M", nan).reindex(idx).ffill()
    spy = md.px("close")["SPY"].ffill() if "SPY" in md.px("close") else nan
    rv = spy.pct_change(fill_method=None).rolling(c["realized_vol_days"]).std() * np.sqrt(252)
    if "HYG" in md.px("close") and "IEF" in md.px("close"):
        cr = (md.px("close")["HYG"] / md.px("close")["IEF"]).ffill()
        credit = (cr < cr.rolling(c["credit_ma_days"]).mean()).astype(float)
    else:
        credit = nan
    comp = pd.DataFrame({
        "spy_below_200": below_ma("SPY"),
        "canada_below_200": below_ma("EWC"),  # was XIU.TO before D-045
        "vix_high": (vix > c["vix_risk_off"]).astype(float),
        "vix_backwardation": (vix / vix3m > c["vix_term_backwardation"]).astype(float),
        "rvol_high": (rv > c["realized_vol_risk_off"]).astype(float),
        "credit_weak": credit,
    }, index=idx)
    comp["votes"] = comp.fillna(0).sum(axis=1)
    comp["vix"] = vix
    comp["vix_ratio"] = vix / vix3m
    comp["spy_rvol"] = rv
    return comp


def regime_margins(md: MarketData, cfg: dict | None = None) -> dict[str, float | None]:
    """Latest distance from each moving average, in percent (negative = below = a stress vote). For the log only (D-067)."""
    c = {**DEFAULTS, **(cfg or {})}
    px = md.px("close")

    def gap(s: pd.Series, n: int) -> float | None:
        ma = s.ffill().rolling(n, min_periods=n).mean().iloc[-1]
        return round(float(s.ffill().iloc[-1] / ma - 1) * 100, 4) if np.isfinite(ma) else None

    out = {f"{s}_vs_ma{c['ma_days']}_pct": gap(px[s], c["ma_days"]) for s in ("SPY", "EWC") if s in px}
    if "HYG" in px and "IEF" in px:
        out[f"HYG/IEF_vs_ma{c['credit_ma_days']}_pct"] = gap(px["HYG"] / px["IEF"], c["credit_ma_days"])
    return out


def regime_labels(md: MarketData, cfg: dict | None = None) -> pd.Series:
    c = {**DEFAULTS, **(cfg or {})}
    comp = regime_components(md, c)
    votes = comp["votes"]
    on = (votes <= 1) & (comp["spy_below_200"] == 0) & (comp["vix"] < c["vix_risk_on"])
    lab = np.where(votes >= 3, "RISK-OFF", np.where(on, "RISK-ON", "NEUTRAL"))
    return pd.Series(lab, index=md.dates, name="regime")


def regime_numeric(md: MarketData, cfg: dict | None = None) -> pd.Series:
    return regime_labels(md, cfg).map({"RISK-ON": 1.0, "NEUTRAL": 0.0, "RISK-OFF": -1.0})
