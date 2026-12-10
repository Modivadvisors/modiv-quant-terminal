"""SPEC §4.3: the engine must refuse anything but Alpaca's paper endpoint. No live mode exists."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest

from quant.config import (
    ENGINE_DIR,
    PAPER_BASE_URL,
    LiveTradingRefused,
    assert_paper_endpoint,
    load_config,
    load_events,
    load_universe,
)
from quant.log import StructuredLogger


@pytest.mark.parametrize("url", [
    "https://paper-api.alpaca.markets",
    "https://paper-api.alpaca.markets/",
    "https://paper-api.alpaca.markets/v2",
    "  https://paper-api.alpaca.markets/v2/  ",
])
def test_paper_url_accepted(url):
    assert assert_paper_endpoint(url) == PAPER_BASE_URL


@pytest.mark.parametrize("url", [
    "https://api.alpaca.markets",                       # the LIVE endpoint
    "https://api.alpaca.markets/v2",
    "http://paper-api.alpaca.markets",                  # not https
    "https://paper-api.alpaca.markets.evil.com",        # look-alike host
    "https://evil.com/https://paper-api.alpaca.markets",
    "",
    "paper",
])
def test_non_paper_url_refused(url):
    with pytest.raises(LiveTradingRefused):
        assert_paper_endpoint(url)


def test_no_live_mode_anywhere_in_code():
    """There must be no live endpoint or live-mode switch in the engine source."""
    offenders = []
    for p in (ENGINE_DIR / "quant").rglob("*.py"):
        text = p.read_text()
        if "https://api.alpaca.markets" in text or "live_mode" in text.lower():
            offenders.append(str(p))
    for p in (ENGINE_DIR / "jobs").rglob("*.py"):
        if "https://api.alpaca.markets" in p.read_text():
            offenders.append(str(p))
    assert offenders == []


def test_config_loads_and_has_core_sections():
    cfg = load_config()
    for key in ("capital", "alpaca", "sleeves", "fx", "costs", "validation", "allocator", "risk"):
        assert key in cfg
    assert cfg["capital"]["starting_usd"] == 100000
    assert abs(cfg["sleeves"]["us_target"] + cfg["sleeves"]["ca_target"] - 1.0) < 1e-9
    assert "live" not in json.dumps(cfg).lower().replace("live_feed", "").replace("max_live", "").replace(
        "max_corr_with_live", "").replace("staleness_minutes_live", "").replace("_live", "")


def test_universe_and_events_well_formed():
    uni = load_universe()
    syms = [u["symbol"] for u in uni]
    assert len(syms) == len(set(syms)), "duplicate symbols"
    assert {u["group"] for u in uni} == {"us_etf", "us_stock", "ca_etf", "ca_stock"}
    for u in uni:
        assert u["currency"] == ("CAD" if u["market"] == "CA" else "USD")
        assert u["sector"]
    pairs = {u["symbol"]: u["interlisted_pair"] for u in uni if u["interlisted_pair"]}
    assert pairs["RY"] == "RY.TO" and pairs["RY.TO"] == "RY" and pairs["CNR.TO"] == "CNI"
    for e in load_events():
        assert e["source"], f"event without a source: {e['name']}"
        assert isinstance(e["verified"], bool)


def test_log_redacts_secrets():
    lg = StructuredLogger()
    lg.stream = io.StringIO()
    lg.set_secrets(["SUPERSECRETVALUE123"])
    rec = lg.info("test", "key is SUPERSECRETVALUE123", extra="SUPERSECRETVALUE123")
    out = lg.stream.getvalue()
    assert "SUPERSECRETVALUE123" not in out
    assert "SUPERSECRETVALUE123" not in json.dumps(rec)
    assert "***REDACTED***" in out


def test_env_example_has_no_values():
    text = (Path(ENGINE_DIR).parent / ".env.example").read_text()
    for line in text.splitlines():
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            assert v == "" or k == "ALPACA_BASE_URL", f"{k} has a value in .env.example"
