"""Message processing pipeline: LLM extraction → DB save → iCloud sync → notification."""
import asyncio
import logging
from datetime import datetime
from typing import Optional

from database import (
    get_unprocessed_messages, mark_message_processed,
    save_todo, save_reminder, save_event, save_note,
    get_todos, get_reminders, get_events_upcoming, get_recent_messages,
    save_summary
)
from llm import extract_actions, generate_summary
from integrations import (
    sync_todo_to_icloud, sync_event_to_icloud,
    deliver_summary, send_action_notification
)

logger = logging.getLogger(__name__)

# Emitter for SSE — injected by server.py at startup
_sse_emit = None


def set_sse_emitter(fn):
    global _sse_emit
    _sse_emit = fn


async def _emit(event_type: str, data: dict):
    if _sse_emit:
        await _sse_emit(event_type, data)


async def process_message(message) -> dict:
    """Run a single message through the full extraction pipeline."""
    logger.info(f"Processing message {message.id} from {message.sender}")

    try:
        extracted = await asyncio.to_thread(extract_actions, message.sender, message.content)
    except Exception as e:
        logger.error(f"LLM extraction failed for message {message.id}: {e}")
        await mark_message_processed(message.id, "LLM error")
        return {"error": str(e)}

    results = {"todos": [], "reminders": [], "events": [], "notes": []}

    # Todos
    for t in extracted.get("todos", []):
        due = None
        if t.get("due_date"):
            try:
                due = datetime.strptime(t["due_date"], "%Y-%m-%d").date()
            except ValueError:
                pass
        todo = await save_todo(
            content=t["content"],
            due_date=due,
            priority=t.get("priority", "medium"),
            source_id=message.id,
        )
        await asyncio.to_thread(sync_todo_to_icloud, todo.content, due, todo.priority)
        results["todos"].append(todo.content)
        await send_action_notification("todo", todo.content)

    # Reminders
    for r in extracted.get("reminders", []):
        remind_at = None
        if r.get("remind_at"):
            try:
                remind_at = datetime.fromisoformat(r["remind_at"])
            except ValueError:
                pass
        reminder = await save_reminder(
            content=r["content"],
            remind_at=remind_at,
            source_id=message.id,
        )
        results["reminders"].append(reminder.content)
        await send_action_notification("reminder", reminder.content)

    # Events
    for e in extracted.get("events", []):
        try:
            start = datetime.fromisoformat(e["start_time"])
        except (ValueError, KeyError):
            continue
        end = None
        if e.get("end_time"):
            try:
                end = datetime.fromisoformat(e["end_time"])
            except ValueError:
                pass
        event = await save_event(
            title=e["title"],
            start_time=start,
            end_time=end,
            location=e.get("location"),
            description=e.get("description"),
            source_id=message.id,
        )
        await asyncio.to_thread(sync_event_to_icloud, event.title, start, end, event.location, event.description)
        results["events"].append(event.title)
        await send_action_notification("event", f"{event.title} at {start.strftime('%b %d %H:%M')}")

    # Notes
    for n in extracted.get("notes", []):
        note = await save_note(content=n, source_id=message.id)
        results["notes"].append(note.content)

    summary = extracted.get("brief_summary", "")
    await mark_message_processed(message.id, summary)

    await _emit("message_processed", {
        "message_id": message.id,
        "sender": message.sender,
        "summary": summary,
        "extracted": results,
    })

    logger.info(f"Message {message.id} → {len(results['todos'])} todos, {len(results['reminders'])} reminders, {len(results['events'])} events")
    return results


async def process_pending():
    """Process all unprocessed messages. Called by scheduler."""
    messages = await get_unprocessed_messages()
    if not messages:
        return 0
    processed = 0
    for msg in messages:
        try:
            await process_message(msg)
            processed += 1
        except Exception as e:
            logger.error(f"Failed to process message {msg.id}: {e}")
    return processed


async def build_and_send_daily_summary(target_date=None) -> str:
    """Generate and deliver the daily summary. Returns summary text."""
    from datetime import date
    today = target_date or date.today()

    # Pull data
    raw_todos = await get_todos(include_completed=False)
    raw_reminders = await get_reminders(include_completed=False)
    raw_events = await get_events_upcoming()
    raw_messages = await get_recent_messages(limit=30)

    todos = [{"content": t.content, "priority": t.priority, "due_date": str(t.due_date) if t.due_date else None} for t in raw_todos]
    reminders = [{"content": r.content, "remind_at": str(r.remind_at) if r.remind_at else None} for r in raw_reminders]
    events = [{"title": e.title, "start_time": str(e.start_time), "location": e.location} for e in raw_events]
    messages = [{"sender": m.sender, "content": m.content} for m in raw_messages[:20]]
    notes = []  # Could add notes here if desired

    try:
        text = await asyncio.to_thread(generate_summary, messages, todos, reminders, events, notes)
    except Exception as e:
        text = f"Summary generation failed: {e}\n\nOpen todos: {len(todos)}\nUpcoming events: {len(events)}"

    await save_summary(today, text)

    date_label = today.strftime("%A, %B %d, %Y")
    delivery = await deliver_summary(text, date_label)
    logger.info(f"Daily summary sent — email:{delivery.get('email')}, ntfy:{delivery.get('ntfy')}")

    await _emit("summary_generated", {"date": str(today), "preview": text[:200]})
    return text
