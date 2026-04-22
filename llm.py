"""LLM integration via Ollama.

The Ollama server must be running locally. On Pi 5 with AI HAT 2:
  - Default: CPU inference via llama.cpp backend in Ollama (works out of the box)
  - Hailo AI HAT 2: Hailo currently accelerates vision models natively; for LLMs
    you can use hailo-rpi5-examples or compile models via the Hailo Dataflow Compiler.
    Set USE_HAILO=true and ensure `hailort` is installed for future HAT LLM support.
    Until native Hailo LLM inference is stable, Ollama CPU inference is recommended.

Recommended models for Pi 5 (8GB RAM):
  - llama3.2:1b  (~800MB, fastest, ~15 tok/s on Pi 5)
  - llama3.2:3b  (~2GB, best quality/speed balance, ~6 tok/s on Pi 5)
  - phi3:mini    (~2.3GB, excellent reasoning for its size)
"""
import json
import re
from datetime import datetime
from typing import Optional

import httpx

from config import settings

EXTRACTION_SYSTEM = """\
You are a personal assistant that reads incoming text messages and extracts actionable items.
Today's date and time is {now}. User's name: {name}.

Analyze the message and extract any:
1. TODO items — tasks the user needs to do
2. Reminders — things to remember at a specific time/date
3. Calendar events — meetings, appointments, scheduled activities with a time
4. Notes — important information worth saving

Return ONLY valid JSON, no explanation, no markdown. Use this exact structure:
{
  "todos": [
    {"content": "...", "due_date": "YYYY-MM-DD or null", "priority": "high|medium|low"}
  ],
  "reminders": [
    {"content": "...", "remind_at": "YYYY-MM-DDTHH:MM:SS or null"}
  ],
  "events": [
    {
      "title": "...",
      "start_time": "YYYY-MM-DDTHH:MM:SS",
      "end_time": "YYYY-MM-DDTHH:MM:SS or null",
      "location": "... or null",
      "description": "... or null"
    }
  ],
  "notes": ["..."],
  "is_actionable": true,
  "brief_summary": "One sentence summary of what was extracted"
}

If there is nothing actionable, return is_actionable: false with empty arrays and brief_summary explaining.
Infer reasonable times from context (e.g. "tomorrow" means next day, "next week" means 7 days from now).
"""

SUMMARY_SYSTEM = """\
You are {name}'s personal assistant. Write a friendly, concise daily briefing.
Today is {date}.

Format it clearly with sections:
• Yesterday's activity (messages received, what they contained)
• Open action items (todos + reminders)
• Upcoming events
• Any notes worth highlighting

Keep it under 300 words. Be direct and helpful, like a good EA.
"""


def _ollama_chat(system: str, user_content: str, expect_json: bool = False) -> str:
    payload = {
        "model": settings.ollama_model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user_content},
        ],
        "stream": False,
        "options": {"temperature": 0.1 if expect_json else 0.7},
    }
    if expect_json:
        payload["format"] = "json"

    try:
        with httpx.Client(timeout=120.0) as client:
            resp = client.post(f"{settings.ollama_url}/api/chat", json=payload)
            resp.raise_for_status()
            return resp.json()["message"]["content"]
    except httpx.ConnectError:
        raise RuntimeError(
            f"Cannot connect to Ollama at {settings.ollama_url}. "
            "Is it running? Run: ollama serve"
        )


def _parse_json_response(text: str) -> dict:
    """Extract JSON from LLM response, stripping any surrounding text."""
    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Try to find JSON block
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    return {"todos": [], "reminders": [], "events": [], "notes": [], "is_actionable": False, "brief_summary": "Could not parse LLM response"}


def extract_actions(sender: str, content: str) -> dict:
    """Extract todos, reminders, events, and notes from an incoming message."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M (%A)")
    system = EXTRACTION_SYSTEM.format(now=now, name=settings.user_name)
    user_msg = f"Message from {sender}:\n\n{content}"
    raw = _ollama_chat(system, user_msg, expect_json=True)
    return _parse_json_response(raw)


def generate_summary(
    messages: list[dict],
    todos: list[dict],
    reminders: list[dict],
    events: list[dict],
    notes: list[dict],
) -> str:
    """Generate a natural-language daily summary."""
    today = datetime.now().strftime("%A, %B %d, %Y")
    system = SUMMARY_SYSTEM.format(name=settings.user_name, date=today)

    context = f"""
MESSAGES RECEIVED TODAY ({len(messages)} total):
{chr(10).join(f'- From {m["sender"]}: {m["content"][:200]}' for m in messages) or "None"}

OPEN TODOS ({len(todos)}):
{chr(10).join(f'- [{t["priority"].upper()}] {t["content"]} (due: {t.get("due_date") or "no date"})' for t in todos) or "None"}

UPCOMING REMINDERS ({len(reminders)}):
{chr(10).join(f'- {r["content"]} at {r.get("remind_at") or "unscheduled"}' for r in reminders) or "None"}

UPCOMING EVENTS ({len(events)}):
{chr(10).join(f'- {e["title"]} at {e["start_time"]}' + (f' @ {e["location"]}' if e.get("location") else "") for e in events) or "None"}

RECENT NOTES ({len(notes)}):
{chr(10).join(f'- {n["content"]}' for n in notes) or "None"}
"""
    return _ollama_chat(system, context)


def check_ollama() -> tuple[bool, str]:
    """Check if Ollama is running and the model is available."""
    try:
        with httpx.Client(timeout=5.0) as client:
            resp = client.get(f"{settings.ollama_url}/api/tags")
            resp.raise_for_status()
            models = [m["name"] for m in resp.json().get("models", [])]
            model_base = settings.ollama_model.split(":")[0]
            available = any(model_base in m for m in models)
            if not available:
                return False, f"Model '{settings.ollama_model}' not found. Run: ollama pull {settings.ollama_model}"
            return True, f"Ollama ready — model: {settings.ollama_model}"
    except Exception as e:
        return False, f"Ollama not reachable: {e}"
