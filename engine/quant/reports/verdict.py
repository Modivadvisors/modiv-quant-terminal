"""Verdict report hook (SPEC §12). The full report is built in Milestone 9; until the last test day has
closed this does nothing."""

from __future__ import annotations


def maybe_write_verdict(ctx) -> bool:
    from jobs.common import settings
    from jobs.window import finished, test_sessions

    st = settings(ctx)
    sess = test_sessions(ctx.cfg, st)
    if not finished(ctx.cfg, st, ctx.now):
        return False
    try:
        from quant.reports.final import write_verdict
    except ImportError:
        ctx.log.warn("report", "Verdict generator not built yet")
        return False
    write_verdict(ctx, sess)
    return True
