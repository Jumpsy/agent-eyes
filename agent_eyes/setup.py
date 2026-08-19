"""Permissions, walked through — not recited.

The usual advice is a paragraph: "go to System Settings, then Privacy &
Security, then Screen Recording, find your terminal, tick it, restart." That
paragraph is where most installs die.

So this does not give directions. It opens the exact settings pane, names the
one row to tick, waits, and then *proves* the permission took by using it for
real — a screenshot that actually captures, a cursor that actually moves. If it
did not take, it says so and stays on that pane. Only when a permission works
does it move to the next one.
"""
from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from agent_eyes.capture import screen

PANE = "x-apple.systempreferences:com.apple.preference.security?"

TERMINAL_NAMES = {
    "Apple_Terminal": "Terminal",
    "iTerm.app": "iTerm",
    "vscode": "Visual Studio Code (or Code Helper)",
    "ghostty": "Ghostty",
    "WarpTerminal": "Warp",
    "Hyper": "Hyper",
    "WezTerm": "WezTerm",
    "Alacritty": "Alacritty",
    "kitty": "kitty",
}


def host_app() -> str:
    """Which app the user has to tick. Naming it removes the only real guesswork."""
    tp = os.environ.get("TERM_PROGRAM", "")
    if tp in TERMINAL_NAMES:
        return TERMINAL_NAMES[tp]
    if tp:
        return tp.replace("_", " ")
    return "your terminal app"


def open_pane(anchor: str) -> bool:
    try:
        subprocess.run(["open", PANE + anchor], capture_output=True, timeout=15)
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ the tests
# Each one uses the capability for real. A permission that is ticked in the UI
# but not yet live for this process is the single most common failure here, and
# only using it will tell you.

def test_screen_recording() -> tuple[bool, str]:
    if not screen.have("screencapture"):
        return False, "screencapture is missing — this path is macOS only"
    tmp = Path("/tmp") / f"agent-eyes-permcheck-{int(time.time())}.png"
    try:
        p = subprocess.run(["screencapture", "-x", str(tmp)],
                           capture_output=True, text=True, timeout=30)
        if p.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 1000:
            return False, (p.stderr or "").strip()[:160] or "capture produced nothing"
        return True, "took a real screenshot"
    except Exception as e:
        return False, str(e)[:160]
    finally:
        tmp.unlink(missing_ok=True)


@dataclass
class Step:
    key: str
    title: str
    anchor: str
    why: str
    action: str
    test: object
    optional: bool = False

    def check(self) -> tuple[bool, str]:
        return self.test()


def steps() -> list[Step]:
    app = host_app()
    return [
        Step(
            key="screen_recording",
            title="Screen Recording",
            anchor="Privacy_ScreenCapture",
            why="lets Agent Eyes see anything on screen — native apps, Figma, "
                "a PDF, a site no headless browser can reach",
            action=f"In the list that just opened, switch ON the row for “{app}”.",
            test=test_screen_recording,
        ),
        # There is no second step. Agent Eyes asks for Screen Recording and
        # nothing else, because it cannot send input at all — acting on what it
        # sees is Spooky Action's job, and that tool asks for Accessibility
        # itself. Nobody should grant a permission to a tool that will not use
        # it.
    ]


def status() -> dict:
    """What is granted right now, without touching anything."""
    out = []
    for s in steps():
        ok, detail = s.check()
        out.append({"key": s.key, "title": s.title, "granted": ok, "detail": detail,
                    "why": s.why, "optional": s.optional})
    return {"app": host_app(),
            "all_granted": all(x["granted"] for x in out if not x["optional"]),
            "permissions": out}


def restart_hint(app: str) -> str:
    return (f"macOS only applies this to programs started *after* you tick it. "
            f"Quit {app} completely (⌘Q, not just the window) and open it again, "
            f"then run `agent-eyes setup` — it will pick up where it left off.")
