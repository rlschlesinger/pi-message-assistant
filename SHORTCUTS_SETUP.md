# iPhone Shortcuts Setup

This guide walks you through forwarding iMessages to your Pi assistant using Apple Shortcuts automation.

## Prerequisites
- iPhone with iOS 16.4 or later
- Pi running the assistant on your local network (or via Tailscale for remote)
- Your Pi's local IP address (shown when you start the app, e.g. `192.168.1.42`)
- Your `WEBHOOK_SECRET` from your `.env` file

---

## Method 1: Personal Automation (Recommended)

This sends every incoming message to the Pi automatically.

### Step 1 — Create the Shortcut action

1. Open **Shortcuts** app on iPhone
2. Tap **+** to create a new shortcut
3. Name it **"Forward to Pi"**
4. Add action: **"Get Contents of URL"**
5. Configure:
   - **URL**: `http://192.168.1.42:8000/webhook/message` *(replace with your Pi's IP)*
   - **Method**: POST
   - **Request Body**: JSON
   - Add JSON fields:
     - `sender` → Shortcut Input (see step 2 for how to pass it)
     - `content` → Shortcut Input

> **Tip:** For remote access outside your home WiFi, use Tailscale:
> Install Tailscale on both Pi and iPhone, then use the Tailscale IP (e.g. `100.x.x.x`) instead.

### Step 2 — Set up the Automation

1. In Shortcuts, tap **Automation** tab → **+** → **Personal Automation**
2. Choose trigger: **Message** 
3. Set: "When I receive a message from **Anyone**" (or specific contacts)
4. Tap **Next**
5. Add action: **Run Shortcut** → select "Forward to Pi"
6. Before "Run Shortcut", add:
   - **Text** action with content: `Shortcut Input → Sender Name`
   - **Text** action with content: `Shortcut Input → Message Content`

### Simplified alternative

Since Shortcuts message automation has some limitations, here's the simplest working version:

1. **Automation** → **+** → **Personal Automation** → **Message**
2. Trigger: when I receive a message
3. Add action: **Get Contents of URL**
   - URL: `http://YOUR_PI_IP:8000/webhook/message`
   - Method: POST
   - Headers: `Authorization: Bearer YOUR_WEBHOOK_SECRET`
   - Body (JSON):
     ```json
     {
       "sender": "Shortcut Input - Sender Name",
       "content": "Shortcut Input - Message Text"
     }
     ```
4. Disable "Ask Before Running" — tap **Don't Ask**

> **Note:** iOS will show a notification each time the automation runs. This is by design for privacy. You can minimize this by setting the automation to run only for specific contacts.

---

## Method 2: Mac Bridge (More Reliable, Requires a Mac)

If you have a Mac that stays on and signed into iMessage, this script reads the iMessage database directly.

### Setup on Mac

1. Install Python 3 on Mac
2. Run this script as a LaunchAgent (starts automatically):

```python
#!/usr/bin/env python3
"""
mac_bridge.py — Run on Mac to forward iMessages to Pi
Requirements: pip install httpx
Usage: python mac_bridge.py
"""
import sqlite3
import time
import httpx
import os
from pathlib import Path
from datetime import datetime, timedelta

PI_URL = "http://192.168.1.42:8000"  # Your Pi's address
WEBHOOK_SECRET = "your-secret-here"
DB_PATH = Path.home() / "Library/Messages/chat.db"
POLL_INTERVAL = 30  # seconds

last_rowid = None

def get_new_messages():
    global last_rowid
    conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        query = """
            SELECT m.ROWID, m.text, h.id as sender, m.date
            FROM message m
            JOIN handle h ON m.handle_id = h.ROWID
            WHERE m.is_from_me = 0
              AND m.text IS NOT NULL
              AND m.text != ''
        """
        if last_rowid:
            query += f" AND m.ROWID > {last_rowid}"
        query += " ORDER BY m.ROWID ASC LIMIT 50"
        
        rows = conn.execute(query).fetchall()
        if rows:
            last_rowid = rows[-1]["ROWID"]
        return rows
    finally:
        conn.close()

def forward_message(sender, content):
    try:
        r = httpx.post(
            f"{PI_URL}/webhook/message",
            json={"sender": sender, "content": content},
            headers={"Authorization": f"Bearer {WEBHOOK_SECRET}"},
            timeout=10,
        )
        r.raise_for_status()
        print(f"[{datetime.now():%H:%M:%S}] Forwarded from {sender}: {content[:60]}...")
    except Exception as e:
        print(f"Error forwarding: {e}")

# Initialize last_rowid to current max so we only forward new messages
conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
result = conn.execute("SELECT MAX(ROWID) FROM message").fetchone()
last_rowid = result[0] if result[0] else 0
conn.close()
print(f"Mac bridge started. Watching from message ROWID > {last_rowid}")

while True:
    try:
        msgs = get_new_messages()
        for msg in msgs:
            if msg["text"]:
                forward_message(msg["sender"], msg["text"])
    except Exception as e:
        print(f"Poll error: {e}")
    time.sleep(POLL_INTERVAL)
```

3. To run automatically on Mac startup, create `~/Library/LaunchAgents/com.pi-assistant.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.pi-assistant</string>
    <key>ProgramArguments</key>
    <array>
        <string>/usr/bin/python3</string>
        <string>/path/to/mac_bridge.py</string>
    </array>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>StandardErrorPath</key>
    <string>/tmp/pi-bridge.log</string>
    <key>StandardOutPath</key>
    <string>/tmp/pi-bridge.log</string>
</dict>
</plist>
```

```bash
launchctl load ~/Library/LaunchAgents/com.pi-assistant.plist
```

---

## Testing the Webhook

Send a test message from your Mac/iPhone terminal or curl:

```bash
curl -X POST http://YOUR_PI_IP:8000/webhook/message \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_WEBHOOK_SECRET" \
  -d '{"sender": "Test", "content": "Reminder: call dentist next Tuesday at 2pm. Also need to pick up groceries."}'
```

You should see it appear in the web app within a few seconds.

---

## Remote Access via Tailscale

To access the Pi assistant from anywhere (not just home WiFi):

1. On Pi: `curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up`
2. On iPhone: Install Tailscale from App Store, sign in with same account
3. Use your Pi's Tailscale IP (`100.x.x.x`) in all URLs

This gives you a secure, encrypted tunnel — no port forwarding needed.
