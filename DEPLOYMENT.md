# Deploying Pi Message Assistant on Raspberry Pi 5

## Prerequisites

- Raspberry Pi 5 (8GB RAM recommended; 4GB works with the 1B model)
- Raspberry Pi OS 64-bit, Bookworm (Debian 12)
- Hailo AI HAT 2 physically installed (see Section 11)
- MicroSD card with 16GB+ free space (models are 1-3GB)
- iPhone with iOS 16.4+ for Shortcuts automation
- Same WiFi network as Pi (or Tailscale for remote — see Section 9)

---

## 1. Get the code onto your Pi

**Option A — scp from your Mac (recommended for now):**
```bash
# On your Mac, from the parent directory:
scp -r pi-message-assistant pi@<pi-ip-address>:~/pi-message-assistant
```

Find your Pi's IP: open the Pi terminal and run `hostname -I` or check your router's device list.

**Option B — USB drive:**
```bash
# On the Pi:
sudo mount /dev/sda1 /mnt
cp -r /mnt/pi-message-assistant ~/pi-message-assistant
```

**Option C — git (if you push the project to a repo first):**
```bash
git clone <your-repo-url> ~/pi-message-assistant
```

---

## 2. Run the installer

```bash
cd ~/pi-message-assistant
bash install.sh
```

What it does (takes 5-15 minutes first time):
1. Installs system packages (`python3-venv`, `git`, `curl`)
2. Installs Ollama (the local LLM runtime)
3. Pulls the LLM model — **`llama3.2:3b` downloads ~2GB**, so this is the slow step
4. Creates a Python virtual environment and installs all dependencies
5. Generates a `.env` file with a random webhook secret
6. Optionally installs a systemd service so the app auto-starts on boot

---

## 3. Configure your .env

```bash
nano ~/pi-message-assistant/.env
```

**Required — change these from defaults:**

| Setting | What to put |
|---|---|
| `USER_NAME` | Your first name (used in LLM prompts) |
| `TIMEZONE` | Your IANA timezone, e.g. `America/Los_Angeles` |
| `WEBHOOK_SECRET` | Auto-generated — copy this value, you'll need it for Shortcuts |

**Recommended — push notifications via ntfy.sh (free, no account needed):**
```
NTFY_TOPIC=robby-assistant-abc123   # pick something unique
```
Install the ntfy app on your iPhone, subscribe to this topic, and you'll get push notifications whenever a message is processed.

**Model selection (4GB Pi — use the faster 1B model):**
```
OLLAMA_MODEL=llama3.2:1b
```
Then run `ollama pull llama3.2:1b` on the Pi.

**Optional — iCloud sync (see Section 10):**
```
ICLOUD_EMAIL=your@icloud.com
ICLOUD_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
ICLOUD_SYNC=true
```

**Optional — email daily summaries:**
```
SMTP_USER=your@gmail.com
SMTP_PASSWORD=your-gmail-app-password
SUMMARY_TO_EMAIL=your@email.com
```

---

## 4. Set up iPhone Shortcuts for iMessage forwarding

See **`SHORTCUTS_SETUP.md`** for full details. The short version:

**Method A — iPhone Personal Automation (no Mac needed):**
1. Open Shortcuts → Automation → + → Personal Automation → Message
2. Set trigger: "When I receive a message from Anyone"
3. Add action: "Get Contents of URL"
   - URL: `http://<pi-ip>:8000/webhook/message`
   - Method: POST
   - Headers: `Authorization: Bearer <your-WEBHOOK_SECRET-from-.env>`
   - Body (JSON): `{"sender": "Sender Name shortcut variable", "content": "Message Content shortcut variable"}`
4. Disable "Ask Before Running"

**Method B — Mac bridge (more reliable):**
If you have a Mac that stays on, `SHORTCUTS_SETUP.md` includes a Python script that polls `~/Library/Messages/chat.db` every 30 seconds and forwards new messages automatically.

---

## 5. Start the app

**For development / testing (terminal session):**
```bash
# Install tmux if you don't have it
sudo apt-get install -y tmux

# Start a persistent session
tmux new -s assistant
cd ~/pi-message-assistant
./start.sh

# Detach with Ctrl+B, then D
# Reattach anytime with: tmux attach -t assistant
```

**For production / always-on (systemd — if you chose "yes" during install.sh):**
```bash
sudo systemctl start pi-assistant
sudo systemctl status pi-assistant    # check it's running
journalctl -u pi-assistant -f         # live log stream
```

The systemd service auto-starts on every boot. If you skipped it during install, run `bash install.sh` again and say yes when prompted.

**What you'll see in the terminal:**
```
Pi Message Assistant initializing...
  ✓ Database ready
  ✓ Scheduler started
╭─────────────────────────────────────────────╮
│ 🤖 Starting up                              │
│                                             │
│ Server      http://192.168.1.42:8000        │
│ Model       llama3.2:3b  ✓                 │
│ iCloud      disabled                        │
│ Notify      ntfy/robby-assistant-abc123     │
│ Summary     Daily at 08:00 America/LA       │
│ Log         ./assistant.log                 │
╰─────────────────────────────────────────────╯
```

---

## 6. Add the app to your iPhone home screen

