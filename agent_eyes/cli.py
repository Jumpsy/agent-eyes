"""agent-eyes — give your AI agent real eyes."""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import click

from agent_eyes import __version__, download, ladder, models, paths, safety, setup as perms
from agent_eyes.capture import screen as screen_mod
from agent_eyes.capture.web import BREAKPOINTS, CapturePlan

EXIT_NEEDS_YOU = 75          # not a failure — a handoff


def _out(data: dict, as_json: bool) -> None:
    click.echo(json.dumps(data, indent=2, ensure_ascii=False) if as_json else _human(data))


def _checked_line(check: dict) -> str:
    """Say out loud that the downloads were inspected — silence reads as skipped."""
    n = check.get("files_checked", 0)
    if not n:
        return "  checked      no files downloaded"
    risk = check.get("risk", "ok")
    if risk == "danger":
        bad = len(check.get("dangerous", []))
        return f"  checked      {n} files · ✗ {bad} DANGEROUS, quarantined — see manifest.json"
    if risk == "caution":
        return (f"  checked      {n} files · ! "
                f"{len(check.get('worth_a_look', []))} worth a look — see manifest.json")
    return f"  checked      {n} files · ✓ all clean"


def _human(data: dict) -> str:
    if "files" in data and data.get("checked"):
        return _render_files(data)
    if data.get("status") == "needs_you":
        lines = ["", "  Not blocked — just needs you for one step.", ""]
        lines.append(f"  Why: {data['reason']}")
        lines.append(f"  Do:  {data['what_to_do']}")
        lines.append("")
        lines.append("  Tried:")
        for a in data.get("attempts", []):
            lines.append(f"    · {a['rung']:<20} {a['detail']}")
        return "\n".join(lines)

    s = data.get("summary", {})
    c = data.get("counts", {})
    h = data.get("how_i_saw_this", {})
    lines = [
        "",
        f"  👁  {data.get('title') or data.get('url')}",
        f"     {data.get('url')}",
        "",
        f"  saw it via   {h.get('rung')} — {h.get('means')}",
        f"  wrote        {data.get('directory')}",
        "",
        f"  screens      {c.get('screens', 0)}",
        f"  components   {c.get('components', 0)}",
        f"  assets       {c.get('images', 0)} images · {c.get('icons', 0)} icons · "
        f"{c.get('logos', 0)} logos · {c.get('fonts', 0)} fonts",
        _checked_line(data.get("downloaded_files_checked", {})),
        "",
        f"  colors       {' '.join(s.get('top_colors', [])[:8])}",
        f"  fonts        {', '.join(s.get('fonts', [])[:3])}",
        f"  spacing      {' '.join(s.get('spacing_scale', [])[:8])}",
        f"  tokens       {s.get('declared_tokens', 0)} CSS custom properties",
        "",
        "  look at these to actually see it:",
    ]
    for f in data.get("read_this_first", {}).get("look_at", [])[:6]:
        lines.append(f"    {Path(data.get('directory', '')) / f}")
    lines.append("")
    return "\n".join(lines)


RISK_MARK = {"ok": "✓", "caution": "!", "danger": "✗"}


def _render_files(data: dict) -> str:
    lines = ["", f"  ⬇  {data.get('downloaded', data.get('checked', 0))}"
                 f" of {data.get('requested', data.get('checked', 0))} file(s)"
                 f"  →  {data.get('directory') or data.get('root')}", ""]
    for f in data.get("files", []):
        if not f.get("ok", True):
            lines.append(f"    ✗ {f['url']}")
            lines.append(f"        {f.get('error')}")
            if f.get("suggestion"):
                lines.append(f"        try: {f['suggestion']}")
            continue
        mark = RISK_MARK.get(f.get("risk", "ok"), "?")
        size = f.get("bytes", 0)
        human = (f"{size}B" if size < 1024 else
                 f"{size / 1024:.0f}K" if size < 1024 * 1024 else
                 f"{size / 1048576:.1f}M")
        name = Path(f["file"]).name
        lines.append(f"    {mark} {name:<40} {f.get('detected_type', ''):<24} {human:>7}")
        for finding in f.get("findings", []):
            lines.append(f"        · {finding}")
        if f.get("quarantined"):
            lines.append("        · quarantined — renamed .quarantined, cannot execute")
    risk = data.get("risk", "ok")
    lines.append("")
    if risk == "danger":
        lines.append("  ✗ checked — something dangerous was found and made inert. Read the notes above.")
    elif risk == "caution":
        lines.append("  ! checked — nothing dangerous, but see the notes above before opening.")
    else:
        lines.append("  ✓ checked — every file is what it claims to be. Nothing executable.")
    if not shutil.which("clamscan"):
        lines.append("    (no virus scanner installed; `brew install clamav` adds one)")
    return "\n".join(lines)


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="agent-eyes")
def main() -> None:
    """Give your AI agent real eyes — on any website, and on your screen."""


