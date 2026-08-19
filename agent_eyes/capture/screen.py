"""Screen vision — the rung below the browser.

Some things have no URL: native apps, Figma, a desktop game, a PDF viewer, a
site that will never let a headless browser in. If it is on screen, it is
capturable. On macOS this needs Screen Recording permission, and input control
needs Accessibility permission — both granted to the terminal, by the user,
once.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from functools import lru_cache
from pathlib import Path

from agent_eyes import paths


class ScreenError(RuntimeError):
    pass


def _run(cmd: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def have(tool: str) -> bool:
    return shutil.which(tool) is not None


def shots_dir(name: str | None = None) -> Path:
    d = paths.default_out() / (paths.slugify(name) if name else "screen")
    d.mkdir(parents=True, exist_ok=True)
    return d


def capture(dest: Path | None = None, *, region: str | None = None,
            display: int | None = None, window: bool = False,
            cursor: bool = True, delay: int = 0, name: str | None = None) -> dict:
    """Photograph the screen, a display, a region, or a window you pick."""
    if not have("screencapture"):
        raise ScreenError("screencapture not found — this path is macOS only for now")

    out = Path(dest) if dest else shots_dir(name) / f"screen-{int(time.time())}.png"
    out.parent.mkdir(parents=True, exist_ok=True)

    cmd = ["screencapture", "-x"]          # -x = silent
    if cursor:
        cmd.append("-C")
    if delay:
        cmd += ["-T", str(delay)]
    mode = "fullscreen"
    if window:
        cmd.append("-w")                   # user clicks the window — hybrid by design
        mode = "window (you pick)"
    elif region:
        cmd += ["-R", region]
        mode = f"region {region}"
    elif display is not None:
        cmd += ["-D", str(display)]
        mode = f"display {display}"
    cmd.append(str(out))

    proc = _run(cmd, timeout=180)
    if proc.returncode != 0 or not out.exists():
        raise ScreenError(
            f"screencapture failed ({proc.returncode}): {proc.stderr.strip() or 'no output'}. "
            "Most often this is Screen Recording permission: System Settings → Privacy & "
            "Security → Screen Recording, enable your terminal, restart it."
        )
    return {"file": str(out), "mode": mode, "bytes": out.stat().st_size,
            "dimensions": dimensions(out)}


def dimensions(path: Path) -> dict | None:
    if have("magick"):
        p = _run(["magick", "identify", "-format", "%w %h", str(path)])
        if p.returncode == 0 and p.stdout.strip():
            w, h = p.stdout.split()[:2]
            return {"w": int(w), "h": int(h)}
    try:
        from PIL import Image
        with Image.open(path) as im:
            return {"w": im.width, "h": im.height}
    except Exception:
        return None


# ImageMagick resolves font *names* through fontconfig, which a stock Homebrew
# build on macOS often has nothing to give it — so `-font Helvetica` fails with
# "unable to read font ''" and takes the whole overlay down with it. Absolute
# paths always work, so look for a real file and skip the labels if there is
# genuinely none. Lines without numbers still beat an exception.
_FONT_CANDIDATES = (
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Verdana.ttf",
    "/System/Library/Fonts/SFNSMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
)


@lru_cache(maxsize=1)
def _draw_font() -> str | None:
    for path in _FONT_CANDIDATES:
        if Path(path).exists():
            return path
    return None


def grid(src: Path, dest: Path | None = None, step: int = 100) -> dict:
    """Overlay a labelled coordinate grid.

    An agent looking at a bare screenshot has to guess pixel coordinates before
    it can click anything. With the grid it can read them off. This is the
    difference between 'I think the button is around there' and a click that
    lands.
    """
    if not have("magick"):
        raise ScreenError("ImageMagick (magick) not found — install with `brew install imagemagick`")
    src = Path(src)
    dest = Path(dest) if dest else src.with_name(src.stem + "-grid.png")
    dims = dimensions(src) or {}
    w, h = dims.get("w", 0), dims.get("h", 0)
    if not w or not h:
        raise ScreenError(f"could not read dimensions of {src}")

    draw: list[str] = []
    for x in range(step, w, step):
        heavy = x % (step * 5) == 0
        draw.append(f"stroke {'#ff0080' if heavy else '#00d0ff'} "
                    f"stroke-opacity {0.85 if heavy else 0.35} "
                    f"stroke-width {2 if heavy else 1} line {x},0 {x},{h}")
    for y in range(step, h, step):
        heavy = y % (step * 5) == 0
        draw.append(f"stroke {'#ff0080' if heavy else '#00d0ff'} "
                    f"stroke-opacity {0.85 if heavy else 0.35} "
                    f"stroke-width {2 if heavy else 1} line 0,{y} {w},{y}")

    cmd = ["magick", str(src), "-fill", "none", "-draw", " ".join(draw)]
    font = _draw_font()
    if font:
        labels: list[str] = ["stroke none", "fill #ff0080"]
        for x in range(step * 5, w, step * 5):
            for y in range(step * 5, h, step * 5):
                labels.append(f"text {x + 4},{y + 16} '{x},{y}'")
        cmd += ["-font", font, "-pointsize", "13", "-draw", " ".join(labels)]
    cmd += [str(dest)]

    p = _run(cmd, timeout=120)
    if p.returncode != 0:
        raise ScreenError(f"grid overlay failed: {p.stderr.strip()[:300]}")
    out = {"file": str(dest), "source": str(src), "step": step,
           "dimensions": {"w": w, "h": h},
           "note": "Grid labels are absolute screen coordinates — usable directly with `spooky real click X,Y` if it is installed."}
    if not font:
        out["note"] = ("Lines only — no usable font was found for the labels, so read "
                       "coordinates off the heavy lines every " + str(step * 5) + "px. "
                       "`brew install imagemagick --with-fontconfig` or install any TTF to get numbers.")
    return out


# Agent Eyes does not send input. There is no click(), no type(), no key() —
# not because they are hard, but because a tool that only looks should not be
# asking anyone for Accessibility. Acting on what it sees is Spooky Action's
# job: github.com/Jumpsy/spooky-action


def capabilities() -> dict:
    """Honest report of what this machine can do — and how to fix what it can't."""
    caps = {
        "screencapture": have("screencapture"),
        "imagemagick": have("magick"),
        "ffmpeg": have("ffmpeg"),
        "clamav": have("clamscan"),
    }
    fixes = {
        "imagemagick": "brew install imagemagick — enables grid overlays and crops",
        "ffmpeg": "brew install ffmpeg — enables screen recording",
        "clamav": "brew install clamav — adds a virus scanner to the download checks "
                  "(the structural checks run either way)",
    }
    caps["missing_fixes"] = {k: v for k, v in fixes.items() if not caps.get(k)}
    return caps


