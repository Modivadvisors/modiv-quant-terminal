"""The live test window (SPEC §13): N trading sessions from ``test_start_date`` (both in DB ``settings``,
falling back to ``config.yaml``). Trade runs act only inside it; once the last session has closed the
verdict is written, and ``python -m jobs.window --finished`` (exit code 0 = finished) lets the
research workflow switch the trade schedule off so it stops using Actions minutes.
"""

from __future__ import annotations

import argparse
import sys

import pandas as pd

from quant.calendars import get_calendar, sessions


def test_sessions(cfg: dict, st: dict) -> pd.DatetimeIndex:
    start = pd.Timestamp(st.get("test_start_date") or cfg["test_window"]["start_date"])
    n = int(st.get("test_trading_days") or cfg["test_window"]["trading_days"])
    return sessions("US", start, start + pd.Timedelta(days=n * 2 + 10))[:n]


def in_window(cfg: dict, st: dict, now: pd.Timestamp) -> bool:
    sess = test_sessions(cfg, st)
    today = pd.Timestamp(now).tz_convert("America/New_York").tz_localize(None).normalize()
    return bool(len(sess)) and today in set(sess)


def is_last_session(cfg: dict, st: dict, now: pd.Timestamp) -> bool:
    sess = test_sessions(cfg, st)
    today = pd.Timestamp(now).tz_convert("America/New_York").tz_localize(None).normalize()
    return bool(len(sess)) and today == sess[-1]


def finished(cfg: dict, st: dict, now: pd.Timestamp) -> bool:
    sess = test_sessions(cfg, st)
    if not len(sess):
        return False
    return pd.Timestamp(now) >= get_calendar("US").session_close(sess[-1])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--finished", action="store_true", help="exit 0 if the test window is over, 1 otherwise")
    a = ap.parse_args(argv)
    from jobs.common import Secrets, connect, load_config

    cfg = load_config()
    sec = Secrets.from_env()
    db = connect(sec)
    st = {r["key"]: r["value"] for r in db.select("settings")}
    now = pd.Timestamp.now(tz="UTC")
    done = finished(cfg, st, now)
    sess = test_sessions(cfg, st)
    print(f"test window {sess[0].date()}..{sess[-1].date()}: {'finished' if done else 'not finished'}")
    return 0 if (done if a.finished else True) else 1


if __name__ == "__main__":
    sys.exit(main())
