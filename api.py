"""FastAPI application — REST API + SSE + static file serving."""
import asyncio
import json
import logging
from datetime import date, datetime
from typing import Optional

from fastapi import FastAPI, HTTPException, Depends, Request, Header
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from config import settings
import database as db
from processor import process_pending, build_and_send_daily_summary, set_sse_emitter

logger = logging.getLogger(__name__)
app = FastAPI(title="Pi Message Assistant", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── SSE broadcast ────────────────────────────────────────────────────────────

_sse_queues: list[asyncio.Queue] = []


async def _emit(event_type: str, data: dict):
    payload = json.dumps({"type": event_type, **data})
    for q in list(_sse_queues):
        try:
            q.put_nowait(payload)
        except asyncio.QueueFull:
            pass


set_sse_emitter(_emit)


@app.get("/api/events/stream")
async def sse_stream(request: Request):
    q: asyncio.Queue = asyncio.Queue(maxsize=50)
    _sse_queues.append(q)

    async def generator():
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    data = q.get_nowait()
                    yield {"data": data}
                except asyncio.QueueEmpty:
                    await asyncio.sleep(0.5)
        finally:
            _sse_queues.remove(q)

    return EventSourceResponse(generator())


# ── Auth dependency ─────────────────────────────────────────────────────────

def verify_webhook_token(authorization: Optional[str] = Header(None)):
    if settings.webhook_secret == "change-me-to-something-random":
        return  # Not yet configured — pass through with warning
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    token = authorization.removeprefix("Bearer ").strip()
    if token != settings.webhook_secret:
        raise HTTPException(status_code=403, detail="Invalid token")


# ── Webhook (receives messages from iPhone Shortcuts) ────────────────────────

class IncomingMessage(BaseModel):
    sender: str
    content: str
    timestamp: Optional[str] = None  # ISO string, optional


@app.post("/webhook/message", dependencies=[Depends(verify_webhook_token)])
async def receive_message(payload: IncomingMessage):
    """Endpoint called by iPhone Shortcuts automation when a message arrives."""
    if not payload.content.strip():
        raise HTTPException(status_code=400, detail="Empty message content")

    msg = await db.save_message(sender=payload.sender, content=payload.content)
    await _emit("message_received", {"id": msg.id, "sender": msg.sender, "content": msg.content[:200]})

    # Process immediately in background (don't block the Shortcut response)
    asyncio.create_task(_process_one(msg))

    return {"status": "received", "id": msg.id}


async def _process_one(msg):
    from processor import process_message
    try:
        await process_message(msg)
    except Exception as e:
        logger.error(f"Background processing error: {e}")


# ── Messages ────────────────────────────────────────────────────────────────

@app.get("/api/messages")
async def list_messages(limit: int = 50):
    msgs = await db.get_recent_messages(limit=limit)
    return [
        {
            "id": m.id, "sender": m.sender, "content": m.content,
            "received_at": m.received_at.isoformat(),
            "processed": m.processed, "brief_summary": m.brief_summary,
        }
        for m in msgs
    ]


# ── Todos ────────────────────────────────────────────────────────────────────

class TodoCreate(BaseModel):
    content: str
    due_date: Optional[str] = None
    priority: str = "medium"


@app.get("/api/todos")
async def list_todos(include_completed: bool = False):
    todos = await db.get_todos(include_completed=include_completed)
    return [
        {
            "id": t.id, "content": t.content,
            "due_date": t.due_date.isoformat() if t.due_date else None,
            "priority": t.priority, "completed": t.completed,
            "created_at": t.created_at.isoformat(),
        }
        for t in todos
    ]


@app.post("/api/todos")
async def create_todo(body: TodoCreate):
    due = None
    if body.due_date:
        try:
            due = datetime.strptime(body.due_date, "%Y-%m-%d").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="due_date must be YYYY-MM-DD")
    todo = await db.save_todo(content=body.content, due_date=due, priority=body.priority)
    await _emit("todo_created", {"id": todo.id, "content": todo.content})
    return {"id": todo.id, "status": "created"}


