"""Web vision — turn any URL into something an agent can actually look at.

Everything here is best-effort by design: one failing sub-capture degrades that
piece and never the run. What did and did not work is recorded in the manifest
so the agent knows exactly what it is looking at.
"""
from __future__ import annotations

import base64
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urljoin

from agent_eyes import paths

EXTRACT_JS = (Path(__file__).parent / "extract.js").read_text(encoding="utf-8")

BREAKPOINTS = {
    "mobile": (390, 844),
    "tablet": (834, 1112),
    "desktop": (1440, 900),
    "wide": (1920, 1080),
}

MAX_ASSET_BYTES = 8 * 1024 * 1024
MAX_ASSETS_PER_KIND = 40
MAX_STYLESHEETS = 60
FONT_EXT_RE = re.compile(r"\.(woff2?|ttf|otf|eot)(\?|$)", re.I)


@dataclass
class CapturePlan:
    """What to look at. The guidance layer turns intent into one of these."""
    breakpoints: list[str] = field(default_factory=lambda: ["desktop", "mobile"])
    themes: list[str] = field(default_factory=lambda: ["light"])
    components: bool = True
    assets: bool = True
    states: bool = False
    full_page: bool = True
    max_components: int = 24
    settle_ms: int = 1200
    scroll_page: bool = True

    @classmethod
    def for_intent(cls, intent: str) -> "CapturePlan":
        i = (intent or "").lower()
        if i in ("quick", "peek", "fast"):
            return cls(breakpoints=["desktop"], components=False, assets=False, scroll_page=False)
        if i in ("clone", "rebuild", "replicate"):
            return cls(breakpoints=["desktop", "tablet", "mobile"], themes=["light", "dark"],
                       states=True, max_components=48)
        if i in ("brand", "identity", "assets"):
            return cls(breakpoints=["desktop"], components=False, assets=True)
        if i in ("design", "tokens", "system"):
            return cls(breakpoints=["desktop", "mobile"], themes=["light", "dark"])
        if i in ("responsive", "breakpoints"):
            return cls(breakpoints=["mobile", "tablet", "desktop", "wide"], components=False)
        if i in ("full", "deep", "everything"):
            return cls(breakpoints=list(BREAKPOINTS), themes=["light", "dark"],
                       states=True, max_components=64)
        return cls()


def _safe(fn: Callable, *a, default=None, **kw):
    try:
        return fn(*a, **kw)
    except Exception:
        return default


def _settle(page, plan: CapturePlan) -> None:
    """Give lazy content a chance to exist before we photograph it."""
    _safe(page.wait_for_load_state, "networkidle", timeout=8000)
    if plan.scroll_page:
        _safe(page.evaluate, """async () => {
            const step = window.innerHeight * 0.85;
            const max = document.documentElement.scrollHeight;
            for (let y = 0; y < max; y += step) {
                window.scrollTo(0, y);
                await new Promise(r => setTimeout(r, 90));
            }
            window.scrollTo(0, 0);
            await new Promise(r => setTimeout(r, 250));
        }""")
    page.wait_for_timeout(plan.settle_ms)


READABLE_WIDTH = 1400
SLICE_HEIGHT = 4000
SLICE_OVERLAP = 200


def _readable_variants(path: Path) -> list[str]:
    """Make a full-page shot something a model can actually look at.

    A full-page capture of a long marketing site comes out around 2880x21796.
    Downscaling to a sane width and slicing the tall ones into overlapping
    panels is the difference between a file an agent can read and one it can
    only cite. The original stays on disk untouched.
    """
    try:
        from PIL import Image
    except Exception:
        return []
    try:
        with Image.open(path) as im:
            im = im.convert("RGB")
            if im.width > READABLE_WIDTH:
                h = round(im.height * READABLE_WIDTH / im.width)
                im = im.resize((READABLE_WIDTH, h), Image.LANCZOS)
            if im.height <= SLICE_HEIGHT:
                dest = path.with_name(f"{path.stem}-readable.jpg")
                im.save(dest, "JPEG", quality=82, optimize=True)
                return [dest.name]

            made: list[str] = []
            step = SLICE_HEIGHT - SLICE_OVERLAP
            for n, top in enumerate(range(0, im.height, step), start=1):
                if top >= im.height:
                    break
                box = (0, top, im.width, min(top + SLICE_HEIGHT, im.height))
                dest = path.with_name(f"{path.stem}-readable-{n:02d}.jpg")
                im.crop(box).save(dest, "JPEG", quality=82, optimize=True)
                made.append(dest.name)
                if box[3] >= im.height:
                    break
            return made
    except Exception:
        return []