@main.command()
@click.argument("url")
@click.option("--intent", default="default",
              type=click.Choice(["default", "quick", "clone", "brand", "design",
                                 "responsive", "full"]),
              help="What you are looking for. Picks the capture recipe.")
@click.option("--breakpoint", "breakpoints", multiple=True,
              type=click.Choice(list(BREAKPOINTS)), help="Override viewports.")
@click.option("--dark/--no-dark", default=None, help="Force dark-mode capture on/off.")
@click.option("--out", type=click.Path(path_type=Path), help="Output directory root.")
@click.option("--name", help="Name this capture instead of deriving it from the URL.")
@click.option("--headed", is_flag=True, help="Show the browser window.")
@click.option("--hybrid", is_flag=True,
              help="Go straight to the you-and-me path: window opens, you clear the gate.")
@click.option("--no-hybrid", is_flag=True, help="Never ask the human; hand off instead.")
@click.option("--cdp", "cdp_url", help="Attach to a running browser (CDP URL).")
@click.option("--json", "as_json", is_flag=True, help="Machine-readable output.")
def see(url, intent, breakpoints, dark, out, name, headed, hybrid, no_hybrid, cdp_url, as_json):
    """Look at a web page: screenshots, design tokens, assets, UI anatomy."""
    from agent_eyes.run import see as run_see

    plan = CapturePlan.for_intent(intent)
    if breakpoints:
        plan.breakpoints = list(breakpoints)
    if dark is True and "dark" not in plan.themes:
        plan.themes = plan.themes + ["dark"]
    if dark is False:
        plan.themes = [t for t in plan.themes if t != "dark"] or ["light"]

    def progress(kind: str, msg: str) -> None:
        if as_json:
            return
        marks = {"rung": "→", "rung-ok": "✓", "rung-failed": "·", "rung-blocked": "·",
                 "hybrid": "⚑"}
        click.echo(f"  {marks.get(kind, '·')} {msg}", err=True)

    try:
        manifest = run_see(
            url, plan=plan, out=out, name=name,
            headed=headed or hybrid,
            allow_hybrid=(not no_hybrid),
            cdp_url=cdp_url,
            on_event=progress,
        )
    except ladder.Handoff as h:
        _out(h.as_dict(), as_json)
        sys.exit(EXIT_NEEDS_YOU)
    _out(manifest, as_json)


@main.command()
@click.option("--region", help="Capture a region: x,y,w,h")
@click.option("--display", type=int, help="Capture one display by number.")
@click.option("--window", is_flag=True, help="Click a window to capture it.")
@click.option("--delay", type=int, default=0, help="Wait N seconds first.")
@click.option("--grid", "with_grid", is_flag=True, help="Also write a coordinate-grid copy.")
@click.option("--grid-step", type=int, default=100, help="Grid spacing in pixels.")
@click.option("--no-cursor", is_flag=True, help="Hide the pointer.")
@click.option("--out", type=click.Path(path_type=Path), help="Write to this file.")
@click.option("--json", "as_json", is_flag=True)
def screen(region, display, window, delay, with_grid, grid_step, no_cursor, out, as_json):
    """Capture the screen — a display, a region, or a window you pick."""
    try:
        shot = screen_mod.capture(dest=out, region=region, display=display,
                                  window=window, cursor=not no_cursor, delay=delay)
        if with_grid:
            shot["grid"] = screen_mod.grid(Path(shot["file"]), step=grid_step)
    except screen_mod.ScreenError as exc:
        _out({"status": "needs_you", "reason": str(exc),
              "what_to_do": str(exc), "attempts": []}, as_json)
        sys.exit(EXIT_NEEDS_YOU)
    if as_json:
        click.echo(json.dumps(shot, indent=2))
    else:
        click.echo(f"  📸 {shot['file']}  ({shot['mode']})")
        if with_grid:
            click.echo(f"  🧭 {shot['grid']['file']}  — grid labels are click coordinates")