@app.post("/api/todos/{todo_id}/complete")
async def complete_todo(todo_id: int):
    await db.complete_todo(todo_id)
    await _emit("todo_completed", {"id": todo_id})
    return {"status": "completed"}


# ── Reminders ────────────────────────────────────────────────────────────────

class ReminderCreate(BaseModel):
    content: str
    remind_at: Optional[str] = None


@app.get("/api/reminders")
async def list_reminders(include_completed: bool = False):
    reminders = await db.get_reminders(include_completed=include_completed)
    return [
        {
            "id": r.id, "content": r.content,
            "remind_at": r.remind_at.isoformat() if r.remind_at else None,
            "completed": r.completed,
            "created_at": r.created_at.isoformat(),
        }
        for r in reminders
    ]


@app.post("/api/reminders")
async def create_reminder(body: ReminderCreate):
    remind_at = None
    if body.remind_at:
        try:
            remind_at = datetime.fromisoformat(body.remind_at)
        except ValueError:
            raise HTTPException(status_code=400, detail="remind_at must be ISO datetime")
    reminder = await db.save_reminder(content=body.content, remind_at=remind_at)
    return {"id": reminder.id, "status": "created"}


@app.post("/api/reminders/{reminder_id}/complete")
async def complete_reminder(reminder_id: int):
    await db.complete_reminder(reminder_id)
    return {"status": "completed"}


# ── Events ───────────────────────────────────────────────────────────────────

@app.get("/api/events")
async def list_events():
    events = await db.get_events_upcoming()
    return [
        {
            "id": e.id, "title": e.title,
            "start_time": e.start_time.isoformat(),
            "end_time": e.end_time.isoformat() if e.end_time else None,
            "location": e.location, "description": e.description,
        }
        for e in events
    ]


# ── Summary ──────────────────────────────────────────────────────────────────

@app.get("/api/summary")
async def get_summary():
    """Get today's summary, generating it on-demand if it doesn't exist yet."""
    from sqlalchemy import select as sa_select
    today = date.today()
    async with db.AsyncSessionLocal() as s:
        result = await s.execute(
            sa_select(db.DailySummary).where(db.DailySummary.summary_date == today)
        )
        existing = result.scalar_one_or_none()
    if existing:
        return {"date": str(today), "content": existing.content}
    return {"date": str(today), "content": None, "message": "No summary yet — will be generated at the scheduled time or click Generate."}


@app.post("/api/summary/generate")
async def trigger_summary():
    """Manually trigger daily summary generation."""
    asyncio.create_task(build_and_send_daily_summary())
    return {"status": "generating", "message": "Summary generation started. Check back in ~30 seconds."}


# ── Process now ──────────────────────────────────────────────────────────────

@app.post("/api/process")
async def trigger_processing():
    """Manually trigger message processing."""
    asyncio.create_task(_run_processing())
    return {"status": "started"}


async def _run_processing():
    count = await process_pending()
    await _emit("processing_complete", {"processed": count})


# ── Stats ────────────────────────────────────────────────────────────────────

@app.get("/api/stats")
async def get_stats():
    return await db.get_stats()


# ── Health ───────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    from llm import check_ollama
    ollama_ok, ollama_msg = check_ollama()
    return {
        "status": "ok",
        "ollama": {"ok": ollama_ok, "message": ollama_msg},
        "icloud_sync": settings.icloud_sync,
        "notifications": {
            "email": settings.email_enabled,
            "ntfy": settings.ntfy_enabled,
        },
    }


# ── Static / PWA ─────────────────────────────────────────────────────────────

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/", response_class=HTMLResponse)
@app.get("/{path:path}", response_class=HTMLResponse)
async def serve_spa(path: str = ""):
    # Don't catch API routes
    if path.startswith("api/") or path.startswith("webhook/") or path == "health":
        raise HTTPException(status_code=404)
    with open("static/index.html") as f:
        return HTMLResponse(content=f.read())
