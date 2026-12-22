"""Transaction cost model (SPEC §8.3).

One-way cost of trading a symbol, as a fraction of the traded notional:

    cost = slippage + impact + commission / notional

* US: slippage = the half-spread measured for the symbol or its group, plus a margin (D-059). Without a
  measurement: max(5 bps, ½ spread). Commission $0.
* CA: slippage = max(8 bps, ½ spread) (+5 bps when filling on delayed quotes); commission $0,
  with a $4.95/trade scenario.
* Impact (square-root law, as in ML4T ch.18): η · σ_daily · √participation, applied only when the
  order is above 1% of average 15-minute volume (participation = order $ / avg 15-min $ volume).
* Stress test: everything × ``stress_multiplier`` (2×). Strategies that lose money at 2× are FRAGILE.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

BARS_PER_DAY_15M = 26  # 6.5h session / 15 min


@dataclass
class CostModel:
    cfg: dict
    spreads_bps: pd.Series  # per symbol, full quoted spread in bps
    markets: pd.Series  # per symbol: "US" | "CA"
    multiplier: float = 1.0
    ca_commission: float | None = None  # override for the $4.95 scenario
    groups: pd.Series | None = None  # per symbol: us_stock | us_etf | ca_stock | ca_etf

    def _side(self, m: str) -> dict:
        return self.cfg["costs"]["us" if m == "US" else "ca"]

    def measured_bps(self, sym: str) -> float | None:
        """The measured one-way cost of a US-listed symbol: its own number first, then its group's."""
        us = self.cfg["costs"]["us"]
        own = us.get("measured_slippage_symbols", {}).get(sym)
        if own is not None or self.groups is None:
            return own
        return us.get("measured_slippage_bps", {}).get(self.groups.get(sym))

    def slippage_bps(self, delayed: pd.Series | None = None) -> pd.Series:
        """Per-symbol one-way slippage in bps (before the stress multiplier)."""
        out = {}
        for sym, m in self.markets.items():
            side = self._side(m)
            half = float(self.spreads_bps.get(sym, np.nan)) / 2
            bps = self.measured_bps(sym) if m == "US" else None
            if bps is None:
                bps = max(side["min_slippage_bps"], half if np.isfinite(half) else 0.0)
            if m == "CA" and delayed is not None and bool(delayed.get(sym, False)):
                bps += side["delayed_extra_bps"]
            out[sym] = bps
        return pd.Series(out, dtype=float)

    def commission(self, sym: str) -> float:
        m = self.markets.get(sym, "US")
        if m == "CA" and self.ca_commission is not None:
            return float(self.ca_commission)
        return float(self._side(m)["commission_per_trade"])

    def impact_bps(self, sym: str, order_usd: float, adv_usd: float, sigma_daily: float) -> float:
        """Square-root impact in bps; zero below the 1%-of-15-min-volume threshold."""
        side = self._side(self.markets.get(sym, "US"))
        if adv_usd <= 0 or not np.isfinite(adv_usd):
            return 0.0
        participation = abs(order_usd) / (adv_usd / BARS_PER_DAY_15M)
        if participation <= side["impact_threshold_participation"]:
            return 0.0
        return float(side["impact_eta"] * sigma_daily * np.sqrt(participation) * 1e4)

    def order_cost(self, sym: str, order_usd: float, adv_usd: float = np.inf, sigma_daily: float = 0.02,
                   delayed: bool = False) -> float:
        """Total $ cost of one order (used by the live sim and the event-driven engine)."""
        slip = self.slippage_bps(pd.Series({sym: delayed})).get(sym, 5.0)
        bps = slip + self.impact_bps(sym, order_usd, adv_usd, sigma_daily)
        return self.multiplier * (abs(order_usd) * bps / 1e4 + (self.commission(sym) if order_usd else 0.0))

    def daily_cost_frac(self, delta_w: pd.DataFrame, capital: float, adv_usd: pd.DataFrame | None = None,
                        sigma: pd.DataFrame | None = None) -> pd.Series:
        """Vectorized cost as a fraction of book equity for each day, given weight changes Δw.

        ``capital`` is the strategy's notional book (to turn weights into $ for impact and the
        fixed commission).
        """
        dw = delta_w.abs().fillna(0.0)
        slip = self.slippage_bps().reindex(dw.columns).fillna(10.0)
        cost = dw.mul(slip / 1e4, axis=1)
        if adv_usd is not None and sigma is not None:
            order_usd = dw * capital
            per_bar = adv_usd.reindex_like(dw) / BARS_PER_DAY_15M
            part = order_usd / per_bar
            eta = pd.Series({s: self._side(self.markets.get(s, "US"))["impact_eta"] for s in dw.columns})
            thr = pd.Series({s: self._side(self.markets.get(s, "US"))["impact_threshold_participation"]
                             for s in dw.columns})
            imp = np.sqrt(part.clip(lower=0)).mul(eta, axis=1) * sigma.reindex_like(dw)
            imp = imp.where(part.gt(thr, axis=1), 0.0).fillna(0.0)
            cost = cost + dw * imp
        comm = pd.Series({s: self.commission(s) for s in dw.columns})
        if (comm > 0).any():
            cost = cost + (dw > 1e-9).astype(float).mul(comm, axis=1) / capital
        return self.multiplier * cost.sum(axis=1)

    def stressed(self) -> CostModel:
        return CostModel(self.cfg, self.spreads_bps, self.markets,
                         self.multiplier * self.cfg["costs"]["stress_multiplier"], self.ca_commission, self.groups)


def build_cost_model(cfg: dict, meta: pd.DataFrame, spreads_bps: pd.Series | None = None) -> CostModel:
    """Cost model: measured costs from config; ``spreads_bps`` (estimates) and the default spreads cover the rest."""
    defaults = cfg["costs"]["default_spread_bps"]
    sp = {}
    for sym, row in meta.iterrows():
        key = f"{'us' if row['market'] == 'US' else 'ca'}_{row['asset_type']}"
        v = None if spreads_bps is None else spreads_bps.get(sym)
        sp[sym] = float(v) if v is not None and np.isfinite(v) else float(defaults.get(key, 10.0))
    return CostModel(cfg, pd.Series(sp), meta["market"], groups=meta.get("group"))
