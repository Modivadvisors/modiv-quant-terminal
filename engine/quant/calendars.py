"""NYSE (XNYS) and TSX (XTSE) session calendars.

Holidays and early closes differ between the two (e.g. Boxing Day: TSX closed, NYSE open), so
every decision about "is this market open?" goes through here. All timestamps are tz-aware UTC
internally; ET is used only for display and for Alpaca's opg/cls cutoffs.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from functools import lru_cache
from zoneinfo import ZoneInfo

import exchange_calendars as xc
import pandas as pd

ET = ZoneInfo("America/Toronto")  # same clock as New York
MARKET_CODES = {"US": "XNYS", "CA": "XTSE"}


@lru_cache(maxsize=4)
def get_calendar(market: str) -> xc.ExchangeCalendar:
    return xc.get_calendar(MARKET_CODES[market])


def _utc(ts: datetime | pd.Timestamp) -> pd.Timestamp:
    t = pd.Timestamp(ts)
    return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")


@dataclass(frozen=True)
class MarketStatus:
    market: str
    is_open: bool
    session: pd.Timestamp | None  # the session date (tz-naive date label) if today is a session
    open_utc: pd.Timestamp | None
    close_utc: pd.Timestamp | None
    early_close: bool
    label: str  # OPEN / CLOSED / EARLY CLOSE / PRE-OPEN / POST-CLOSE


def is_session(market: str, d: date | pd.Timestamp | str) -> bool:
    return bool(get_calendar(market).is_session(pd.Timestamp(d).normalize().tz_localize(None)))


def sessions(market: str, start: str | date, end: str | date) -> pd.DatetimeIndex:
    return get_calendar(market).sessions_in_range(pd.Timestamp(start), pd.Timestamp(end))


def is_early_close(market: str, d: date | pd.Timestamp | str) -> bool:
    cal = get_calendar(market)
    day = pd.Timestamp(d).normalize().tz_localize(None)
    return bool(cal.is_session(day) and day in cal.early_closes)


def status(market: str, now: datetime | pd.Timestamp) -> MarketStatus:
    """Session status of ``market`` at instant ``now`` (any tz; naive = UTC)."""
    cal = get_calendar(market)
    now_utc = _utc(now)
    day = now_utc.tz_convert(ET).normalize().tz_localize(None)
    if not cal.is_session(day):
        return MarketStatus(market, False, None, None, None, False, "CLOSED")
    o = cal.session_open(day)
    c = cal.session_close(day)
    early = day in cal.early_closes
    if now_utc < o:
        label = "PRE-OPEN"
    elif now_utc >= c:
        label = "POST-CLOSE"
    else:
        label = "EARLY CLOSE" if early else "OPEN"
    return MarketStatus(market, o <= now_utc < c, day, o, c, early, label)


def any_open(now: datetime | pd.Timestamp, include_preopen_minutes: int = 0) -> bool:
    """True if either market is open (optionally counting N minutes before the open).

    The trade job uses this to exit within seconds when both markets are closed.
    """
    now_utc = _utc(now)
    for m in MARKET_CODES:
        s = status(m, now_utc)
        if s.is_open:
            return True
        if include_preopen_minutes and s.open_utc is not None:
            if s.open_utc - pd.Timedelta(minutes=include_preopen_minutes) <= now_utc < s.open_utc:
                return True
    return False


def last_completed_bar_end(now: datetime | pd.Timestamp, freq_minutes: int = 15) -> pd.Timestamp:
    """End time of the last *completed* intraday bar at ``now``.

    Bars are aligned to the clock (09:30, 09:45, ... ET). A bar [t, t+15m) is complete only once
    ``now >= t+15m``. Strategies must decide on this bar, never on the still-forming one; that is
    what makes them tolerant of GitHub Actions scheduler lag (SPEC §9.3).
    """
    now_utc = _utc(now).floor("min")
    floored = now_utc.floor(f"{freq_minutes}min")
    return floored  # bars ending at or before `floored` are complete


def last_completed_session(market: str, now: datetime | pd.Timestamp) -> pd.Timestamp:
    """Most recent session whose close is at or before ``now`` (the latest completed daily bar)."""
    cal = get_calendar(market)
    now_utc = _utc(now)
    day = now_utc.tz_convert(ET).normalize().tz_localize(None)
    if cal.is_session(day) and now_utc >= cal.session_close(day):
        return day
    return cal.date_to_session(day, direction="previous") if not cal.is_session(day) else cal.previous_session(day)


def next_session(market: str, d: date | pd.Timestamp | str) -> pd.Timestamp:
    cal = get_calendar(market)
    day = pd.Timestamp(d).normalize().tz_localize(None)
    if cal.is_session(day):
        return cal.next_session(day)
    return cal.date_to_session(day, direction="next")


def et_time(now: datetime | pd.Timestamp) -> time:
    return _utc(now).tz_convert(ET).time()


def before_et(now: datetime | pd.Timestamp, hhmm: str) -> bool:
    """True if ``now`` (on its ET date) is strictly before HH:MM ET."""
    h, m = (int(x) for x in hhmm.split(":"))
    return et_time(now) < time(h, m)