@main.command("grid")
@click.argument("image", type=click.Path(exists=True, path_type=Path))
@click.option("--step", type=int, default=100)
@click.option("--out", type=click.Path(path_type=Path))
def grid_cmd(image, step, out):
    """Overlay a coordinate grid on an image so an agent can aim clicks."""
    click.echo(json.dumps(screen_mod.grid(image, out, step=step), indent=2))





@main.command()
@click.option("--json", "as_json", is_flag=True)
def doctor(as_json):
    """What can this machine actually see and do, right now."""
    report = {"screen": screen_mod.capabilities()}

    browser = {"scrapling": False, "browsers_installed": False, "detail": ""}
    try:
        import scrapling
        browser["scrapling"] = True
        browser["version"] = scrapling.__version__
    except Exception as exc:
        browser["detail"] = f"scrapling missing: {exc}"

    # Really probe, do not trust an import. A stale browser install passes the
    # import and fails the launch — that is the bug class this whole tool exists
    # to avoid repeating.
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True)
            b.close()
        browser["browsers_installed"] = True
        browser["detail"] = "chromium launches"
    except Exception as exc:
        browser["detail"] = f"cannot launch a browser: {str(exc)[:160]}"
        browser["fix"] = "agent-eyes install-browsers"

    report["browser"] = browser
    report["paths"] = {"home": str(paths.home()), "captures": str(paths.default_out()),
                       "profile": str(ladder.profile_dir())}
    report["ready"] = browser["browsers_installed"] and report["screen"]["screencapture"]

    if as_json:
        click.echo(json.dumps(report, indent=2))
        return
    ok = lambda b: "✓" if b else "·"
    click.echo("")
    click.echo(f"  web vision     {ok(browser['browsers_installed'])} {browser['detail']}")
    s = report["screen"]
    click.echo(f"  screen vision  {ok(s['screencapture'])} screencapture")
    hands = "spooky is installed — it can act on what you see" if shutil.which("spooky") \
        else "seeing only · to act on it: github.com/Jumpsy/spooky-action"
    click.echo(f"  acting         {ok(shutil.which('spooky'))} {hands}")
    click.echo(f"  image tools    {ok(s['imagemagick'])} imagemagick   "
               f"{ok(s['ffmpeg'])} ffmpeg")
    scanner = "clamav" if s.get("clamav") else "structural checks only"
    click.echo(f"  file checks    {ok(True)} type · executables · scripts · archives"
               f"   ({scanner})")
    for name, fix in s.get("missing_fixes", {}).items():
        click.echo(f"      fix {name}: {fix}")
    if "fix" in browser:
        click.echo(f"      fix browser: {browser['fix']}")
    click.echo("")


@main.command("install-browsers")
def install_browsers():
    """Download the browser engines Agent Eyes drives."""
    import subprocess
    for args in (["chromium"], ["chrome"]):
        click.echo(f"  installing {args[0]}...")
        subprocess.run([sys.executable, "-m", "playwright", "install", *args], check=False)
    subprocess.run([sys.executable, "-m", "patchright", "install", "chromium"], check=False)
    click.echo("  done — run `agent-eyes doctor` to confirm")



@main.command()
@click.argument("urls", nargs=-1, required=True)
@click.option("--out", type=click.Path(path_type=Path), help="Where to put the files.")
@click.option("--referer", help="Send this as the Referer — some hosts require it.")
@click.option("--keep-dangerous", is_flag=True,
              help="Do not quarantine dangerous files (they stay exactly as downloaded).")
@click.option("--json", "as_json", is_flag=True)
def get(urls, out, referer, keep_dangerous, as_json):
    """Download files, then check what actually arrived.

    Every file is inspected before it is reported: real type vs claimed type,
    executable content, script-bearing SVG/HTML/PDF, archive path traversal and
    decompression bombs, and clamav when the machine has it.
    """
    report = download.grab(list(urls), out=out, referer=referer,
                           isolate=not keep_dangerous)
    _out(report, as_json)
    if report["status"] == "failed":
        sys.exit(EXIT_NEEDS_YOU)
    if report["risk"] == "danger":
        sys.exit(1)


