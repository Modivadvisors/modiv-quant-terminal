"""Verdict report hook (SPEC §12): once the last test session has closed, write the final verdict
(quant/reports/final.py). Called at the end of every research run; before then it does nothing."""

from __future__ import annotations


def maybe_write_verdict(ctx, md=None) -> bool:
    from jobs.common import settings
    from jobs.window import finished, test_sessions

    st = settings(ctx)
    sess = test_sessions(ctx.cfg, st)
    if not finished(ctx.cfg, st, ctx.now):
        return False
    from quant.reports.final import write_verdict

    write_verdict(ctx, sess, md)
    return True