def _shoot(page, path: Path, full: bool) -> dict | None:
    try:
        page.screenshot(path=str(path), full_page=full, animations="disabled")
        info = {"file": path.name, "full_page": full, "bytes": path.stat().st_size}
        if full:
            readable = _readable_variants(path)
            if readable:
                info["readable"] = [f"screens/{n}" for n in readable]
        return info
    except Exception as exc:
        return {"file": path.name, "error": str(exc)[:200]}


def _crop_components(page, out: Path, anatomy: list[dict], limit: int) -> list[dict]:
    """Screenshot individual UI parts, so the agent can look at a button."""
    shots: list[dict] = []
    for item in anatomy[:limit]:
        marker = item.get("marker")
        if not marker:
            continue
        name = f"{item['kind']}-{item['index']}.png"
        dest = out / "components" / name
        try:
            el = page.query_selector(marker)
            if el is None:
                continue
            box = el.bounding_box()
            if not box or box["width"] < 8 or box["height"] < 8:
                continue
            el.screenshot(path=str(dest), animations="disabled")
            shots.append({**{k: v for k, v in item.items() if k != "marker"},
                          "file": f"components/{name}"})
        except Exception:
            continue
    return shots


def _capture_states(page, out: Path, anatomy: list[dict]) -> list[dict]:
    """Hover and focus states — the half of a design system screenshots miss."""
    states: list[dict] = []
    targets = [a for a in anatomy if a["kind"] in ("button", "input", "card")][:6]
    for item in targets:
        marker = item.get("marker")
        try:
            el = page.query_selector(marker)
            if el is None:
                continue
            for state in ("hover", "focus"):
                name = f"{item['kind']}-{item['index']}-{state}.png"
                dest = out / "states" / name
                try:
                    if state == "hover":
                        el.hover(timeout=2000)
                    else:
                        el.focus(timeout=2000)
                    page.wait_for_timeout(320)
                    el.screenshot(path=str(dest), animations="disabled")
                    states.append({"kind": item["kind"], "index": item["index"],
                                   "state": state, "file": f"states/{name}"})
                except Exception:
                    continue
            _safe(page.mouse.move, 0, 0)
        except Exception:
            continue
    return states


def _save_inline_svgs(out: Path, svgs: list[dict]) -> list[dict]:
    saved = []
    icons = [s for s in svgs if s.get("likelyIcon") or s.get("likelyLogo")]
    for i, svg in enumerate((icons or svgs)[:MAX_ASSETS_PER_KIND]):
        kind = "logos" if svg.get("likelyLogo") else "icons"
        name = f"svg-{i:03d}.svg"
        dest = out / "assets" / kind / name
        try:
            dest.write_text(svg["markup"], encoding="utf-8")
            saved.append({"file": f"assets/{kind}/{name}", "size": svg.get("size"),
                          "selector": svg.get("selector"), "inline": True})
        except Exception:
            continue
    return saved


def _harvest_stylesheets(page, extracted: dict) -> dict:
    """Recover the token layer from cross-origin CSS.

    Browsers refuse `sheet.cssRules` for stylesheets served from another origin,
    which on a CDN-hosted site is *every* stylesheet — that is why in-page
    extraction alone reports zero design tokens on sites like Stripe. Fetching
    the same files through Playwright's request context sidesteps CORS entirely
    and gets us the real custom properties, @font-face rules and breakpoints.
    """
    found = {"customProperties": {}, "fontFaces": [], "breakpoints": {}, "sheets": 0, "errors": []}
    hrefs = []
    for link in extracted.get("assets", {}).get("links", []):
        if re.search(r"stylesheet", link.get("rel") or "", re.I) and link.get("href"):
            hrefs.append(link["href"])
    for href in list(dict.fromkeys(hrefs))[:MAX_STYLESHEETS]:
        try:
            resp = page.request.get(href, timeout=15000)
            if not resp.ok:
                found["errors"].append({"url": href[:160], "error": f"HTTP {resp.status}"})
                continue
            css = resp.text()
        except Exception as exc:
            found["errors"].append({"url": href[:160], "error": str(exc)[:120]})
            continue
        found["sheets"] += 1

        for name, value in re.findall(r"(--[\w-]+)\s*:\s*([^;{}]+)", css):
            name, value = name.strip(), value.strip()
            if name not in found["customProperties"] and len(value) < 200:
                found["customProperties"][name] = value

        for block in re.findall(r"@font-face\s*\{([^}]*)\}", css, re.I):
            fam = re.search(r"font-family\s*:\s*([^;]+)", block, re.I)
            weight = re.search(r"font-weight\s*:\s*([^;]+)", block, re.I)
            srcs = re.findall(r"url\((['\"]?)(.*?)\1\)", block)
            found["fontFaces"].append({
                "family": fam.group(1).strip().strip("'\"") if fam else None,
                "weight": weight.group(1).strip() if weight else None,
                "sources": [urljoin(href, u) for _, u in srcs],
            })

        for q in re.findall(r"@media\s*([^{]+)\{", css):
            q = q.strip()
            if q:
                found["breakpoints"][q] = found["breakpoints"].get(q, 0) + 1

    return found


