"""Weekly ingest schedule: every Monday 04:00 in TZ, plus a catch-up run at startup.

The catch-up run happens when the last successful run finished more than 7 days ago, or there is none.
"""

from __future__ import annotations

import os
import sys
import threading
from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from mtg_common.db import connect
from ingest import runner

CATCHUP_AFTER = timedelta(days=7)


def _run_all(trigger: str) -> None:
    """Run a full ingest. runner.run() does nothing if another run is already going."""
    try:
        runner.run(source="all", trigger=trigger)
    except Exception as e:  # noqa: BLE001 - a scheduled job must not kill the scheduler
        print(f"scheduled ingest ({trigger}) failed: {e}", file=sys.stderr)


def catch_up_needed() -> bool:
    """True when the last successful run is older than 7 days, or there is none."""
    conn = connect()
    try:
        last = conn.execute("SELECT max(finished_at) FROM ingest.ingest_runs WHERE status = 'success'").fetchone()[0]
    finally:
        conn.close()
    return last is None or datetime.now(timezone.utc) - last > CATCHUP_AFTER


def start() -> BackgroundScheduler:
    """Start the weekly job and, when needed, a catch-up run in the background."""
    tz = os.environ.get("TZ", "Asia/Singapore")
    sched = BackgroundScheduler(timezone=tz)
    sched.add_job(
        _run_all,
        CronTrigger(day_of_week="mon", hour=4, minute=0, timezone=tz),
        kwargs={"trigger": "schedule"},
        id="weekly-ingest",
        replace_existing=True,
    )
    sched.start()
    try:
        needed = catch_up_needed()
    except Exception as e:  # noqa: BLE001 - the service still starts; the weekly job will run
        print(f"could not check for a catch-up run: {e}", file=sys.stderr)
        needed = False
    if needed:
        print("last successful ingest is over 7 days old (or missing); starting a catch-up run")
        threading.Thread(target=_run_all, args=("startup",), daemon=True).start()
    return sched
