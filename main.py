#!/usr/bin/env python3
"""
Pi Message Assistant — main entry point.

Starts the FastAPI server with a rich terminal dashboard showing live status.
Designed to run 24/7 on a Raspberry Pi 5 with AI HAT 2.

Usage:
    python main.py
    # or for production:
    ./start.sh
"""
import asyncio
import logging
import signal
import socket
import sys
from datetime import datetime

import uvicorn
from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich import box

from config import settings
from database import init_db, get_stats
from llm import check_ollama
from scheduler import scheduler, setup_jobs

console = Console()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler("assistant.log"),
        logging.StreamHandler(sys.stdout),
    ],
)
# Quiet noisy libraries
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
logging.getLogger("apscheduler").setLevel(logging.WARNING)
logging.getLogger("caldav").setLevel(logging.WARNING)


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "unknown"


def print_banner():
    local_ip = get_local_ip()
    ollama_ok, ollama_msg = check_ollama()
    ollama_status = "[green]✓[/green]" if ollama_ok else "[red]✗[/red]"
    icloud_status = "[green]✓[/green]" if settings.icloud_sync else "[dim]disabled[/dim]"
    notif_parts = []
    if settings.email_enabled:
        notif_parts.append("email")
    if settings.ntfy_enabled:
        notif_parts.append(f"ntfy/{settings.ntfy_topic}")
    notif_status = ", ".join(notif_parts) or "[dim]none configured[/dim]"

    console.print(Panel.fit(
        f"""[bold cyan]Pi Message Assistant[/bold cyan]

[bold]Server[/bold]      http://{local_ip}:{settings.port}
[bold]Model[/bold]       {settings.ollama_model}  {ollama_status} {ollama_msg if not ollama_ok else ''}
[bold]iCloud[/bold]      {icloud_status}
[bold]Notify[/bold]      {notif_status}
[bold]Summary[/bold]     Daily at {settings.summary_hour:02d}:{settings.summary_minute:02d} {settings.timezone}
[bold]Log[/bold]         ./assistant.log

[dim]Open [bold]http://{local_ip}:{settings.port}[/bold] on your iPhone (same WiFi)
For remote access: install Tailscale on Pi + iPhone[/dim]

[dim]Ctrl+C to stop[/dim]""",
        title="[bold]🤖 Starting up[/bold]",
        border_style="cyan",
    ))

    if not ollama_ok:
        console.print(f"\n[bold yellow]⚠  Ollama not ready:[/bold yellow] {ollama_msg}")
        console.print("[dim]Messages will be queued and processed once Ollama is running.[/dim]\n")


async def start_server():
    config = uvicorn.Config(
        "api:app",
        host=settings.host,
        port=settings.port,
        log_level="warning",
        loop="asyncio",
    )
    server = uvicorn.Server(config)
    return server


async def run():
    console.print("\n[bold cyan]Pi Message Assistant[/bold cyan] [dim]initializing...[/dim]\n")

    # Init DB
    console.print("[dim]  Initializing database...[/dim]")
    await init_db()
    console.print("[green]  ✓ Database ready[/green]")

    # Setup scheduler
    console.print("[dim]  Starting scheduler...[/dim]")
    setup_jobs()
    scheduler.start()
    console.print("[green]  ✓ Scheduler started[/green]")

    # Print banner
    print_banner()

    # Start server
    server = await start_server()

    # Handle shutdown gracefully
    loop = asyncio.get_event_loop()
    stop_event = asyncio.Event()

    def _shutdown():
        console.print("\n[yellow]Shutting down...[/yellow]")
        stop_event.set()

    loop.add_signal_handler(signal.SIGINT, _shutdown)
    loop.add_signal_handler(signal.SIGTERM, _shutdown)

    server_task = asyncio.create_task(server.serve())
    await stop_event.wait()

    console.print("[dim]Stopping scheduler...[/dim]")
    scheduler.shutdown(wait=False)
    console.print("[dim]Stopping server...[/dim]")
    server.should_exit = True
    await server_task
    console.print("[green]Goodbye.[/green]")


if __name__ == "__main__":
    asyncio.run(run())
