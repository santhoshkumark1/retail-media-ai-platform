"""Scheduled reporting workflow.

    python -m workflows.scheduler            # run forever: every Monday 08:00 (REPORT_CRON)
    python -m workflows.scheduler --run-now  # manual execution, then exit

The schedule is a standard 5-field cron expression (env REPORT_CRON, default "0 8 * * MON").
In docker-compose this runs as its own `scheduler` service.
"""
from __future__ import annotations

import argparse
import logging
import os

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from workflows.reporting import run_and_log

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("report-scheduler")


def scheduled_job() -> None:
    try:
        result = run_and_log("scheduled")
        log.info("weekly report generated: %s", result["files"]["excel"])
    except Exception:  # keep the scheduler alive; failure is recorded in report_runs
        log.exception("weekly report failed")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--run-now", action="store_true", help="run once immediately and exit")
    args = p.parse_args()
    if args.run_now:
        result = run_and_log("manual")
        log.info("manual report generated: %s", result["files"])
        return
    cron = os.getenv("REPORT_CRON", "0 8 * * MON")
    sched = BlockingScheduler(timezone=os.getenv("REPORT_TZ", "UTC"))
    sched.add_job(scheduled_job, CronTrigger.from_crontab(cron), id="weekly_report", max_instances=1, coalesce=True)
    log.info("scheduler started with cron '%s'", cron)
    sched.start()


if __name__ == "__main__":
    main()
