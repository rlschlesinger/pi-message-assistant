"""SQLite database — models, init, and all CRUD operations."""
import asyncio
from datetime import datetime, date
from typing import Optional
from sqlalchemy import (
    Column, Integer, String, Boolean, DateTime, Date, Text, Float, select, update, func
)
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

DATABASE_URL = "sqlite+aiosqlite:///./assistant.db"

engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True, index=True)
    sender = Column(String, nullable=False)
    content = Column(Text, nullable=False)
    received_at = Column(DateTime, default=datetime.utcnow)
    processed = Column(Boolean, default=False)
    brief_summary = Column(Text, nullable=True)


class Todo(Base):
    __tablename__ = "todos"
    id = Column(Integer, primary_key=True, index=True)
    content = Column(Text, nullable=False)
    due_date = Column(Date, nullable=True)
    priority = Column(String, default="medium")  # high / medium / low
    completed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    source_message_id = Column(Integer, nullable=True)
    icloud_uid = Column(String, nullable=True)


class Reminder(Base):
    __tablename__ = "reminders"
    id = Column(Integer, primary_key=True, index=True)
    content = Column(Text, nullable=False)
    remind_at = Column(DateTime, nullable=True)
    completed = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    source_message_id = Column(Integer, nullable=True)
    icloud_uid = Column(String, nullable=True)


class CalEvent(Base):
    __tablename__ = "events"
    id = Column(Integer, primary_key=True, index=True)
    title = Column(String, nullable=False)
    start_time = Column(DateTime, nullable=False)
    end_time = Column(DateTime, nullable=True)
    location = Column(String, nullable=True)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    source_message_id = Column(Integer, nullable=True)
    icloud_uid = Column(String, nullable=True)


class Note(Base):
    __tablename__ = "notes"
    id = Column(Integer, primary_key=True, index=True)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    source_message_id = Column(Integer, nullable=True)


class DailySummary(Base):
    __tablename__ = "summaries"
    id = Column(Integer, primary_key=True, index=True)
    summary_date = Column(Date, unique=True, nullable=False)
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
    sent = Column(Boolean, default=False)


async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


# ── CRUD helpers ────────────────────────────────────────────────────────────

async def save_message(sender: str, content: str) -> Message:
    async with AsyncSessionLocal() as s:
        msg = Message(sender=sender, content=content)
        s.add(msg)
        await s.commit()
        await s.refresh(msg)
        return msg


async def get_unprocessed_messages() -> list[Message]:
    async with AsyncSessionLocal() as s:
        result = await s.execute(select(Message).where(Message.processed == False))
        return result.scalars().all()


async def mark_message_processed(message_id: int, summary: str = ""):
    async with AsyncSessionLocal() as s:
        await s.execute(
            update(Message)
            .where(Message.id == message_id)
            .values(processed=True, brief_summary=summary)
        )
        await s.commit()


async def save_todo(content: str, due_date=None, priority="medium", source_id=None) -> Todo:
    async with AsyncSessionLocal() as s:
        todo = Todo(content=content, due_date=due_date, priority=priority, source_message_id=source_id)
        s.add(todo)
        await s.commit()
        await s.refresh(todo)
        return todo


async def save_reminder(content: str, remind_at=None, source_id=None) -> Reminder:
    async with AsyncSessionLocal() as s:
        r = Reminder(content=content, remind_at=remind_at, source_message_id=source_id)
        s.add(r)
        await s.commit()
        await s.refresh(r)
        return r


async def save_event(title: str, start_time: datetime, end_time=None, location=None, description=None, source_id=None) -> CalEvent:
    async with AsyncSessionLocal() as s:
        ev = CalEvent(
            title=title, start_time=start_time, end_time=end_time,
            location=location, description=description, source_message_id=source_id
        )
        s.add(ev)
        await s.commit()
        await s.refresh(ev)
        return ev


async def save_note(content: str, source_id=None) -> Note:
    async with AsyncSessionLocal() as s:
        note = Note(content=content, source_message_id=source_id)
        s.add(note)
        await s.commit()
        await s.refresh(note)
        return note


async def get_todos(include_completed=False) -> list[Todo]:
    async with AsyncSessionLocal() as s:
        q = select(Todo)
        if not include_completed:
            q = q.where(Todo.completed == False)
        q = q.order_by(Todo.due_date.asc().nulls_last(), Todo.created_at.desc())
        return (await s.execute(q)).scalars().all()


async def get_reminders(include_completed=False) -> list[Reminder]:
    async with AsyncSessionLocal() as s:
        q = select(Reminder)
        if not include_completed:
            q = q.where(Reminder.completed == False)
        q = q.order_by(Reminder.remind_at.asc().nulls_last())
        return (await s.execute(q)).scalars().all()


async def get_events_upcoming() -> list[CalEvent]:
    async with AsyncSessionLocal() as s:
        q = select(CalEvent).where(CalEvent.start_time >= datetime.utcnow()).order_by(CalEvent.start_time)
        return (await s.execute(q)).scalars().all()


async def get_messages_for_date(target_date: date) -> list[Message]:
    async with AsyncSessionLocal() as s:
        start = datetime.combine(target_date, datetime.min.time())
        end = datetime.combine(target_date, datetime.max.time())
        q = select(Message).where(Message.received_at >= start, Message.received_at <= end)
        return (await s.execute(q)).scalars().all()


async def get_todos_created_since(since: datetime) -> list[Todo]:
    async with AsyncSessionLocal() as s:
        q = select(Todo).where(Todo.created_at >= since)
        return (await s.execute(q)).scalars().all()


async def complete_todo(todo_id: int):
    async with AsyncSessionLocal() as s:
        await s.execute(update(Todo).where(Todo.id == todo_id).values(completed=True))
        await s.commit()


async def complete_reminder(reminder_id: int):
    async with AsyncSessionLocal() as s:
        await s.execute(update(Reminder).where(Reminder.id == reminder_id).values(completed=True))
        await s.commit()


async def save_summary(summary_date: date, content: str) -> DailySummary:
    async with AsyncSessionLocal() as s:
        existing = await s.execute(select(DailySummary).where(DailySummary.summary_date == summary_date))
        existing = existing.scalar_one_or_none()
        if existing:
            existing.content = content
            existing.sent = False
            await s.commit()
            return existing
        ds = DailySummary(summary_date=summary_date, content=content)
        s.add(ds)
        await s.commit()
        await s.refresh(ds)
        return ds


async def get_recent_messages(limit=50) -> list[Message]:
    async with AsyncSessionLocal() as s:
        q = select(Message).order_by(Message.received_at.desc()).limit(limit)
        return (await s.execute(q)).scalars().all()


async def get_stats() -> dict:
    async with AsyncSessionLocal() as s:
        total_msgs = (await s.execute(select(func.count(Message.id)))).scalar()
        open_todos = (await s.execute(select(func.count(Todo.id)).where(Todo.completed == False))).scalar()
        open_reminders = (await s.execute(select(func.count(Reminder.id)).where(Reminder.completed == False))).scalar()
        upcoming_events = (await s.execute(
            select(func.count(CalEvent.id)).where(CalEvent.start_time >= datetime.utcnow())
        )).scalar()
        return {
            "total_messages": total_msgs or 0,
            "open_todos": open_todos or 0,
            "open_reminders": open_reminders or 0,
            "upcoming_events": upcoming_events or 0,
        }
