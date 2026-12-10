"""Macro loaders: FRED (US) and the Bank of Canada Valet API (Canada + official USDCAD)."""

from __future__ import annotations

import pandas as pd
import requests

FRED_URL = "https://api.stlouisfed.org/fred/series/observations"
VALET_URL = "https://www.bankofcanada.ca/valet/observations"


def fred_series(series_id: str, api_key: str, start: str = "2010-01-01", timeout: float = 20.0) -> pd.Series:
    """One FRED series as a float Series indexed by date ('.' missing values → NaN)."""
    r = requests.get(
        FRED_URL,
        params={"series_id": series_id, "api_key": api_key, "file_type": "json", "observation_start": start},
        timeout=timeout,
    )
    r.raise_for_status()
    obs = r.json().get("observations", [])
    s = pd.Series(
        {pd.Timestamp(o["date"]): (float(o["value"]) if o["value"] not in (".", "") else float("nan")) for o in obs},
        name=series_id,
        dtype=float,
    )
    s.index.name = "date"
    return s.sort_index()


def boc_series(series_ids: list[str], start: str = "2010-01-01", timeout: float = 20.0) -> pd.DataFrame:
    """Several Valet series as a wide frame (date x series id)."""
    r = requests.get(f"{VALET_URL}/{','.join(series_ids)}/json", params={"start_date": start}, timeout=timeout)
    r.raise_for_status()
    rows = {}
    for o in r.json().get("observations", []):
        d = pd.Timestamp(o["d"])
        rows[d] = {sid: float(o[sid]["v"]) if sid in o and o[sid].get("v") not in (None, "") else float("nan")
                   for sid in series_ids}
    df = pd.DataFrame.from_dict(rows, orient="index").sort_index()
    df.index.name = "date"
    return df


def boc_usdcad_latest(timeout: float = 10.0) -> tuple[float, pd.Timestamp]:
    """Latest official BoC USD/CAD rate (published daily ~16:30 ET) and its date."""
    r = requests.get(f"{VALET_URL}/FXUSDCAD/json", params={"recent": 1}, timeout=timeout)
    r.raise_for_status()
    o = r.json()["observations"][-1]
    return float(o["FXUSDCAD"]["v"]), pd.Timestamp(o["d"])