# ---------------------------------------------------------------- recording

SCREEN_DEV_RE = re.compile(r"\[(\d+)\]\s+Capture screen (\d+)")
FRAME_WIDTH = 1400


def screen_devices() -> list[dict]:
    """Map each display to its avfoundation input index.

    The indices are not stable across machines — a Mac with an iPhone paired
    over Continuity Camera pushes the screens to 2 and 3. Hard-coding `1:` is
    how screen recorders end up filming somebody's webcam.
    """
    if not have("ffmpeg"):
        raise ScreenError("ffmpeg not found — install with `brew install ffmpeg`")
    p = _run(["ffmpeg", "-f", "avfoundation", "-list_devices", "true", "-i", ""], timeout=30)
    found = SCREEN_DEV_RE.findall(p.stderr or "")
    return [{"display": int(disp), "device": dev} for dev, disp in found]


def _duration(path: Path) -> float | None:
    if not have("ffprobe"):
        return None
    p = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
              "-of", "csv=p=0", str(path)])
    try:
        return float(p.stdout.strip())
    except ValueError:
        return None


def frames(video: Path, count: int = 6, dest: Path | None = None,
           width: int = FRAME_WIDTH) -> dict:
    """Pull evenly-spaced stills out of a video.

    An agent cannot watch an .mp4 — handing it one is the same as handing it
    nothing. Frames are the part it can actually read, so every recording ships
    with them and any video that arrives through `get` can be opened the same
    way.
    """
    video = Path(video)
    if not video.exists():
        raise ScreenError(f"no such video: {video}")
    if not have("ffmpeg"):
        raise ScreenError("ffmpeg not found — install with `brew install ffmpeg`")

    out = Path(dest) if dest else video.parent / f"{video.stem}-frames"
    out.mkdir(parents=True, exist_ok=True)

    dur = _duration(video)
    count = max(1, count)
    if dur and dur > 0:
        # Inset from both ends: the first and last frames of a screen recording
        # are usually the moment before anything happened and the moment after
        # it stopped.
        span = dur * 0.94
        stamps = [dur * 0.03 + span * i / max(1, count - 1) for i in range(count)] \
            if count > 1 else [dur / 2]
    else:
        stamps = [i for i in range(count)]

    made: list[dict] = []
    for i, t in enumerate(stamps, 1):
        f = out / f"frame-{i:02d}.jpg"
        p = _run(["ffmpeg", "-y", "-ss", f"{t:.2f}", "-i", str(video),
                  "-frames:v", "1", "-vf", f"scale='min({width},iw)':-2",
                  "-q:v", "3", str(f)], timeout=60)
        if p.returncode == 0 and f.exists():
            made.append({"file": str(f), "at": round(t, 2)})

    if not made:
        raise ScreenError(f"could not extract any frame from {video.name} — "
                          "it may be truncated or not a video at all")
    return {"video": str(video), "duration": dur, "frames": made,
            "dir": str(out),
            "note": "Read the frames, not the video — they are what you can see."}


