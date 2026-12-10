"""Shared fixtures: a deterministic synthetic market so tests never hit the network."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from quant.config import load_config
from quant.data.panel import MarketData


def make_market(n_days: int = 900, symbols: list[str] | None = None, seed: int = 7,
                start: str = "2019-01-02", drift: float = 0.0003, vol: float = 0.015) -> MarketData:
    symbols = symbols or ["AAA", "BBB", "CCC", "DDD", "EEE", "RY.TO", "TD.TO"]
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range(start, periods=n_days)
    rets = rng.normal(drift, vol, size=(n_days, len(symbols)))
    close = pd.DataFrame(100 * np.exp(np.cumsum(rets, axis=0)), index=idx, columns=symbols)
    gap = rng.normal(0, vol / 3, size=close.shape)
    open_ = close.shift(1).fillna(close.iloc[0]) * np.exp(gap)
    high = np.maximum(open_, close) * (1 + np.abs(rng.normal(0, vol / 2, size=close.shape)))
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, vol / 2, size=close.shape)))
    volume = pd.DataFrame(rng.integers(1e5, 1e6, size=close.shape).astype(float), index=idx, columns=symbols)
    meta = pd.DataFrame({
        "symbol": symbols,
        "yahoo": symbols,
        "name": symbols,
        "exchange": ["TSX" if s.endswith(".TO") else "US" for s in symbols],
        "currency": ["CAD" if s.endswith(".TO") else "USD" for s in symbols],
        "sector": ["Financials" if s.endswith(".TO") else ["Information Technology", "Energy", "Health Care"][i % 3]
                   for i, s in enumerate(symbols)],
        "asset_type": ["stock"] * len(symbols),
        "market": ["CA" if s.endswith(".TO") else "US" for s in symbols],
        "group": ["ca_stock" if s.endswith(".TO") else "us_stock" for s in symbols],
        "interlisted_pair": [None] * len(symbols),
    }).set_index("symbol")
    aux = pd.DataFrame({
        "^VIX": 18 + rng.normal(0, 2, n_days).cumsum() * 0.05,
        "^VIX3M": 20 + rng.normal(0, 1, n_days).cumsum() * 0.05,
        "CL=F": 70 * np.exp(np.cumsum(rng.normal(0, 0.02, n_days))),
        "GC=F": 1800 * np.exp(np.cumsum(rng.normal(0, 0.01, n_days))),
        "CAD=X": 1.35 * np.exp(np.cumsum(rng.normal(0, 0.003, n_days))),
        "^GSPTSE": 20000 * np.exp(np.cumsum(rng.normal(0.0002, 0.01, n_days))),
        "^GSPC": 4000 * np.exp(np.cumsum(rng.normal(0.0003, 0.01, n_days))),
        "^TNX": 3 + rng.normal(0, 0.05, n_days).cumsum() * 0.1,
    }, index=idx)
    macro = pd.DataFrame({"BOC_GOC_2Y": 3.0, "BOC_GOC_10Y": 3.4, "BOC_USDCAD": aux["CAD=X"],
                          "DGS10": 4.0, "DGS2": 3.8, "BAMLH0A0HYM2": 3.5}, index=idx)
    return MarketData(open_, high, low, close, volume, close.copy(), meta, aux, macro)


CREDENTIALS = ("ALPACA_KEY", "ALPACA_SECRET", "SUPABASE_URL", "SUPABASE_SERVICE_KEY", "FRED_API_KEY")


@pytest.fixture(autouse=True)
def no_credentials(monkeypatch):
    """Every test runs as CI does, with no credentials, even if a developer's .env holds real keys.
    Empty strings (not deletion) because the .env loader only fills variables that are unset."""
    for k in CREDENTIALS:
        monkeypatch.setenv(k, "")


@pytest.fixture
def market() -> MarketData:
    return make_market()


@pytest.fixture
def cfg() -> dict:
    return load_config()
