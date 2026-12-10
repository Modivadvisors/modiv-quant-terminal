"""Verdict report hook (SPEC §12). The full report is built in Milestone 9; until the last test day has
closed this does nothing."""

from __future__ import annotations

import pandas as pd


def maybe_write_verdict(ctx) -> bool:
    from jobs.common import settings
    from quant.calendars import sessions

    st = settings(ctx)
    start = pd.Timestamp(st.get("test_start_date") or ctx.cfg["test_window"]["start_date"])
    n = int(st.get("test_trading_days") or ctx.cfg["test_window"]["trading_days"])
    sess = sessions("US", start, start + pd.Timedelta(days=n * 2 + 7))[:n]
    if len(sess) < n:
        return False
    today = ctx.now.tz_convert("America/New_York").tz_localize(None).normalize()
    if today < sess[-1]:
        return False
    try:
        from quant.reports.final import write_verdict
    except ImportError:
        ctx.log.warn("report", "Verdict generator not built yet")
        return False
    write_verdict(ctx, sess)
    return True