@main.command()
@click.argument("path", type=click.Path(exists=True, path_type=Path))
@click.option("--keep-dangerous", is_flag=True, help="Report only; change nothing on disk.")
@click.option("--json", "as_json", is_flag=True)
def scan(path, keep_dangerous, as_json):
    """Check files already on disk — one file or a whole directory."""
    if path.is_dir():
        report = safety.scan_dir(path, isolate=not keep_dangerous)
        report["checked"] = report["checked"] or True
    else:
        v = safety.inspect(path, isolate=not keep_dangerous)
        report = {"root": str(path.parent), "checked": 1, "risk": v.risk,
                  "files": [v.as_dict()]}
    report["directory"] = report.get("root")
    report["downloaded"] = report["checked"]
    report["requested"] = report["checked"]
    _out(report, as_json)
    if report["risk"] == "danger":
        sys.exit(1)


@main.command()
@click.option("--seconds", type=int, default=10, help="How long to record.")
@click.option("--display", type=int, default=0, help="Which display.")
@click.option("--fps", type=int, default=10, help="Frames per second.")
@click.option("--region", help="Record a region: x,y,w,h")
@click.option("--stills", type=int, default=6, help="How many frames to pull out.")
@click.option("--name", help="Name this recording.")
@click.option("--describe", "with_desc", is_flag=True,
              help="Have a local vision model narrate it (free, no tokens).")
@click.option("--json", "as_json", is_flag=True)
def record(seconds, display, fps, region, stills, name, with_desc, as_json):
    """Film the screen, then break it into frames you can actually read.

    For anything a still cannot hold: an animation, a hover transition, a
    loading sequence, someone walking you through a native app.
    """
    try:
        info = screen_mod.record(seconds, display=display, fps=fps, region=region,
                                 name=name, still_count=stills)
    except screen_mod.ScreenError as e:
        _out({"status": "needs_you", "error": str(e)}, as_json)
        sys.exit(EXIT_NEEDS_YOU)
    if with_desc:
        try:
            info["narration"] = models.watch_video(Path(info["file"]), count=stills)
        except models.ModelError as e:
            info["narration_error"] = str(e)
    if as_json:
        _out(info, True)
        return
    click.echo(f"\n🎥 {info['file']}  ({info['seconds']}s, {info['bytes'] // 1024}K)")
    for f in info.get("stills", {}).get("frames", []):
        click.echo(f"   {f['at']:>6.2f}s  {f['file']}")
    n = info.get("narration")
    if n:
        click.echo(f"\n   narrated by {n['model']} — {n['tokens_not_spent']} tokens not spent")
        if n.get("summary"):
            click.echo(f"   {n['summary']}")
    click.echo("\n   Read the frames, not the .mp4 — they are the part you can see.\n")


@main.command()
@click.argument("video", type=click.Path(exists=True, path_type=Path))
@click.option("--count", type=int, default=6, help="How many frames.")
@click.option("--out", type=click.Path(path_type=Path))
@click.option("--json", "as_json", is_flag=True)
def frames(video, count, out, as_json):
    """Pull stills out of any video — a recording, or something you downloaded."""
    try:
        info = screen_mod.frames(video, count, out)
    except screen_mod.ScreenError as e:
        _out({"status": "needs_you", "error": str(e)}, as_json)
        sys.exit(EXIT_NEEDS_YOU)
    if as_json:
        _out(info, True)
        return
    for f in info["frames"]:
        click.echo(f"   {f['at']:>6.2f}s  {f['file']}")


@main.command()
@click.argument("images", nargs=-1, required=True,
                type=click.Path(exists=True, path_type=Path))
@click.option("--kind", type=click.Choice(list(models.PROMPTS)), default="ui",
              help="What to look for.")
@click.option("--ask", "question", help="Ask something specific about the image.")
@click.option("--model", help="Which local model, e.g. ollama:llava:7b")
@click.option("--json", "as_json", is_flag=True)
def describe(images, kind, question, model, as_json):
    """Have a local model look at images so Claude does not have to.

    A screenshot costs Claude around a thousand tokens to look at. A model on
    this machine looks for free and hands back a paragraph. Use it for triage
    and orientation — never for click coordinates.
    """
    try:
        if len(images) == 1:
            info = models.describe(images[0], kind=kind, model=model, question=question)
            if as_json:
                _out(info, True)
                return
            click.echo(f"\n👁 {info['file']}")
            click.echo(f"   {info['model']} · {info['tokens_not_spent']} tokens not spent · $0\n")
            click.echo(info["description"])
            click.echo(f"\n   {info['note']}\n")
            return
        info = models.describe_many(list(images), kind=kind, model=model, question=question)
        if as_json:
            _out(info, True)
            return
        for d in info["described"]:
            click.echo(f"\n👁 {d['file']}\n{d['description']}")
        click.echo(f"\n   {info['tokens_not_spent']} tokens not spent · $0\n")
    except models.ModelError as e:
        _out({"status": "needs_you", "error": str(e)}, as_json)
        sys.exit(EXIT_NEEDS_YOU)