def record(seconds: int = 10, *, display: int = 0, fps: int = 10,
           name: str | None = None, still_count: int = 6,
           region: str | None = None, dest: Path | None = None) -> dict:
    """Film the screen for a fixed number of seconds, then break it into stills.

    This is the rung for things a screenshot cannot hold: an animation, a
    hover transition, a loading sequence, a native app you are being walked
    through. The .mp4 is kept for the user; the frames are for the agent.
    """
    if not have("ffmpeg"):
        raise ScreenError("ffmpeg not found — install with `brew install ffmpeg`. "
                          "Until then `agent-eyes shot` still works for stills.")
    devices = screen_devices()
    if not devices:
        raise ScreenError(
            "ffmpeg sees no screen devices. On macOS this is Screen Recording "
            "permission: System Settings → Privacy & Security → Screen Recording, "
            "enable your terminal, restart it."
        )
    match = next((d for d in devices if d["display"] == display), devices[0])

    out = Path(dest) if dest else shots_dir(name) / f"record-{int(time.time())}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)

    cmd = ["ffmpeg", "-y", "-f", "avfoundation", "-capture_cursor", "1",
           "-framerate", str(fps), "-i", f"{match['device']}:",
           "-t", str(seconds), "-an"]
    if region:
        try:
            x, y, w, h = (int(v) for v in region.replace(",", " ").split())
        except ValueError:
            raise ScreenError(f"region should be 'x,y,w,h' — got {region!r}")
        cmd += ["-vf", f"crop={w}:{h}:{x}:{y}"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(out)]

    proc = _run(cmd, timeout=seconds + 90)
    if proc.returncode != 0 or not out.exists() or out.stat().st_size == 0:
        tail = (proc.stderr or "").strip().splitlines()[-4:]
        raise ScreenError(
            f"recording failed: {' / '.join(tail) or 'no output'}. If this is a "
            "permission error, grant Screen Recording to your terminal and restart it."
        )

    info = {"file": str(out), "seconds": seconds, "fps": fps,
            "display": match["display"], "device": match["device"],
            "bytes": out.stat().st_size}
    try:
        info["stills"] = frames(out, still_count)
    except ScreenError as e:
        info["stills_error"] = str(e)
    return info