1. Open **Safari** on your iPhone (must be Safari, not Chrome)
2. Navigate to `http://<pi-ip>:8000`
3. Tap the **Share** button (square with up arrow)
4. Scroll down and tap **"Add to Home Screen"**
5. Name it "Assistant" → tap **Add**

The app opens full-screen like a native app (no Safari chrome). It has dark/light mode, live updates via SSE, and tab navigation for Messages, Todos, Reminders, and Events.

---

## 7. Test everything with curl

Run this from your Mac or any device on the same network:

```bash
PI_IP="192.168.1.42"       # replace with your Pi's IP
SECRET="your-webhook-secret-from-env"

curl -X POST http://$PI_IP:8000/webhook/message \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $SECRET" \
  -d '{"sender": "Test", "content": "Remind me to call the dentist next Tuesday at 2pm. Also need to buy groceries and pick up dry cleaning by Thursday."}'
```

Expected response (immediate — does not wait for LLM):
```json
{"status": "received", "id": 1}
```

Within 30-60 seconds (LLM processing time), check:
- The web app — message appears with extracted todos
- `curl http://$PI_IP:8000/api/todos` — should list "Call the dentist", "Buy groceries", "Pick up dry cleaning"
- `curl http://$PI_IP:8000/api/reminders` — should list the dentist reminder with Tuesday's date
- Your ntfy app — should have received a push notification

**Check system health:**
```bash
curl http://$PI_IP:8000/health | python3 -m json.tool
```

Should show `"ollama": {"ok": true, ...}`.

---

## 8. View logs

```bash
# If running in tmux:
tail -f ~/pi-message-assistant/assistant.log

# If running via systemd:
journalctl -u pi-assistant -f

# Or just watch the log file either way:
tail -f ~/pi-message-assistant/assistant.log
```

---

## 9. Optional: Tailscale for remote access

Without Tailscale, the app only works on your home WiFi. With Tailscale, it works anywhere.

**On the Pi:**
```bash
curl -fsSL https://tailscale.com/install.sh | sh
sudo tailscale up
# Note your Pi's Tailscale IP: tailscale ip -4
```

**On your iPhone:** Install Tailscale from the App Store, sign in with the same account.

Now use your Pi's Tailscale IP (`100.x.x.x`) everywhere instead of the local IP — in the web app URL, in your iPhone Shortcut, etc. The connection is encrypted end-to-end with no port forwarding required.

---

## 10. Optional: iCloud CalDAV sync

This syncs extracted todos → Apple Reminders and calendar events → Apple Calendar.

1. Go to [appleid.apple.com](https://appleid.apple.com)
2. Sign In and Security → **App-Specific Passwords** → Generate
3. Name it "Pi Assistant", copy the password (`xxxx-xxxx-xxxx-xxxx`)
4. Edit `.env`:
   ```
   ICLOUD_EMAIL=your-apple-id@icloud.com
   ICLOUD_APP_PASSWORD=xxxx-xxxx-xxxx-xxxx
   ICLOUD_SYNC=true
   ```
5. Restart the assistant: `sudo systemctl restart pi-assistant`

Todos created from messages will appear in your Apple Reminders app within seconds. Calendar events appear in Apple Calendar.

---

## 11. The Hailo AI HAT 2 — what it does and doesn't do here

**What the AI HAT 2 IS:**
A 26 TOPS neural processing unit (NPU) in an M.2 form factor, plugged into your Pi 5's M.2 HAT+ slot. It's designed for real-time vision inference — object detection, face recognition, pose estimation — using Hailo's compiled HEF model format.

**What it does NOT do for this project (currently):**
- It does **not** accelerate Ollama or LLM inference. Ollama uses llama.cpp, which runs on the Pi's ARM Cortex-A76 CPU cores.
- The Hailo NPU cannot run arbitrary transformer architectures. Models must be compiled to Hailo's HEF format via their Dataflow Compiler, and LLM support is still experimental/limited.
- The `USE_HAILO=true` config flag exists as a placeholder for when this changes.

**What runs on CPU and how fast:**
| Model | Size | Speed on Pi 5 | Recommended for |
|---|---|---|---|
| `llama3.2:1b` | ~800MB | ~15 tok/s | 4GB Pi, fastest responses |
| `llama3.2:3b` | ~2GB | ~6 tok/s | 8GB Pi, best quality |
| `phi3:mini` | ~2.3GB | ~5 tok/s | 8GB Pi, strong reasoning |

For async message processing (not real-time chat), 6 tok/s is fine — a typical message extraction takes 10-20 seconds total.

**The HAT 2 stays useful for future additions:** if you add a camera to the Pi and want to build vision automations (e.g., "detect when mail arrives"), the Hailo NPU is excellent for that.

---

## Quick reference

```bash
# Start
./start.sh                                    # in tmux
sudo systemctl start pi-assistant             # systemd

# Stop
Ctrl+C                                        # tmux
sudo systemctl stop pi-assistant              # systemd

# Logs
tail -f assistant.log
journalctl -u pi-assistant -f

# Update model
ollama pull llama3.2:3b                       # re-pull latest version

# Restart after .env changes
sudo systemctl restart pi-assistant

# Check health
curl http://localhost:8000/health
```
