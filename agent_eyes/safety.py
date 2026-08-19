"""Check what actually landed on disk.

A download is not finished when the bytes arrive — it is finished when someone
has looked at them. The dangerous case is not the file that announces itself;
it is `logo.png` that is really a Mach-O binary, the SVG with a script tag in
it, the zip whose entries climb out of the directory you extracted into.

Nothing here executes, opens, or renders the file. It reads the bytes, compares
what they are against what they claimed to be, and says so plainly.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

# (magic bytes, offset, label, family)
SIGNATURES: list[tuple[bytes, int, str, str]] = [
    (b"\x89PNG\r\n\x1a\n", 0, "image/png", "image"),
    (b"\xff\xd8\xff", 0, "image/jpeg", "image"),
    (b"GIF87a", 0, "image/gif", "image"),
    (b"GIF89a", 0, "image/gif", "image"),
    (b"RIFF", 0, "image/webp", "image"),          # refined below
    (b"BM", 0, "image/bmp", "image"),
    (b"\x00\x00\x01\x00", 0, "image/x-icon", "image"),
    (b"wOFF", 0, "font/woff", "font"),
    (b"wOF2", 0, "font/woff2", "font"),
    (b"\x00\x01\x00\x00", 0, "font/ttf", "font"),
    (b"OTTO", 0, "font/otf", "font"),
    (b"%PDF-", 0, "application/pdf", "document"),
    (b"PK\x03\x04", 0, "application/zip", "archive"),
    (b"\x1f\x8b", 0, "application/gzip", "archive"),
    (b"BZh", 0, "application/x-bzip2", "archive"),
    (b"\xfd7zXZ\x00", 0, "application/x-xz", "archive"),
    (b"7z\xbc\xaf\x27\x1c", 0, "application/x-7z", "archive"),
    (b"Rar!\x1a\x07", 0, "application/vnd.rar", "archive"),
    (b"\x7fELF", 0, "application/x-elf", "executable"),
    (b"MZ", 0, "application/x-dosexec", "executable"),
    (b"\xcf\xfa\xed\xfe", 0, "application/x-mach-binary", "executable"),
    (b"\xce\xfa\xed\xfe", 0, "application/x-mach-binary", "executable"),
    (b"\xca\xfe\xba\xbe", 0, "application/x-mach-binary-fat", "executable"),
    (b"\xfe\xed\xfa\xcf", 0, "application/x-mach-binary", "executable"),
    (b"#!", 0, "text/x-script", "executable"),
    (b"\xd0\xcf\x11\xe0", 0, "application/x-ole-storage", "document"),
    (b"ID3", 0, "audio/mpeg", "media"),
    (b"OggS", 0, "audio/ogg", "media"),
    (b"\x1aE\xdf\xa3", 0, "video/webm", "media"),
]

EXT_FAMILY = {
    "png": "image", "jpg": "image", "jpeg": "image", "gif": "image", "webp": "image",
    "bmp": "image", "ico": "image", "avif": "image", "svg": "image",
    "woff": "font", "woff2": "font", "ttf": "font", "otf": "font", "eot": "font",
    "pdf": "document", "doc": "document", "docx": "document", "xls": "document",
    "xlsx": "document", "ppt": "document", "pptx": "document", "rtf": "document",
    "zip": "archive", "gz": "archive", "tgz": "archive", "bz2": "archive",
    "xz": "archive", "7z": "archive", "rar": "archive", "tar": "archive",
    "mp3": "media", "mp4": "media", "webm": "media", "ogg": "media", "wav": "media",
    "mov": "media", "m4a": "media",
    "json": "text", "txt": "text", "csv": "text", "md": "text", "xml": "text",
    "html": "markup", "htm": "markup", "css": "text", "js": "code", "mjs": "code",
    "py": "code", "rb": "code", "pl": "code",
    "exe": "executable", "dll": "executable", "so": "executable", "dylib": "executable",
    "app": "executable", "dmg": "executable", "pkg": "executable", "msi": "executable",
    "bat": "executable", "cmd": "executable", "com": "executable", "scr": "executable",
    "ps1": "executable", "sh": "executable", "bash": "executable", "zsh": "executable",
    "jar": "executable", "apk": "executable", "deb": "executable", "rpm": "executable",
    "vbs": "executable", "wsf": "executable", "hta": "executable", "lnk": "executable",
}

# Extensions that are executable content no matter what they contain.
NEVER_SAFE_EXT = {
    "exe", "dll", "scr", "com", "bat", "cmd", "ps1", "vbs", "wsf", "hta", "lnk",
    "msi", "jar", "apk", "app", "dmg", "pkg", "deb", "rpm", "so", "dylib",
}

SVG_DANGER = re.compile(
    rb"<script|javascript:|\son\w+\s*=|<foreignObject|<!ENTITY|xlink:href\s*=\s*[\"']\s*(data|javascript):",
    re.I,
)
HTML_DANGER = re.compile(rb"<script|<iframe|document\.write|eval\s*\(", re.I)
# /OpenAction on its own just sets the initial view and is in half the PDFs on
# the internet — flagging it trains the user to ignore the scanner. Only code
# execution and embedded payloads are worth raising.
PDF_ACTIVE = re.compile(rb"/JavaScript\b|/JS\b|/Launch\b|/EmbeddedFile\b|/RichMedia\b", re.I)
MACRO_MEMBERS = ("vbaproject.bin", "vbadata.xml", "macros/")

RISK_ORDER = {"ok": 0, "caution": 1, "danger": 2}


@dataclass
class Verdict:
    """What a file turned out to be, and whether it should worry you."""

    path: Path
    bytes: int = 0
    sha256: str = ""
    declared_ext: str = ""
    detected_type: str = "unknown"
    detected_family: str = "unknown"
    risk: str = "ok"
    findings: list[str] = field(default_factory=list)
    quarantined: bool = False
    scanner: str | None = None

    def raise_to(self, level: str, finding: str) -> None:
        self.findings.append(finding)
        if RISK_ORDER[level] > RISK_ORDER[self.risk]:
            self.risk = level

    def as_dict(self) -> dict:
        return {
            "file": str(self.path),
            "bytes": self.bytes,
            "sha256": self.sha256,
            "declared_ext": self.declared_ext,
            "detected_type": self.detected_type,
            "risk": self.risk,
            "findings": self.findings,
            "quarantined": self.quarantined,
            **({"scanner": self.scanner} if self.scanner else {}),
        }


def _sniff(head: bytes) -> tuple[str, str]:
    for sig, off, label, family in SIGNATURES:
        if head[off:off + len(sig)] == sig:
            if label == "image/webp" and head[8:12] != b"WEBP":
                continue
            return label, family
    sample = head[:2048].lstrip()
    if sample.startswith(b"<?xml") or sample.startswith(b"<svg"):
        return ("image/svg+xml", "image") if b"<svg" in head[:4096].lower() else ("text/xml", "text")
    if sample[:1] in (b"{", b"[") :
        return "application/json", "text"
    low = sample.lower()
    if low.startswith(b"<!doctype html") or low.startswith(b"<html"):
        return "text/html", "markup"
    try:
        head.decode("utf-8")
        return "text/plain", "text"
    except UnicodeDecodeError:
        return "application/octet-stream", "unknown"


def _archive_findings(path: Path, verdict: Verdict) -> None:
    """Look inside a zip without extracting it.

    Path traversal and absolute entries are how an archive writes outside the
    directory you thought you were unpacking into; a huge expansion ratio is a
    decompression bomb. Both are visible from the index alone.
    """
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            comp = sum(i.compress_size for i in zf.infolist()) or 1
            raw = sum(i.file_size for i in zf.infolist())
            for name in names:
                if name.startswith("/") or ".." in Path(name).parts:
                    verdict.raise_to("danger", f"archive entry escapes the target directory: {name!r}")
                    break
            if raw / comp > 200 and raw > 100 * 1024 * 1024:
                verdict.raise_to("danger",
                                 f"decompression bomb: expands {raw // comp}x to {raw // (1024 * 1024)}MB")
            low = [n.lower() for n in names]
            if any(m in n for n in low for m in MACRO_MEMBERS):
                verdict.raise_to("danger", "office document contains macros (vbaProject)")
            if any(n.endswith((".exe", ".scr", ".bat", ".ps1", ".vbs", ".jar")) for n in low):
                verdict.raise_to("caution", "archive contains executable members")
    except zipfile.BadZipFile:
        verdict.raise_to("caution", "claims to be a zip archive but the index will not read")
    except Exception:
        pass


def _clamav(path: Path, verdict: Verdict) -> None:
    """Use a real virus scanner when the machine has one. Never require it."""
    exe = shutil.which("clamscan")
    if not exe:
        return
    try:
        proc = subprocess.run([exe, "--no-summary", "--stdout", str(path)],
                              capture_output=True, text=True, timeout=120)
    except Exception:
        return
    verdict.scanner = "clamav"
    if proc.returncode == 1:
        detail = (proc.stdout or "").strip().split(":")[-1].strip()
        verdict.raise_to("danger", f"clamav detected: {detail or 'malware'}")


def quarantine(path: Path) -> Path:
    """Make a dangerous file inert and obvious.

    It stays on disk — deciding what to do with it is the user's call, and
    deleting evidence is its own kind of unhelpful — but it loses its execute
    bits, gains a name nothing will launch by accident, and on macOS gets the
    same quarantine flag a browser download would carry.
    """
    dest = path.with_name(path.name + ".quarantined")
    try:
        path.rename(dest)
    except Exception:
        dest = path
    try:
        os.chmod(dest, 0o600)
    except Exception:
        pass
    if shutil.which("xattr"):
        try:
            subprocess.run(
                ["xattr", "-w", "com.apple.quarantine",
                 "0081;00000000;agent-eyes;", str(dest)],
                capture_output=True, timeout=10)
        except Exception:
            pass
    return dest


def _is_mismatch(declared: str, detected: str) -> bool:
    """Whether the label and the bytes disagree in a way worth saying out loud.

    Families that legitimately overlap are not mismatches: .docx really is a
    zip, and markup really is text. A .png that is actually a JPEG is worth a
    note; it is sloppy, not hostile.
    """
    if declared == "unknown" or detected == "unknown" or declared == detected:
        return False
    tolerated = {("text", "markup"), ("markup", "text"),
                 ("document", "archive"), ("code", "text"), ("text", "code")}
    return (declared, detected) not in tolerated


def inspect(path: Path, *, isolate: bool = True, claimed_type: str | None = None) -> Verdict:
    """Read a downloaded file and say what it really is.

    `isolate` neutralises anything that comes back dangerous. Turn it off only
    when the caller has its own plan for the file.
    """
    path = Path(path)
    v = Verdict(path=path, declared_ext=path.suffix.lower().lstrip("."))
    if not path.is_file():
        v.raise_to("caution", "file is missing")
        return v

    v.bytes = path.stat().st_size
    h = hashlib.sha256()
    head = b""
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            if not head:
                head = chunk[:8192]
            h.update(chunk)
    v.sha256 = h.hexdigest()
    v.detected_type, v.detected_family = _sniff(head)

    if v.bytes == 0:
        v.raise_to("caution", "file is empty")

    declared_family = EXT_FAMILY.get(v.declared_ext, "unknown")

    # The core check: does the content match the promise on the label?
    if v.detected_family == "executable" and declared_family != "executable":
        v.raise_to("danger",
                   f"claims to be .{v.declared_ext or '?'} but the bytes are an executable "
                   f"({v.detected_type})")
    elif _is_mismatch(declared_family, v.detected_family):
        v.raise_to("caution",
                   f"content is {v.detected_type}, not the .{v.declared_ext} it claims to be")

    if v.declared_ext in NEVER_SAFE_EXT or v.detected_family == "executable":
        v.raise_to("danger", "this file is executable code")

    if v.detected_type == "image/svg+xml" or v.declared_ext == "svg":
        if SVG_DANGER.search(path.read_bytes()[:2 * 1024 * 1024]):
            v.raise_to("danger", "SVG carries script, event handlers, or an external entity")
    if v.detected_type == "text/html":
        scripted = bool(HTML_DANGER.search(path.read_bytes()[:2 * 1024 * 1024]))
        if declared_family == "image":
            # Usually a block page or a 404 wearing an image's name rather than an
            # attack — worth flagging loudly, not worth quarantining on its own.
            v.raise_to("danger" if scripted else "caution",
                       "an HTML page was served where an image was expected"
                       + (" and it carries script" if scripted else
                          " — probably a block page or an error, not the asset"))
        elif scripted:
            v.raise_to("caution", "HTML contains scripts — do not open it in a browser unreviewed")
    if v.detected_type == "application/pdf":
        hit = PDF_ACTIVE.search(path.read_bytes())
        if hit:
            v.raise_to("caution",
                       f"PDF contains active content ({hit.group(0).decode('latin-1')}) — "
                       "open it in a viewer with JavaScript disabled")
    if v.detected_type == "application/zip":
        _archive_findings(path, v)
    if claimed_type and v.detected_family == "executable" and "image" in claimed_type:
        v.raise_to("danger", f"server said {claimed_type}, delivered an executable")

    _clamav(path, v)

    try:
        if os.stat(path).st_mode & 0o111:
            os.chmod(path, os.stat(path).st_mode & ~0o111)
            v.findings.append("cleared execute permission")
    except Exception:
        pass

    if isolate and v.risk == "danger":
        v.path = quarantine(path)
        v.quarantined = True

    return v


def scan_dir(root: Path, *, isolate: bool = True) -> dict:
    """Inspect every file under a directory and summarise the result."""
    root = Path(root)
    verdicts = [inspect(p, isolate=isolate)
                for p in sorted(root.rglob("*")) if p.is_file()]
    worst = "ok"
    for v in verdicts:
        if RISK_ORDER[v.risk] > RISK_ORDER[worst]:
            worst = v.risk
    return {
        "root": str(root),
        "checked": len(verdicts),
        "risk": worst,
        "danger": [v.as_dict() for v in verdicts if v.risk == "danger"],
        "caution": [v.as_dict() for v in verdicts if v.risk == "caution"],
        "files": [v.as_dict() for v in verdicts],
    }
