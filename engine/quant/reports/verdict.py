"""Verdict report hook (SPEC §12, D-033). Called at the end of every research run.

Fixed test: once the last session has closed, write the final verdict. Continuous test: after each
checkpoint session (the original five-session test, every week's last session, the last session before
a pause) write a checkpoint verdict covering every session from the start to that checkpoint, once.
"""

from __future__ import annotations

import pandas as pd


def maybe_write_verdict(ctx, md=None) -> bool:
    from jobs.common import settings
    from jobs.window import checkpoints, due_checkpoint, finished, mode, test_sessions

    cfg, st = ctx.cfg, settings(ctx)
    sess = test_sessions(cfg, st)
    if mode(cfg, st) != "continuous" or finished(cfg, st, ctx.now):
        if not finished(cfg, st, ctx.now):
            return False
        cut, title = sess[-1], "FINAL VERDICT"
    else:
        due = due_checkpoint(cfg, st, ctx.now)
        if due is None:
            return False
        k, cut = due
        if ctx.db.select("final_report", eq={"date": str(cut.date())}, limit=1):
            return False  # already written for this checkpoint
        title = f"CHECKPOINT {k} VERDICT" if len(checkpoints(cfg, st)) > 1 else "FINAL VERDICT"
    from quant.reports.final import write_verdict

    write_verdict(ctx, [d for d in sess if d <= pd.Timestamp(cut)], md, title)
    return True
