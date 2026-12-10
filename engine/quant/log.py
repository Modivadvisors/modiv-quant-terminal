"""Structured JSON logging to stdout, with secret redaction and a buffer for the DB ``events_log``.

Usage::

    log = get_logger()
    log.event("INFO", "risk", "Clipped AAPL to 15% cap", payload={"from": 0.2, "to": 0.15})

Every event goes to stdout as one JSON line and is kept in ``log.buffer`` so the job can write
it to Supabase at the end of the run (or immediately, if a DB sink is attached).
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

LEVELS = ("DEBUG", "INFO", "WARN", "ERROR", "CRITICAL")


class StructuredLogger:
    def __init__(self) -> None:
        self.run_id: str | None = None
        self.buffer: list[dict[str, Any]] = []
        self._secrets: list[str] = []
        self.sink: Callable[[dict[str, Any]], None] | None = None
        self.stream = sys.stdout

    def set_secrets(self, values: list[str]) -> None:
        self._secrets = sorted({v for v in values if v}, key=len, reverse=True)

    def redact(self, text: str) -> str:
        for s in self._secrets:
            if s in text:
                text = text.replace(s, "***REDACTED***")
        return text

    def event(
        self,
        level: str,
        category: str,
        message: str,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        level = level.upper()
        if level not in LEVELS:
            level = "INFO"
        rec = {
            "ts": datetime.now(UTC).isoformat(),
            "run_id": self.run_id,
            "level": level,
            "category": category,
            "message": message,
            "payload": payload or {},
        }
        line = self.redact(json.dumps(rec, default=str))
        rec = json.loads(line)  # the stored record is redacted too
        print(line, file=self.stream, flush=True)
        if level != "DEBUG":
            self.buffer.append(rec)
            if self.sink is not None:
                try:
                    self.sink(rec)
                except Exception as exc:  # logging must never crash a run
                    print(json.dumps({"level": "WARN", "message": f"log sink failed: {exc}"}), file=self.stream)
        return rec

    # convenience wrappers
    def info(self, category: str, message: str, **payload: Any) -> dict[str, Any]:
        return self.event("INFO", category, message, payload)

    def warn(self, category: str, message: str, **payload: Any) -> dict[str, Any]:
        return self.event("WARN", category, message, payload)

    def error(self, category: str, message: str, **payload: Any) -> dict[str, Any]:
        return self.event("ERROR", category, message, payload)

    def debug(self, category: str, message: str, **payload: Any) -> dict[str, Any]:
        return self.event("DEBUG", category, message, payload)

    def error_count(self) -> int:
        return sum(1 for r in self.buffer if r["level"] in ("ERROR", "CRITICAL"))


_LOGGER = StructuredLogger()


def get_logger() -> StructuredLogger:
    return _LOGGER
