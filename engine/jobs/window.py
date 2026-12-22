"""The live test window (SPEC §13, extended by D-033).

``fixed`` mode: N trading sessions from ``test_start_date``; then the final verdict, and
``python -m jobs.window --finished`` (exit code 0 = finished) lets the research workflow switch the
trade schedule off.

``continuous`` mode (the default since D-033): every session from ``test_start_date`` until
``test_end_date`` (open-ended while unset), minus the pause windows. Positions are closed at the last
session before a pause, and a checkpoint verdict is written after every week's last session, after the
first N sessions (the original five), and before every pause.

All values come from the DB ``settings`` table, falling back to ``config.yaml``.
"""

from __future__ import annotations

import argparse
import sys

import pandas as pd

from quant.calendars import get_calendar, sessions

HORIZON_DAYS = 400  # how far ahead an open-ended continuous window is materialised


def _cfgw(cfg: dict) -> dict:
    return cfg["test_window"]


def mode(cfg: dict, st: dict) -> str:
    return str(st.get("test_mode") or _cfgw(cfg).get("mode") or "fixed")


def start_date(cfg: dict, st: dict) -> pd.Timestamp:
    return pd.Timestamp(st.get("test_start_date") or _cfgw(cfg)["start_date"])


def end_date(cfg: dict, st: dict) -> pd.Timestamp | None:
    e = st.get("test_end_date") or _cfgw(cfg).get("end_date")
    return pd.Timestamp(e) if e else None


def pauses(cfg: dict, st: dict) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    raw = st.get("test_pauses")
    raw = raw if raw is not None else (_cfgw(cfg).get("pauses") or [])
    return [(pd.Timestamp(a), pd.Timestamp(b)) for a, b in raw]


def excluded_pauses(cfg: dict, db) -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """The pauses whose P&L is left out of test results (D-051): all of them, or none when switched off."""
    if not _cfgw(cfg).get("exclude_pause_pnl", True):
        return []
    return pauses(cfg, {"test_pauses": db.get_setting("test_pauses")})


def exclude_pause_pnl(df: pd.DataFrame, windows: list, col: str = "equity_usd") -> pd.DataFrame:
    """Take what happened during each pause out of a marked series (columns ``ts`` and ``col``, oldest first).

    A pause's P&L is the first mark after it minus the last mark before it. That amount is subtracted from
    every later mark, so the pause contributes zero and the resume day starts from its own first mark.
    Marks inside a pause (none are written today) are held at the last one before it. Adds ``pause_usd``,
    the running total taken out, so ``col + pause_usd`` is always the recorded value."""
    df = df.copy()
    df["pause_usd"] = 0.0
    if df.empty or not windows:
        return df
    raw = pd.to_numeric(df[col]).astype(float)
    day = pd.to_datetime(df["ts"], utc=True).dt.tz_convert("America/New_York").dt.tz_localize(None).dt.normalize()
    out = pd.Series(0.0, index=df.index)
    for a, b in sorted(windows):
        before, during, after = day < a, (day >= a) & (day <= b), day > b
        if not before.any():
            continue  # nothing was held going into this pause
        last = raw[before].iloc[-1]
        out[during] += raw[during] - last
        if after.any():
            out[after] += raw[after].iloc[0] - last
    df["pause_usd"], df[col] = out, raw - out
    return df


def paused(cfg: dict, st: dict, day: pd.Timestamp) -> bool:
    d = pd.Timestamp(day).normalize()
    return any(a <= d <= b for a, b in pauses(cfg, st))


def test_sessions(cfg: dict, st: dict) -> pd.DatetimeIndex:
    start = start_date(cfg, st)
    n = int(st.get("test_trading_days") or _cfgw(cfg)["trading_days"])
    if mode(cfg, st) != "continuous":
        return sessions("US", start, start + pd.Timedelta(days=n * 2 + 10))[:n]
    end = end_date(cfg, st) or max(start, pd.Timestamp.now().normalize()) + pd.Timedelta(days=HORIZON_DAYS)
    end = min(end, pd.Timestamp(get_calendar("US").last_session).tz_localize(None))  # calendars run ~1 year ahead
    s = sessions("US", start, end)
    return s[[not paused(cfg, st, d) for d in s]]


def _today(now: pd.Timestamp) -> pd.Timestamp:
    return pd.Timestamp(now).tz_convert("America/New_York").tz_localize(None).normalize()


def in_window(cfg: dict, st: dict, now: pd.Timestamp) -> bool:
    sess = test_sessions(cfg, st)
    return bool(len(sess)) and _today(now) in set(sess)


def is_last_session(cfg: dict, st: dict, now: pd.Timestamp) -> bool:
    """True on the final session before a break in trading: the end of a fixed test, the session before a
    pause, or ``test_end_date``. Positions are closed at that session's close."""
    sess = test_sessions(cfg, st)
    today = _today(now)
    if not len(sess) or today not in set(sess):
        return False
    if today == sess[-1]:
        return mode(cfg, st) != "continuous" or end_date(cfg, st) is not None
    nxt = get_calendar("US").next_session(today)
    return nxt not in set(sess)


def finished(cfg: dict, st: dict, now: pd.Timestamp) -> bool:
    sess = test_sessions(cfg, st)
    if not len(sess):
        return False
    if mode(cfg, st) == "continuous" and end_date(cfg, st) is None:
        return False
    return pd.Timestamp(now) >= get_calendar("US").session_close(sess[-1])


def checkpoints(cfg: dict, st: dict) -> list[pd.Timestamp]:
    """Sessions after whose close a verdict is written: the last session of every week and the last session
    before every break, once at least N sessions (``test_trading_days``) have been traded."""
    sess = test_sessions(cfg, st)
    if not len(sess):
        return []
    if mode(cfg, st) != "continuous":
        return [sess[-1]]
    n = int(st.get("test_trading_days") or _cfgw(cfg)["trading_days"])
    out = set()
    cal = get_calendar("US")
    in_sess = set(sess)
    for i, d in enumerate(sess):
        if i < n - 1:  # no verdict on fewer than N sessions (a Friday start would otherwise get a 1-day verdict)
            continue
        last_of_week = i + 1 == len(sess) or sess[i + 1].isocalendar()[:2] != d.isocalendar()[:2]
        if last_of_week or cal.next_session(d) not in in_sess:
            out.add(d)
    return sorted(out)


def due_checkpoint(cfg: dict, st: dict, now: pd.Timestamp) -> tuple[int, pd.Timestamp] | None:
    """(checkpoint number, session) of the latest checkpoint whose close has passed, or None."""
    cal = get_calendar("US")
    done = [(i + 1, d) for i, d in enumerate(checkpoints(cfg, st)) if pd.Timestamp(now) >= cal.session_close(d)]
    return done[-1] if done else None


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
    end = sess[-1].date() if mode(cfg, st) != "continuous" or end_date(cfg, st) else "open-ended"
    print(f"test window ({mode(cfg, st)}) {sess[0].date()}..{end}: {'finished' if done else 'not finished'}")
    return 0 if (done if a.finished else True) else 1


if __name__ == "__main__":
    sys.exit(main())