def _download_assets(page, out: Path, extracted: dict) -> dict:
    """Pull binaries down through Playwright's request context.

    Not through in-page `fetch`: that is subject to CORS, and asset CDNs
    routinely refuse it, which silently empties the whole asset harvest. The
    request context shares the browser's cookies, so authenticated assets still
    come through, and cross-origin ones now do too.
    """
    report = {"images": [], "icons": [], "logos": [], "fonts": [], "errors": []}
    assets = extracted.get("assets", {})

    def grab(url: str, kind: str, index: int) -> None:
        if not url or url.startswith("data:"):
            return
        try:
            resp = page.request.get(url, timeout=20000)
            if not resp.ok:
                report["errors"].append({"url": url[:160], "error": f"HTTP {resp.status}"})
                return
            body = resp.body()
            if len(body) > MAX_ASSET_BYTES:
                report["errors"].append({"url": url[:160], "error": "too large"})
                return
            ctype = (resp.headers or {}).get("content-type", "")
            ext = _ext_for(url, ctype)
            name = f"{kind[:-1]}-{index:03d}{ext}"
            dest = out / "assets" / kind / name
            dest.write_bytes(body)
            report[kind].append({"file": f"assets/{kind}/{name}", "source": url,
                                 "bytes": len(body), "content_type": ctype.split(";")[0]})
        except Exception as exc:
            report["errors"].append({"url": url[:160], "error": str(exc)[:120]})

    images = assets.get("images", [])
    logos = [i for i in images if i.get("likelyLogo")]
    photos = [i for i in images if not i.get("likelyLogo")]
    for n, img in enumerate(logos[:10]):
        grab(img.get("url"), "logos", n)
    for n, img in enumerate(photos[:MAX_ASSETS_PER_KIND]):
        grab(img.get("url"), "images", n)
    for n, ico in enumerate(assets.get("icons", [])[:12]):
        grab(ico.get("href"), "icons", n)

    # Font binaries come from two places: @font-face src, and <link rel=preload>.
    # Sites on a modern framework often only do the latter, so a font harvest
    # that reads @font-face alone comes back empty on exactly the sites with
    # the most deliberate typography.
    seen_fonts: set[str] = set()
    n = 0
    faces = list(extracted.get("design", {}).get("typography", {}).get("fontFaces", []))
    faces += list(extracted.get("_stylesheets", {}).get("fontFaces", []))
    font_urls = [src for face in faces for src in (face.get("sources") or [])]
    font_urls += [l["href"] for l in assets.get("links", [])
                  if l.get("href") and (FONT_EXT_RE.search(l["href"])
                                        or (l.get("as") or "").lower() == "font")]
    for src in font_urls:
        if src in seen_fonts or n >= 20:
            continue
        seen_fonts.add(src)
        grab(src, "fonts", n)
        n += 1

    report["inline_svgs"] = _save_inline_svgs(out, assets.get("inlineSvgs", []))
    return report


def _ext_for(url: str, content_type: str) -> str:
    ct = (content_type or "").split(";")[0].strip().lower()
    table = {
        "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp",
        "image/gif": ".gif", "image/svg+xml": ".svg", "image/avif": ".avif",
        "image/x-icon": ".ico", "image/vnd.microsoft.icon": ".ico",
        "font/woff2": ".woff2", "font/woff": ".woff", "font/ttf": ".ttf",
        "font/otf": ".otf", "application/font-woff2": ".woff2",
    }
    if ct in table:
        return table[ct]
    m = re.search(r"\.([a-z0-9]{2,5})(?:[?#]|$)", url.lower())
    return f".{m.group(1)}" if m else ".bin"


