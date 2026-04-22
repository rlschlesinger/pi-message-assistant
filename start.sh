#!/usr/bin/env bash
# Start Pi Message Assistant
# Recommended: run inside tmux or screen for persistent 24/7 operation
#   tmux new -s assistant
#   ./start.sh
set -e

cd "$(dirname "$0")"

# Activate virtualenv
if [ -f .venv/bin/activate ]; then
  source .venv/bin/activate
else
  echo "ERROR: Virtual environment not found. Run: bash install.sh"
  exit 1
fi

# Check .env
if [ ! -f .env ]; then
  echo "ERROR: .env not found. Copy .env.example to .env and configure it."
  exit 1
fi

# Ensure Ollama is running
if ! pgrep -x ollama >/dev/null 2>&1; then
  echo "→ Starting Ollama..."
  ollama serve &>/dev/null &
  sleep 3
fi

# Launch
exec python main.py
