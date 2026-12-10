"""Date-keyed parquet cache.

Files are named ``{name}__{YYYYMMDD}.parquet``. In GitHub Actions the whole cache directory is
saved with ``actions/cache`` under a date key and restored with a prefix fallback, so each run
only downloads the few days missing since the previous cache (SPEC §7.3).
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path

import pandas as pd

from quant.config import ENGINE_DIR

_FILE_RE = re.compile(r"^(?P<name>.+)__(?P<day>\d{8})\.parquet$")


class ParquetCache:
    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root else ENGINE_DIR / ".cache"
        self.root.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _day(day: date | datetime | str | None) -> str:
        d = pd.Timestamp(day) if day is not None else pd.Timestamp.now(tz="UTC")
        return d.strftime("%Y%m%d")

    def path(self, name: str, day: date | datetime | str | None = None) -> Path:
        return self.root / f"{name}__{self._day(day)}.parquet"

    def save(self, name: str, df: pd.DataFrame, day: date | datetime | str | None = None) -> Path:
        p = self.path(name, day)
        tmp = p.with_suffix(".tmp")
        df.to_parquet(tmp)
        tmp.replace(p)  # atomic on POSIX: a crashed run never leaves a half-written file
        return p

    def load(self, name: str, day: date | datetime | str | None = None) -> pd.DataFrame | None:
        p = self.path(name, day)
        return pd.read_parquet(p) if p.exists() else None

    def versions(self, name: str) -> list[tuple[str, Path]]:
        out = []
        for p in self.root.glob(f"{name}__*.parquet"):
            m = _FILE_RE.match(p.name)
            if m and m.group("name") == name:
                out.append((m.group("day"), p))
        return sorted(out)

    def load_latest(self, name: str) -> tuple[pd.DataFrame | None, str | None]:
        v = self.versions(name)
        if not v:
            return None, None
        day, p = v[-1]
        return pd.read_parquet(p), day

    def prune(self, name: str, keep: int = 2) -> None:
        for _, p in self.versions(name)[:-keep]:
            p.unlink(missing_ok=True)
