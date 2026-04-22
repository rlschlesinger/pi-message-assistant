"""APScheduler background jobs."""
import asyncio
import logging
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from config import settings

logger = logging.getLogger(__name__)
scheduler = AsyncIOScheduler(timezone=settings.timezone)


def setup_jobs():
    """Register all scheduled jobs. Call after processor is imported."""
    from processor import process_pending, build_and_send_daily_summary

    # Process incoming messages every 2 minutes
    scheduler.add_job(
        process_pending,
        IntervalTrigger(minutes=2),
        id="process_messages",
        name="Process pending messages",
        replace_existing=True,
        max_instances=1,
    )

    # Daily summary
    scheduler.add_job(
        build_and_send_daily_summary,
        CronTrigger(hour=settings.summary_hour, minute=settings.summary_minute, timezone=settings.timezone),
        id="daily_summary",
        name=f"Daily summary at {settings.summary_hour:02d}:{settings.summary_minute:02d}",
        replace_existing=True,
        max_instances=1,
    )

    logger.info(f"Scheduler configured — processing every 2 min, summary at {settings.summary_hour:02d}:{settings.summary_minute:02d} {settings.timezone}")