@main.command("models")
@click.option("--set", "assign", nargs=2, metavar="ROLE SPEC",
              help="Remember a model, e.g. --set vision ollama:llava:7b")
@click.option("--json", "as_json", is_flag=True)
def models_cmd(assign, as_json):
    """See which local models are available, and pick one."""
    if assign:
        role, spec = assign
        try:
            cfg = models.set_model(role, spec)
        except models.ModelError as e:
            click.echo(f"  {e}")
            sys.exit(1)
        click.echo(f"  {role} → {spec}   (saved to {models.config_path()})")
        if as_json:
            _out(cfg, True)
        return

    found = models.detect()
    cfg = models.config()
    data = {"servers": [b.as_dict() for b in found], "configured": cfg}
    if as_json:
        _out(data, True)
        return
    if not found:
        click.echo("\n  No local model server is running.\n")
        click.echo("  Optional — Agent Eyes works fully without one. What it adds is a")
        click.echo("  free second pair of eyes that describes images so Claude spends")
        click.echo("  no tokens looking at them.\n")
        click.echo("      brew install ollama && ollama serve")
        click.echo("      ollama pull llava        # 4.7GB, good descriptions")
        click.echo("      ollama pull moondream    # 1.7GB, fits anywhere\n")
        return
    click.echo("")
    for b in found:
        click.echo(f"  {b.label}  {b.base}")
        for m in b.models:
            mark = "👁" if models.is_vision(m) else "  "
            click.echo(f"     {mark} {m}")
    if cfg:
        click.echo("")
        for role, spec in cfg.items():
            click.echo(f"  {role}: {spec}")
    else:
        try:
            b, m = models.resolve()
            click.echo(f"\n  Will use {b.kind}:{m} for vision (auto-picked).")
        except models.ModelError as e:
            click.echo(f"\n  {e}")
    click.echo("")


@main.command("setup")
@click.option("--json", "as_json", is_flag=True,
              help="Report what is granted without opening anything.")
@click.option("--yes", is_flag=True, help="Do not wait for confirmation between panes.")
def setup_cmd(as_json, yes):
    """Grant the permissions Agent Eyes needs — one pane at a time, verified.

    This does not tell you where to click. It opens the exact settings pane,
    names the one row to switch on, then proves the permission works by using
    it. Only then does it move to the next.
    """
    if as_json:
        _out(perms.status(), True)
        return

    app = perms.host_app()
    click.echo(f"\n  Setting up Agent Eyes for {app}.\n")
    outstanding = []
    for step in perms.steps():
        ok, detail = step.check()
        if ok:
            click.echo(f"  ✓ {step.title} — already working ({detail})")
            continue
        click.echo(f"\n  → {step.title}")
        click.echo(f"    {step.why}")
        perms.open_pane(step.anchor)
        click.echo(f"\n    {step.action}")
        for attempt in range(1, 4):
            if not yes:
                click.confirm("    Done?", default=True, show_default=False)
            ok, detail = step.check()
            if ok:
                click.echo(f"    ✓ verified — {detail}")
                break
            if attempt < 3:
                click.echo(f"    Not live yet ({detail}). The pane is still open.")
                perms.open_pane(step.anchor)
        if not ok:
            outstanding.append(step.title)
            click.echo(f"\n    {perms.restart_hint(app)}")

    click.echo("")
    if outstanding:
        click.echo(f"  Still to go: {', '.join(outstanding)}.")
        click.echo("  Everything else works now — run `agent-eyes doctor` to see what.\n")
        sys.exit(EXIT_NEEDS_YOU)
    click.echo("  All set. `agent-eyes doctor` to see everything it can do.\n")


if __name__ == "__main__":
    main()
