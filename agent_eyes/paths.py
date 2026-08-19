"""Where Agent Eyes writes. Never inside the agent's workspace."""
from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlparse


def home() -> Path:
    return Path(os.environ.get("AGENT_EYES_HOME", Path.home() / ".agent-eyes"))


def default_out() -> Path:
    return Path(os.environ.get("AGENT_EYES_OUT", home() / "captures"))


def slugify(value: str, fallback: str = "capture") -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "-", value).strip("-.")
    s = re.sub(r"-{2,}", "-", s)
    return (s[:80] or fallback).lower()


def slug_for_url(url: str) -> str:
    p = urlparse(url)
    host = (p.netloc or "").replace("www.", "")
    path = (p.path or "").strip("/")
    return slugify(f"{host}-{path}" if path else host, "capture")


def capture_dir(url: str, out: Path | None = None, name: str | None = None) -> Path:
    base = Path(out) if out else default_out()
    d = base / (slugify(name) if name else slug_for_url(url))
    for sub in ("screens", "components", "assets", "assets/icons", "assets/images",
                "assets/logos", "assets/fonts", "states"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d
