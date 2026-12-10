"""NYSE vs TSX calendar handling, including holidays that differ (SPEC §14)."""

from __future__ import annotations

import pandas as pd

from quant import calendars as cal


def test_boxing_day_tsx_closed_nyse_open():
    # Dec 26 2026 is a Saturday → TSX observes Boxing Day on Mon Dec 28; NYSE trades.
    assert cal.is_session("US", "2026-12-28")
    assert not cal.is_session("CA", "2026-12-28")


def test_christmas_and_new_year_both_closed():
    for d in ("2026-12-25", "2027-01-01"):
        assert not cal.is_session("US", d)
        assert not cal.is_session("CA", d)


def test_christmas_eve_early_close_both():
    assert cal.is_early_close("US", "2026-12-24")
    assert cal.is_early_close("CA", "2026-12-24")
    s = cal.status("US", pd.Timestamp("2026-12-24 17:30", tz="UTC"))  # 12:30 ET
    assert s.is_open and s.label == "EARLY CLOSE"
    s2 = cal.status("US", pd.Timestamp("2026-12-24 18:30", tz="UTC"))  # 13:30 ET, after 13:00 close
    assert not s2.is_open and s2.label == "POST-CLOSE"


def test_thanksgiving_differs():
    # US Thanksgiving (Nov 26 2026) closes NYSE, TSX is open.
    assert not cal.is_session("US", "2026-11-26")
    assert cal.is_session("CA", "2026-11-26")


def test_canada_day_and_july_4th_differ():
    assert not cal.is_session("CA", "2026-07-01") and cal.is_session("US", "2026-07-01")
    assert not cal.is_session("US", "2026-07-03")  # July 4 is a Saturday → observed Fri Jul 3
    assert cal.is_session("CA", "2026-07-03")


def test_status_open_and_preopen():
    # Mon Dec 14 2026, 14:37 UTC = 09:37 EST → open
    s = cal.status("US", pd.Timestamp("2026-12-14 14:37", tz="UTC"))
    assert s.is_open and s.label == "OPEN"
    pre = cal.status("CA", pd.Timestamp("2026-12-14 14:07", tz="UTC"))  # 09:07 ET
    assert not pre.is_open and pre.label == "PRE-OPEN"
    assert cal.any_open(pd.Timestamp("2026-12-14 14:07", tz="UTC"), include_preopen_minutes=30)
    assert not cal.any_open(pd.Timestamp("2026-12-12 15:00", tz="UTC"))  # Saturday


def test_last_completed_bar_is_never_the_forming_bar():
    # At 10:07:30 ET the 10:00–10:15 bar is still forming; last complete bar ends at 10:00.
    now = pd.Timestamp("2026-12-14 15:07:30", tz="UTC")
    assert cal.last_completed_bar_end(now) == pd.Timestamp("2026-12-14 15:00", tz="UTC")
    # A 14-minute scheduler delay still lands on a completed bar, not a future one.
    late = pd.Timestamp("2026-12-14 15:14:59", tz="UTC")
    assert cal.last_completed_bar_end(late) <= late


def test_last_completed_session():
    # Mon Dec 14 at 10:00 ET → last completed daily bar is Fri Dec 11
    assert cal.last_completed_session("US", pd.Timestamp("2026-12-14 15:00", tz="UTC")) == pd.Timestamp("2026-12-11")
    # after the close it is today
    assert cal.last_completed_session("US", pd.Timestamp("2026-12-14 21:30", tz="UTC")) == pd.Timestamp("2026-12-14")
    # Saturday → Friday
    assert cal.last_completed_session("CA", pd.Timestamp("2026-12-12 15:00", tz="UTC")) == pd.Timestamp("2026-12-11")
    # Tue Dec 29 morning in Canada → TSX was closed Mon 28 (Boxing Day), last completed is Thu Dec 24
    assert cal.last_completed_session("CA", pd.Timestamp("2026-12-29 15:00", tz="UTC")) == pd.Timestamp("2026-12-24")


def test_cutoff_helpers():
    assert cal.before_et(pd.Timestamp("2026-12-14 14:24", tz="UTC"), "09:25")  # 09:24 ET
    assert not cal.before_et(pd.Timestamp("2026-12-14 14:26", tz="UTC"), "09:25")


def test_test_week_sessions():
    us = cal.sessions("US", "2026-12-14", "2026-12-18")
    ca = cal.sessions("CA", "2026-12-14", "2026-12-18")
    assert len(us) == 5 and len(ca) == 5
