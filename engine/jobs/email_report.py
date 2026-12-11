"""Email tonight's daily report (D-041). Run by research.yml after the research step, even if research
failed (the post-close trade run already wrote a report). Sends once per trading day; skips weekends and
holidays, a missing report, or missing SMTP secrets (logged, exit 0).

    python -m jobs.email_report [--dry] [--force]
"""

from __future__ import annotations

import argparse
import os
import sys

import pandas as pd

from jobs.common import Ctx, finish, make_ctx
from quant.calendars import is_session
from quant.reports.email import build_message, send, subject_summary

SENT_KEY = "report_emailed_date"


def run(ctx: Ctx, force: bool = False, sender=send) -> dict:
    cfg, db, log = ctx.cfg, ctx.db, ctx.log
    ec = cfg.get("report_email", {})
    today = ctx.now.tz_convert("America/New_York").date().isoformat()
    if not ec.get("enabled", True):
        return {"status": "skipped", "reason": "disabled in config"}
    if not (is_session("US", today) or is_session("CA", today)) and not force:
        return {"status": "skipped", "reason": "no session today"}
    user, pw = os.environ.get("SMTP_USER", ""), os.environ.get("SMTP_PASSWORD", "")
    to = os.environ.get("REPORT_EMAIL_TO", "") or user
    if not (user and pw):
        log.info("email", "SMTP_USER / SMTP_PASSWORD not set; report not emailed")
        return {"status": "skipped", "reason": "smtp secrets missing"}
    if db.get_setting(SENT_KEY) == today and not force:
        return {"status": "skipped", "reason": "already sent"}
    rows = db.select("daily_reports", eq={"date": today}, limit=1)
    if not rows:
        log.warn("email", f"No daily report for {today}; nothing emailed")
        return {"status": "skipped", "reason": "no report"}
    r = rows[0]
    msg = build_message(r["markdown"], today, user, to, ec.get("subject_prefix", "MQT daily report"),
                        subject_summary(r.get("metrics") or {}))
    if ctx.dry:
        return {"status": "dry", "subject": msg["Subject"]}
    sender(msg, ec.get("smtp_host", "smtp.gmail.com"), int(ec.get("smtp_port", 465)), user, pw)
    db.set_setting(SENT_KEY, today)
    log.info("email", f"Daily report for {today} emailed")
    return {"status": "ok", "subject": msg["Subject"]}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--force", action="store_true", help="send even if already sent or not a session day")
    a = ap.parse_args(argv)
    ctx = make_ctx("email", "E", dry=a.dry, now=pd.Timestamp.now(tz="UTC"))
    try:
        out = run(ctx, force=a.force)
        finish(ctx, "ok", summary=out)
        return 0
    except Exception as exc:  # noqa: BLE001  (a failed email is logged; it never fails the workflow)
        ctx.log.event("ERROR", "email", f"Emailing the daily report failed: {type(exc).__name__}: {exc}")
        finish(ctx, "error", error=str(exc))
        return 0


if __name__ == "__main__":
    sys.exit(main())