def _merge_stylesheet_tokens(extracted: dict, sheets: dict) -> None:
    """Fold out-of-band CSS findings back into the design system the agent reads.

    In-page values win where they exist — they are resolved against the live
    cascade. These fill the holes CORS left behind.
    """
    design = extracted.setdefault("design", {})

    props = dict(sheets.get("customProperties") or {})
    if props:
        merged = dict(props)
        merged.update(design.get("customProperties") or {})
        design["customProperties"] = merged

    typo = design.setdefault("typography", {})
    have = {(f.get("family"), f.get("weight")) for f in typo.get("fontFaces") or []}
    for face in sheets.get("fontFaces") or []:
        if (face.get("family"), face.get("weight")) not in have:
            typo.setdefault("fontFaces", []).append(face)
            have.add((face.get("family"), face.get("weight")))

    if not design.get("breakpoints") and sheets.get("breakpoints"):
        design["breakpoints"] = [
            {"query": q, "rules": n}
            for q, n in sorted(sheets["breakpoints"].items(), key=lambda kv: -kv[1])[:30]
        ]

    diag = extracted.setdefault("diagnostics", {})
    diag["stylesheetsRecovered"] = sheets.get("sheets", 0)
    diag["stylesheetFetchErrors"] = len(sheets.get("errors") or [])


def build_page_action(out: Path, plan: CapturePlan, result: dict) -> Callable:
    """The routine that runs against the live page once a ladder rung connects."""

    def action(page):
        started = time.time()
        screens: list[dict] = []
        extracted: dict[str, Any] = {}

        primary = plan.breakpoints[-1] if plan.breakpoints else "desktop"
        for theme in plan.themes:
            _safe(page.emulate_media, color_scheme=theme)
            for bp in plan.breakpoints:
                w, h = BREAKPOINTS.get(bp, BREAKPOINTS["desktop"])
                _safe(page.set_viewport_size, {"width": w, "height": h})
                _settle(page, plan)
                tag = bp if theme == "light" else f"{bp}-{theme}"
                shot = _shoot(page, out / "screens" / f"{tag}-viewport.png", full=False)
                if shot:
                    screens.append({**shot, "breakpoint": bp, "theme": theme,
                                    "viewport": {"w": w, "h": h},
                                    "file": f"screens/{tag}-viewport.png"})
                if plan.full_page:
                    shot = _shoot(page, out / "screens" / f"{tag}-full.png", full=True)
                    if shot:
                        screens.append({**shot, "breakpoint": bp, "theme": theme,
                                        "viewport": {"w": w, "h": h},
                                        "file": f"screens/{tag}-full.png"})

                # Extract the design system once, at the primary breakpoint, in light.
                if bp == primary and theme == plan.themes[0] and not extracted:
                    extracted = _safe(page.evaluate, EXTRACT_JS, default={}) or {}

        if not extracted:
            extracted = _safe(page.evaluate, EXTRACT_JS, default={}) or {}

        anatomy = extracted.get("anatomy", [])
        w, h = BREAKPOINTS.get(primary, BREAKPOINTS["desktop"])
        _safe(page.emulate_media, color_scheme=plan.themes[0])
        _safe(page.set_viewport_size, {"width": w, "height": h})
        _settle(page, plan)

        # Cross-origin stylesheets are invisible to in-page extraction; go get them.
        diag = extracted.get("diagnostics", {})
        if plan.assets or diag.get("styleSheetsBlocked"):
            sheets = _harvest_stylesheets(page, extracted)
            extracted["_stylesheets"] = sheets
            _merge_stylesheet_tokens(extracted, sheets)

        components = _crop_components(page, out, anatomy, plan.max_components) if plan.components else []
        states = _capture_states(page, out, anatomy) if plan.states else []
        asset_report = _download_assets(page, out, extracted) if plan.assets else {}

        result.update({
            "extracted": extracted,
            "screens": screens,
            "components": components,
            "states": states,
            "assets": asset_report,
            "elapsed_s": round(time.time() - started, 2),
        })
        return page

    return action
