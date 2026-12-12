"""Configuration, secrets and the paper-only safety guard.

Everything tunable lives in ``engine/config.yaml``. Secrets come only from environment variables
(GitHub Actions secrets in CI, a gitignored ``.env`` locally) and are never logged.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ENGINE_DIR = Path(__file__).resolve().parents[1]
REPO_DIR = ENGINE_DIR.parent

# The ONLY Alpaca trading endpoint this engine will ever talk to. There is deliberately no
# "live" URL anywhere in this codebase and no flag that could select one (SPEC §4.3).
PAPER_BASE_URL = "https://paper-api.alpaca.markets"


class LiveTradingRefused(RuntimeError):
    """Raised when anything other than the Alpaca paper endpoint is configured."""


def normalize_base_url(url: str) -> str:
    """Strip whitespace, a trailing slash and an optional ``/v2`` suffix."""
    u = (url or "").strip().rstrip("/")
    if u.endswith("/v2"):
        u = u[: -len("/v2")]
    return u


def assert_paper_endpoint(base_url: str) -> str:
    """Return the normalized paper URL, or raise ``LiveTradingRefused``.

    Exact string match after normalization: no prefix/suffix tricks (e.g. a look-alike host
    such as ``paper-api.alpaca.markets.evil.com`` or the live ``api.alpaca.markets``) pass.
    """
    u = normalize_base_url(base_url)
    if u != PAPER_BASE_URL:
        raise LiveTradingRefused(
            f"Refusing to start: Alpaca base URL must be exactly {PAPER_BASE_URL!r} (paper). "
            "This engine has no live-trading mode."
        )
    return u


def load_dotenv(path: Path | None = None) -> None:
    """Minimal .env loader for local dev (does not override variables already set)."""
    p = path or (REPO_DIR / ".env")
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


@dataclass(frozen=True)
class Secrets:
    alpaca_key: str
    alpaca_secret: str
    alpaca_base_url: str
    supabase_url: str
    supabase_service_key: str
    fred_api_key: str
    smtp_password: str = ""  # Gmail app password for the nightly report email (D-041)

    @classmethod
    def from_env(cls) -> Secrets:
        load_dotenv()
        return cls(
            alpaca_key=os.environ.get("ALPACA_KEY", ""),
            alpaca_secret=os.environ.get("ALPACA_SECRET", ""),
            alpaca_base_url=os.environ.get("ALPACA_BASE_URL", PAPER_BASE_URL),
            supabase_url=os.environ.get("SUPABASE_URL", "").rstrip("/"),
            supabase_service_key=os.environ.get("SUPABASE_SERVICE_KEY", ""),
            fred_api_key=os.environ.get("FRED_API_KEY", ""),
            smtp_password=os.environ.get("SMTP_PASSWORD", ""),
        )

    def secret_values(self) -> list[str]:
        """Values that must never appear in logs (used by the log redactor)."""
        vals = [self.alpaca_key, self.alpaca_secret, self.supabase_service_key, self.fred_api_key, self.smtp_password]
        return [v for v in vals if v and len(v) >= 8]

    @property
    def has_alpaca(self) -> bool:
        return bool(self.alpaca_key and self.alpaca_secret)

    @property
    def has_db(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_key)


@lru_cache(maxsize=4)
def _load_yaml(path: str) -> dict[str, Any]:
    with open(path) as fh:
        return yaml.safe_load(fh)


def load_config(path: Path | None = None) -> dict[str, Any]:
    cfg = _load_yaml(str(path or ENGINE_DIR / "config.yaml"))
    # Guard runs at config-load time too: the paper URL in config must itself be the paper URL.
    assert_paper_endpoint(cfg["alpaca"]["paper_base_url"])
    sl = cfg.get("sleeves") or {}
    if not sl.get("tsx_sim", False) and (float(sl.get("ca_target", 0)) or float(sl.get("ca_max", 0))):
        # D-045: with the TSX simulator off, nothing may be moved out of the Alpaca account
        raise ValueError("sleeves.ca_target and ca_max must be 0 while sleeves.tsx_sim is off (D-045)")
    return cfg


def load_universe(path: Path | None = None) -> list[dict[str, Any]]:
    return list(_load_yaml(str(path or ENGINE_DIR / "universe.yaml"))["instruments"])


def load_events(path: Path | None = None) -> list[dict[str, Any]]:
    return list(_load_yaml(str(path or ENGINE_DIR / "events.yaml"))["events"])
