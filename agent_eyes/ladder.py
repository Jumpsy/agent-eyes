"""The access ladder — Agent Eyes does not dead-end.

When a rung fails, we climb, we do not refuse. The rungs are ordered so that
every escalation uses access the user already has: their own stealth-capable
browser, their own logged-in profile, their own running browser, their own
hands, their own screen. Nothing here defeats a protection — a human clears
any human gate, and we resume around them.

Every attempt is recorded, so the agent can tell the user exactly how it saw
what it saw, and what the cheaper path would need to work next time.
"""
from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from agent_eyes import paths

# Signals that we technically loaded *a* page but not *the* page.
BLOCK_MARKERS = (
    "just a moment", "attention required", "checking your browser",
    "verify you are human", "are you a robot", "unusual traffic",
    "access denied", "403 forbidden", "captcha", "cf-challenge",
    "enable javascript and cookies", "request blocked", "rate limited",
    "ddos protection", "security check", "press and hold",
)
AUTH_MARKERS = (
    "sign in", "log in", "login required", "create an account",
    "members only", "subscribe to continue", "you must be logged in",
)


def profile_dir() -> Path:
    """A persistent browser profile that belongs to Agent Eyes.

    Deliberately NOT the user's live Chrome profile: that one is locked while
    Chrome runs, and borrowing it wholesale is a bigger claim on someone's
    session than this tool should make. The user logs into this one once, on
    the hybrid rung, and every later run inherits it.
    """
    d = paths.home() / "browser-profile"
    d.mkdir(parents=True, exist_ok=True)
    return d


@dataclass
class Attempt:
    rung: str
    ok: bool
    detail: str = ""
    seconds: float = 0.0

    def as_dict(self) -> dict:
        return {"rung": self.rung, "ok": self.ok, "detail": self.detail,
                "seconds": round(self.seconds, 2)}


@dataclass
class Rung:
    name: str
    description: str = ""
    kwargs: dict = field(default_factory=dict)
    needs_human: bool = False
    needs_display: bool = False


def rungs(*, headed: bool = False, allow_hybrid: bool = True,
          cdp_url: str | None = None) -> list[Rung]:
    """Ordered escalation path, cheapest and most autonomous first."""
    ladder = [
        Rung(
            name="stealth",
            description="Headless stealth browser with a real fingerprint",
            kwargs={"headless": True, "solve_cloudflare": False},
        ),
        Rung(
            name="stealth+cloudflare",
            description="Stealth browser, waiting out interstitial challenges",
            kwargs={"headless": True, "solve_cloudflare": True, "timeout": 60000},
        ),
        Rung(
            name="real-chrome",
            description="Your actual Chrome build rather than bundled Chromium",
            kwargs={"headless": True, "real_chrome": True, "solve_cloudflare": True},
        ),
        Rung(
            name="agent-profile",
            description="Persistent Agent Eyes profile — reuses logins you granted before",
            kwargs={"headless": True, "real_chrome": True, "solve_cloudflare": True,
                    "user_data_dir": str(profile_dir())},
        ),
    ]
    if cdp_url:
        ladder.append(Rung(
            name="attach",
            description="Attach to the browser you already have open",
            kwargs={"cdp_url": cdp_url},
        ))
    if allow_hybrid:
        ladder.append(Rung(
            name="hybrid",
            description="Visible window — you clear the gate, Agent Eyes captures the rest",
            kwargs={"headless": False, "real_chrome": True, "solve_cloudflare": True,
                    "user_data_dir": str(profile_dir()), "timeout": 300000},
            needs_human=True, needs_display=True,
        ))
    if headed:
        for r in ladder:
            r.kwargs["headless"] = False
    return ladder


def looks_blocked(extracted: dict, html: str = "") -> str | None:
    """Verify we got the real page. Agent Reach's core bug is trusting a
    successful exit code; a challenge page exits 200 all day long."""
    if not extracted:
        return "no extraction returned"
    title = (extracted.get("title") or "").lower()
    body = (html or "").lower()[:6000]
    haystack = f"{title} {body}"
    for marker in BLOCK_MARKERS:
        if marker in haystack:
            return f"block marker: {marker!r}"
    page = extracted.get("page") or {}
    if page.get("visibleElements", 0) < 12:
        return f"page nearly empty ({page.get('visibleElements', 0)} visible elements)"
    design = extracted.get("design") or {}
    if not (design.get("colors") or {}).get("all"):
        return "no colors resolved — page likely did not render"
    return None


def needs_login(extracted: dict) -> bool:
    title = (extracted.get("title") or "").lower()
    return any(m in title for m in AUTH_MARKERS)


def can_show_window() -> bool:
    if sys.platform == "darwin":
        return True
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def interactive() -> bool:
    return sys.stdin.isatty() and sys.stdout.isatty()


class Handoff(Exception):
    """Raised when the only remaining path needs the human.

    This is not a failure and must never be reported as one. It carries the
    exact, minimal thing to ask for.
    """

    def __init__(self, url: str, reason: str, attempts: list[Attempt],
                 suggestion: str, out_dir: Path | None = None):
        self.url = url
        self.reason = reason
        self.attempts = attempts
        self.suggestion = suggestion
        self.out_dir = out_dir
        super().__init__(suggestion)

    def as_dict(self) -> dict:
        return {
            "status": "needs_you",
            "url": self.url,
            "reason": self.reason,
            "what_to_do": self.suggestion,
            "attempts": [a.as_dict() for a in self.attempts],
            "resume": f"agent-eyes see {self.url} --hybrid",
        }
