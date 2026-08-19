"""Drive the ladder, verify what came back, write something an agent can use."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Callable

from agent_eyes import ladder as L, safety
from agent_eyes import paths
from agent_eyes.capture.web import CapturePlan, build_page_action

SCHEMA_VERSION = 1


def _fetch(url: str, page_action: Callable, kwargs: dict, plan: CapturePlan):
    from scrapling.fetchers import StealthyFetcher

    base = {
        "headless": True,
        "network_idle": True,
        "block_ads": True,
        "timeout": 45000,
        "wait": 500,
        "google_search": False,
    }
    base.update(kwargs)
    base["page_action"] = page_action
    return StealthyFetcher.fetch(url, **base)


def see(url: str, *, plan: CapturePlan | None = None, out: Path | None = None,
        name: str | None = None, headed: bool = False, allow_hybrid: bool = True,
        cdp_url: str | None = None, on_event: Callable[[str, str], None] | None = None) -> dict:
    """Look at a URL. Climbs the ladder until it genuinely sees the page."""
    plan = plan or CapturePlan()
    out_dir = paths.capture_dir(url, out=out, name=name)
    emit = on_event or (lambda kind, msg: None)

    attempts: list[L.Attempt] = []
    last_block_reason = "unknown"

    for rung in L.rungs(headed=headed, allow_hybrid=allow_hybrid, cdp_url=cdp_url):
        if rung.needs_human:
            if not (L.can_show_window() and L.interactive()):
                raise L.Handoff(
                    url=url,
                    reason=last_block_reason,
                    attempts=attempts,
                    suggestion=(
                        "Every automatic path was refused by this site. It needs a human "
                        "for one step. Ask the user to run `agent-eyes see "
                        f"{url} --hybrid` in their own terminal: a Chrome window opens, "
                        "they sign in or clear the challenge once, press Enter, and Agent "
                        "Eyes captures everything and saves the session for next time."
                    ),
                    out_dir=out_dir,
                )
            emit("hybrid", rung.description)
            print(
                "\n  A window is opening. Sign in or clear the challenge, then come back\n"
                "  here and press Enter. Agent Eyes takes it from there, and remembers\n"
                "  the session so this is a one-time thing.\n"
            )

        started = time.time()
        result: dict[str, Any] = {}
        action = build_page_action(out_dir, plan, result)

        if rung.needs_human:
            inner = action

            def action(page, _inner=inner):          # type: ignore[misc]
                try:
                    input("  Press Enter once the page is ready... ")
                except EOFError:
                    pass
                return _inner(page)

        emit("rung", f"{rung.name}: {rung.description}")
        try:
            response = _fetch(url, action, rung.kwargs, plan)
        except Exception as exc:
            attempts.append(L.Attempt(rung.name, False, f"{type(exc).__name__}: {exc}"[:220],
                                      time.time() - started))
            emit("rung-failed", f"{rung.name}: {type(exc).__name__}")
            continue

        extracted = result.get("extracted") or {}
        html = ""
        try:
            html = getattr(response, "html_content", "") or str(getattr(response, "body", "") or "")
        except Exception:
            html = ""

        blocked = L.looks_blocked(extracted, html)
        if blocked:
            last_block_reason = blocked
            attempts.append(L.Attempt(rung.name, False, blocked, time.time() - started))
            emit("rung-blocked", f"{rung.name}: {blocked}")
            continue

        attempts.append(L.Attempt(rung.name, True, "saw the page", time.time() - started))
        emit("rung-ok", rung.name)
        manifest = write_output(url, out_dir, result, rung, attempts, plan, response)
        return manifest

    raise L.Handoff(
        url=url,
        reason=last_block_reason,
        attempts=attempts,
        suggestion=(
            "No path reached the real page. Two things that work: run "
            f"`agent-eyes see {url} --hybrid` to clear it by hand once, or, if it is "
            "already open on screen, `agent-eyes screen --window` to capture it from "
            "your display instead."
        ),
        out_dir=out_dir,
    )


def _dominant(entries: list[dict], limit: int) -> list[str]:
    """The steps a design actually leans on, in ascending order.

    Taking the first N ascending just lists 1px, 2px, 3px... — every hairline
    border on the page. Rank by how often each step is used, keep the winners,
    then put them back in order so the rhythm reads as a scale.
    """
    top = sorted(entries, key=lambda e: -e.get("count", 0))[:limit]
    return [e["value"] for e in sorted(top, key=lambda e: float(str(e["value"]).rstrip("pxremt") or 0))]


def write_output(url: str, out_dir: Path, result: dict, rung, attempts: list,
                 plan: CapturePlan, response=None) -> dict:
    extracted = result.get("extracted") or {}
    design = extracted.get("design") or {}

    (out_dir / "design.json").write_text(
        json.dumps(design, indent=2, ensure_ascii=False), encoding="utf-8")
    (out_dir / "page.json").write_text(
        json.dumps(extracted, indent=2, ensure_ascii=False), encoding="utf-8")

    screens = result.get("screens", [])
    components = result.get("components", [])
    states = result.get("states", [])
    assets = result.get("assets", {}) or {}

    def best(pred) -> list[str]:
        """Point the agent at what it can actually open.

        A raw full-page PNG can be 2880x21796 — too big for most image readers
        to take in. When a downscaled/sliced variant exists, name that instead.
        """
        for s in screens:
            if pred(s) and "error" not in s:
                return list(s.get("readable") or [s["file"]])
        return []

    look_at: list[str] = []
    for pick in (
        lambda s: s["breakpoint"] == "desktop" and s["theme"] == "light" and s["full_page"],
        lambda s: s["breakpoint"] == "mobile" and s["theme"] == "light" and s["full_page"],
        lambda s: s["theme"] == "dark" and s["full_page"],
    ):
        look_at += best(pick)
    look_at += [c["file"] for c in components[:6]]

    colors = (design.get("colors") or {}).get("all", [])
    families = (design.get("typography") or {}).get("families", [])

    # Anything pulled off the internet gets looked at before it is handed over.
    assets_dir = out_dir / "assets"
    checked = safety.scan_dir(assets_dir) if assets_dir.exists() else {"checked": 0, "risk": "ok",
                                                                       "danger": [], "caution": []}

    manifest = {
        "schema": SCHEMA_VERSION,
        "tool": "agent-eyes",
        "status": "ok",
        "url": url,
        "title": extracted.get("title"),
        "captured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "directory": str(out_dir),

        "how_i_saw_this": {
            "rung": rung.name,
            "means": rung.description,
            "attempts": [a.as_dict() for a in attempts],
        },

        "read_this_first": {
            "look_at": look_at,
            "design_tokens": "design.json",
            "raw_extraction": "page.json",
            "note": ("The files in look_at are images. Open them with your "
                     "file-reading tool to actually see this page — do not reason "
                     "about the design from JSON alone. Full-page shots ending "
                     "-readable*.jpg are downscaled/sliced copies of the huge "
                     "originals; the originals sit beside them in screens/."),
        },

        "summary": {
            "top_colors": [c["value"] for c in colors[:8]],
            "fonts": [f["value"].split(",")[0].strip('"\' ') for f in families[:4]],
            "type_sizes": [s["value"] for s in (design.get("typography") or {}).get("sizes", [])],
            "spacing_scale": _dominant(design.get("spacing", []), 12),
            "font_faces": len((design.get("typography") or {}).get("fontFaces", [])),
            "radii": [r["value"] for r in design.get("radii", [])][:6],
            "breakpoints": [b["query"] for b in design.get("breakpoints", [])][:8],
            "declared_tokens": len(design.get("customProperties", {})),
        },

        "counts": {
            "screens": len([s for s in screens if "error" not in s]),
            "components": len(components),
            "states": len(states),
            "images": len(assets.get("images", [])),
            "icons": len(assets.get("icons", [])) + len(assets.get("inline_svgs", [])),
            "logos": len(assets.get("logos", [])),
            "fonts": len(assets.get("fonts", [])),
        },

        "downloaded_files_checked": {
            "files_checked": checked.get("checked", 0),
            "risk": checked.get("risk", "ok"),
            "dangerous": checked.get("danger", []),
            "worth_a_look": checked.get("caution", []),
            "means": ("Every downloaded asset was inspected: real type vs claimed type, "
                      "executable content, script-bearing SVG, archive traversal. Anything "
                      "dangerous was renamed .quarantined and stripped of execute permission."),
        },

        "screens": screens,
        "components": components,
        "states": states,
        "assets": assets,
        "plan": plan.__dict__,
        "diagnostics": extracted.get("diagnostics", {}),
        "elapsed_s": result.get("elapsed_s"),
    }

    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest
