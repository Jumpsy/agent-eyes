"""Download anything, then look at what arrived.

Two halves, and the second is not optional. Getting the bytes is the easy part;
the part that keeps the user safe is checking that `installer.png` is a PNG and
that the zip does not write outside the folder you unpack it into. Every file
this module produces has been through `safety.inspect` before it is reported.

Downloads that a plain HTTP client cannot get — hosts that refuse anything
without a browser's TLS fingerprint, or assets behind a session — escalate onto
the same access ladder the page capture uses, rather than coming back as "I
can't".
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

from agent_eyes import paths, safety

MAX_BYTES = 512 * 1024 * 1024
CHUNK = 256 * 1024
SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")

EXT_BY_TYPE = {
    "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif",
    "image/webp": ".webp", "image/svg+xml": ".svg", "image/avif": ".avif",
    "image/x-icon": ".ico", "image/vnd.microsoft.icon": ".ico",
    "font/woff2": ".woff2", "font/woff": ".woff", "font/ttf": ".ttf", "font/otf": ".otf",
    "application/pdf": ".pdf", "application/zip": ".zip", "application/json": ".json",
    "text/html": ".html", "text/plain": ".txt", "text/css": ".css",
    "video/mp4": ".mp4", "video/webm": ".webm", "audio/mpeg": ".mp3",
}


def filename_for(url: str, content_type: str = "", disposition: str = "") -> str:
    """Work out what to call the file, preferring what the server said."""
    if disposition:
        m = re.search(r"filename\*?=(?:UTF-8'')?\"?([^\";]+)", disposition, re.I)
        if m:
            name = SAFE_NAME.sub("_", unquote(m.group(1)).strip()).strip("._")
            if name:
                return name[:120]
    path = urlparse(url).path
    name = SAFE_NAME.sub("_", unquote(Path(path).name)).strip("._")
    if not name:
        name = "download"
    if "." not in name:
        name += EXT_BY_TYPE.get((content_type or "").split(";")[0].strip().lower(), "")
    return name[:120]


def _unique(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem, suffix = dest.stem, dest.suffix
    for n in range(2, 500):
        candidate = dest.with_name(f"{stem}-{n}{suffix}")
        if not candidate.exists():
            return candidate
    return dest.with_name(f"{stem}-{int(time.time())}{suffix}")


def _direct(url: str, dest_dir: Path, referer: str | None) -> dict:
    """Fetch with a real browser TLS fingerprint, streaming to disk."""
    from curl_cffi import requests as creq

    headers = {"Referer": referer} if referer else {}
    with creq.Session(impersonate="chrome") as session:
        resp = session.get(url, headers=headers, stream=True, timeout=60,
                           allow_redirects=True)
        status = resp.status_code
        if status >= 400:
            resp.close()
            return {"ok": False, "status": status, "error": f"HTTP {status}"}

        ctype = resp.headers.get("content-type", "")
        name = filename_for(url, ctype, resp.headers.get("content-disposition", ""))
        dest = _unique(dest_dir / name)
        written = 0
        with dest.open("wb") as fh:
            for chunk in resp.iter_content(CHUNK):
                written += len(chunk)
                if written > MAX_BYTES:
                    fh.close()
                    dest.unlink(missing_ok=True)
                    resp.close()
                    return {"ok": False, "status": status,
                            "error": f"larger than the {MAX_BYTES // (1024*1024)}MB limit"}
                fh.write(chunk)
        resp.close()
    return {"ok": True, "status": status, "path": dest, "content_type": ctype,
            "bytes": written, "via": "direct"}


def _via_browser(url: str, dest_dir: Path, referer: str | None) -> dict:
    """Escalate onto the ladder: fetch the file from inside a real browser session.

    This is what gets assets that are only served to something holding the
    page's cookies, or to a client the origin recognises as a browser.
    """
    from scrapling.fetchers import StealthyFetcher

    holder: dict = {}
    origin = referer or f"{urlparse(url).scheme}://{urlparse(url).netloc}/"

    def action(page):
        try:
            resp = page.request.get(url, timeout=60000)
            if not resp.ok:
                holder["error"] = f"HTTP {resp.status}"
                return page
            holder["body"] = resp.body()
            holder["content_type"] = (resp.headers or {}).get("content-type", "")
            holder["status"] = resp.status
        except Exception as exc:
            holder["error"] = str(exc)[:200]
        return page

    try:
        StealthyFetcher.fetch(origin, headless=True, network_idle=False,
                              solve_cloudflare=True, page_action=action, timeout=90000)
    except Exception as exc:
        return {"ok": False, "error": f"browser fetch failed: {str(exc)[:160]}"}

    if "body" not in holder:
        return {"ok": False, "error": holder.get("error", "browser returned nothing")}

    body = holder["body"]
    if len(body) > MAX_BYTES:
        return {"ok": False, "error": "larger than the size limit"}
    name = filename_for(url, holder.get("content_type", ""))
    dest = _unique(dest_dir / name)
    dest.write_bytes(body)
    return {"ok": True, "status": holder.get("status"), "path": dest,
            "content_type": holder.get("content_type", ""), "bytes": len(body),
            "via": "browser"}


def grab(urls: list[str], out: Path | None = None, *, referer: str | None = None,
         isolate: bool = True) -> dict:
    """Download each URL, then inspect every file that landed.

    Returns one report: where the files are, what they turned out to be, and
    anything that should worry the user. Nothing is reported as delivered until
    it has been checked.
    """
    dest_dir = Path(out) if out else paths.home() / "downloads"
    dest_dir.mkdir(parents=True, exist_ok=True)

    results = []
    for url in urls:
        started = time.time()
        attempts: list[dict] = []
        got = _direct(url, dest_dir, referer)
        attempts.append({"via": "direct", "ok": got["ok"],
                         **({"error": got["error"]} if not got["ok"] else {})})

        if not got["ok"]:
            got = _via_browser(url, dest_dir, referer)
            attempts.append({"via": "browser", "ok": got["ok"],
                             **({"error": got["error"]} if not got["ok"] else {})})

        if not got["ok"]:
            results.append({"url": url, "ok": False, "error": got.get("error"),
                            "attempts": attempts,
                            "suggestion": ("The host refused both a direct fetch and a browser "
                                           "session. If it is behind a login, open it with "
                                           "`agent-eyes see <page-url> --hybrid` first, or pass "
                                           "--cdp to attach to a browser you are already signed "
                                           "in to.")})
            continue

        verdict = safety.inspect(got["path"], isolate=isolate,
                                 claimed_type=got.get("content_type"))
        results.append({
            "url": url, "ok": True, "via": got["via"], "attempts": attempts,
            "server_type": (got.get("content_type") or "").split(";")[0],
            "elapsed_s": round(time.time() - started, 2),
            **verdict.as_dict(),
        })

    worst = "ok"
    for r in results:
        if safety.RISK_ORDER.get(r.get("risk", "ok"), 0) > safety.RISK_ORDER[worst]:
            worst = r["risk"]

    return {
        "status": "ok" if any(r["ok"] for r in results) else "failed",
        "directory": str(dest_dir),
        "requested": len(urls),
        "downloaded": sum(1 for r in results if r["ok"]),
        "risk": worst,
        "checked": True,
        "note": ("Every downloaded file was inspected: real type vs claimed type, "
                 "executable content, script-bearing SVG/HTML/PDF, archive traversal "
                 "and decompression bombs, plus clamav when installed. Anything "
                 "dangerous was renamed .quarantined and stripped of execute "
                 "permission — it is on disk, but inert."),
        "files": results,
    }
