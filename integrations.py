"""iCloud CalDAV sync + notification delivery (email and ntfy.sh)."""
import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

from config import settings

logger = logging.getLogger(__name__)

# ── iCloud CalDAV ───────────────────────────────────────────────────────────

ICLOUD_CALDAV_URL = "https://caldav.icloud.com"


def _get_caldav_principal():
    """Return authenticated CalDAV principal (lazy import so caldav is optional)."""
    import caldav
    client = caldav.DAVClient(
        url=ICLOUD_CALDAV_URL,
        username=settings.icloud_email,
        password=settings.icloud_app_password,
    )
    return client.principal()


def sync_todo_to_icloud(content: str, due_date=None, priority: str = "medium") -> Optional[str]:
    """Create a Reminder in iCloud via CalDAV VTODO. Returns UID on success."""
    if not settings.icloud_sync:
        return None
    try:
        from caldav.lib import error as caldav_error
        principal = _get_caldav_principal()
        # Find the Reminders calendar (tasks calendar)
        for cal in principal.calendars():
            comp_types = getattr(cal, "supported_calendar_component_set", [])
            if "VTODO" in str(comp_types):
                prio_map = {"high": 1, "medium": 5, "low": 9}
                vtodo = f"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//pi-assistant//EN
BEGIN:VTODO
SUMMARY:{content}
PRIORITY:{prio_map.get(priority, 5)}
STATUS:NEEDS-ACTION
"""
                if due_date:
                    vtodo += f"DUE;VALUE=DATE:{due_date.strftime('%Y%m%d')}\n"
                vtodo += "END:VTODO\nEND:VCALENDAR"
                task = cal.save_todo(vtodo)
                return str(task.url)
    except Exception as e:
        logger.warning(f"iCloud todo sync failed: {e}")
    return None


def sync_event_to_icloud(title: str, start_time: datetime, end_time: Optional[datetime], location=None, description=None) -> Optional[str]:
    """Create a Calendar event in iCloud via CalDAV VEVENT. Returns UID on success."""
    if not settings.icloud_sync:
        return None
    try:
        principal = _get_caldav_principal()
        for cal in principal.calendars():
            comp_types = getattr(cal, "supported_calendar_component_set", [])
            if "VEVENT" in str(comp_types):
                fmt = "%Y%m%dT%H%M%SZ"
                end = end_time or (start_time + timedelta(hours=1))
                vevent = f"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//pi-assistant//EN
BEGIN:VEVENT
SUMMARY:{title}
DTSTART:{start_time.strftime(fmt)}
DTEND:{end.strftime(fmt)}
"""
                if location:
                    vevent += f"LOCATION:{location}\n"
                if description:
                    vevent += f"DESCRIPTION:{description}\n"
                vevent += "END:VEVENT\nEND:VCALENDAR"
                event = cal.save_event(vevent)
                return str(event.url)
    except Exception as e:
        logger.warning(f"iCloud event sync failed: {e}")
    return None


# ── Notifications ───────────────────────────────────────────────────────────

async def send_ntfy(title: str, message: str, priority: str = "default") -> bool:
    """Send a push notification via ntfy.sh."""
    if not settings.ntfy_enabled:
        return False
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"https://ntfy.sh/{settings.ntfy_topic}",
                content=message,
                headers={
                    "Title": title,
                    "Priority": priority,
                    "Tags": "robot,memo",
                },
            )
            return resp.status_code == 200
    except Exception as e:
        logger.warning(f"ntfy notification failed: {e}")
        return False


async def send_email(subject: str, body: str) -> bool:
    """Send an email via SMTP (async)."""
    if not settings.email_enabled:
        return False
    try:
        import aiosmtplib
        from email.mime.text import MIMEText
        msg = MIMEText(body, "plain")
        msg["From"] = settings.smtp_user
        msg["To"] = settings.summary_to_email
        msg["Subject"] = subject

        await aiosmtplib.send(
            msg,
            hostname=settings.smtp_host,
            port=settings.smtp_port,
            username=settings.smtp_user,
            password=settings.smtp_password,
            start_tls=True,
        )
        return True
    except Exception as e:
        logger.warning(f"Email send failed: {e}")
        return False


async def deliver_summary(summary_text: str, date_label: str) -> dict:
    """Deliver daily summary via all configured channels. Returns delivery status."""
    subject = f"Daily Summary — {date_label}"
    results = {}

    email_ok = await send_email(subject, summary_text)
    results["email"] = email_ok

    ntfy_ok = await send_ntfy(subject, summary_text[:500] + ("..." if len(summary_text) > 500 else ""))
    results["ntfy"] = ntfy_ok

    return results


async def send_action_notification(item_type: str, content: str) -> bool:
    """Send immediate notification when a new action item is extracted."""
    if not settings.ntfy_enabled:
        return False
    icons = {"todo": "white_check_mark", "reminder": "alarm_clock", "event": "calendar", "note": "memo"}
    tag = icons.get(item_type, "bell")
    title = f"New {item_type.title()} from message"
    return await send_ntfy(title, content, priority="default")
