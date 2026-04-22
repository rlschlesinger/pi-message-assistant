#!/usr/bin/env bash
# Pi Message Assistant — installer for Raspberry Pi 5 with AI HAT 2
# Run once after cloning: bash install.sh
set -e

echo ""
echo "╔══════════════════════════════════════════╗"
echo "║      Pi Message Assistant — Install      ║"
echo "╚══════════════════════════════════════════╝"
echo ""

# ── System packages ──────────────────────────────────────────────────────────
echo "→ Installing system packages..."
sudo apt-get update -qq
sudo apt-get install -y -qq python3-pip python3-venv curl git

# ── Ollama ───────────────────────────────────────────────────────────────────
if ! command -v ollama &>/dev/null; then
  echo "→ Installing Ollama..."
  curl -fsSL https://ollama.com/install.sh | sh
else
  echo "✓ Ollama already installed"
fi

# Start Ollama service
sudo systemctl enable ollama --now 2>/dev/null || ollama serve &>/dev/null &
sleep 2

# Pull the default model
MODEL="${OLLAMA_MODEL:-llama3.2:3b}"
echo "→ Pulling LLM model: $MODEL (this may take a few minutes)..."
ollama pull "$MODEL"

# ── Python venv ───────────────────────────────────────────────────────────────
echo "→ Creating Python virtual environment..."
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip -q
pip install -r requirements.txt -q
echo "✓ Dependencies installed"

# ── Environment file ──────────────────────────────────────────────────────────
if [ ! -f .env ]; then
  echo "→ Creating .env from template..."
  cp .env.example .env
  # Generate a random webhook secret
  SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))")
  sed -i "s/change-me-to-something-random/$SECRET/" .env
  echo "✓ .env created with random WEBHOOK_SECRET"
  echo ""
  echo "  ⚠  Edit .env to configure:"
  echo "     - Your iCloud credentials (optional)"
  echo "     - Email/ntfy notification settings"
  echo "     - Your name and timezone"
  echo ""
else
  echo "✓ .env already exists"
fi

# ── Hailo AI HAT 2 ────────────────────────────────────────────────────────────
echo ""
echo "→ Hailo AI HAT 2 setup:"
if python3 -c "import hailo_platform" &>/dev/null 2>&1; then
  echo "  ✓ hailo_platform detected — HAT is available"
  echo "  Note: LLM acceleration via Hailo requires compiling models with"
  echo "        the Hailo Dataflow Compiler. CPU inference is used by default."
  echo "        See: https://github.com/hailo-ai/hailo-rpi5-examples"
else
  echo "  ℹ  hailo_platform not found — using CPU inference (normal for first install)"
  echo "  To set up Hailo AI HAT 2: https://www.raspberrypi.com/documentation/accessories/ai-hat-plus.html"
fi

# ── Systemd service (optional) ────────────────────────────────────────────────
echo ""
read -p "→ Install as systemd service (auto-start on boot)? [y/N] " -n 1 -r
echo ""
if [[ $REPLY =~ ^[Yy]$ ]]; then
  WORKDIR="$(pwd)"
  cat > /tmp/pi-assistant.service <<EOF
[Unit]
Description=Pi Message Assistant
After=network.target ollama.service
Wants=ollama.service

[Service]
Type=simple
User=$USER
WorkingDirectory=$WORKDIR
ExecStart=$WORKDIR/.venv/bin/python main.py
Restart=always
RestartSec=5
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF
  sudo cp /tmp/pi-assistant.service /etc/systemd/system/pi-assistant.service
  sudo systemctl daemon-reload
  sudo systemctl enable pi-assistant
  echo "✓ Service installed. Start with: sudo systemctl start pi-assistant"
  echo "  View logs: journalctl -u pi-assistant -f"
fi

echo ""
echo "╔══════════════════════════════════════════╗"
echo "║           Installation complete!         ║"
echo "╚══════════════════════════════════════════╝"
echo ""
echo "Next steps:"
echo "  1. Edit .env with your settings"
echo "  2. Run: ./start.sh"
echo "  3. Open http://$(hostname -I | awk '{print $1}'):8000 on your iPhone"
echo "  4. Set up iPhone Shortcuts (see SHORTCUTS_SETUP.md)"
echo ""
