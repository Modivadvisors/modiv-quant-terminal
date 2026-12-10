"""Log one GitHub Actions job's billed minutes to ``actions_usage`` (SPEC §9.3).

Each workflow records ``JOB_STARTED=$(date +%s)`` in its first step and calls this in a final
``if: always()`` step, so skipped trade runs (which still bill a minute) are counted too.

    python -m jobs.log_minutes --started 1765900000 --workflow trade
"""

from __future__ import annotations

import argparse
import sys
import time

from jobs.common import log_actions_minutes
from quant.config import Secrets
from quant.db.client import connect


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--started", type=float, required=True, help="job start, epoch seconds")
    ap.add_argument("--workflow", default="")
    a = ap.parse_args(argv)
    sec = Secrets.from_env()
    if not sec.has_db:
        print("no database configured; minutes not logged")
        return 0
    minutes = (time.time() - a.started) / 60.0
    try:
        row = log_actions_minutes(connect(sec), minutes)
        print(f"{a.workflow}: {minutes:.2f} min (billed {max(1, -(-minutes // 1)):.0f}); month {row['minutes_used']:.0f} used, "
              f"{row['projected']:.0f} projected")
    except Exception as exc:  # never fail a workflow over bookkeeping
        print(f"minutes not logged: {type(exc).__name__}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
