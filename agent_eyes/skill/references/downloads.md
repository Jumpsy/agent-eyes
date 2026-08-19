# Downloading files, and checking them afterwards

```bash
agent-eyes get URL [URL ...] --out ./somewhere
agent-eyes scan ./somewhere          # check files that are already on disk
agent-eyes scan ./one-file.zip
```

Anything: images, PDFs, fonts, archives, datasets, installers. If a plain fetch
is refused, it retries from inside a real browser session, so hosts that only
serve to browsers still work. If both fail you get exit **75** and a suggestion
— relay it, do not report the file as impossible.

## The rule: never hand over an unchecked file

Every file `agent-eyes get` produces has already been inspected, and `see`
inspects the assets it downloads too (`manifest.json →
downloaded_files_checked`). Report the result. A user who is told "downloaded"
with no mention of checking will reasonably assume it was checked, and that
assumption is the whole risk.

What gets checked, by reading the bytes — never by opening or running the file:

- **Real type vs claimed type.** `logo.png` whose bytes are a Mach-O, ELF, or
  Windows executable is the single most important catch here.
- **Executable content**, by signature or by extension (`.exe`, `.dmg`, `.pkg`,
  `.jar`, `.scr`, `.ps1`, `.app`, ...).
- **SVG carrying `<script>`**, event handlers, external entities, or
  `javascript:` links. SVG is markup, not a picture — a malicious one runs when
  rendered in a browser.
- **HTML served where an asset was expected** — usually a block page or a 404
  wearing the wrong name, which is also why an "image" sometimes will not open.
- **PDFs with active content** — `/JavaScript`, `/Launch`, `/EmbeddedFile`,
  `/RichMedia`.
- **Office macros** — a `vbaProject.bin` inside a docx/xlsm.
- **Archives**: entries with `..` or absolute paths that write outside the
  directory you extract into, and decompression bombs.
- **clamav**, when the machine has it installed. It is used if present and never
  required — say which applied.

Every file also gets a `sha256`, so it can be looked up or verified later.

## What happens to a dangerous file

It is **not deleted** — deciding is the user's call, and destroying evidence
helps nobody. It is made inert:

- renamed to `<name>.quarantined`, so nothing opens it by habit
- permissions dropped to `0600` and execute bits cleared
- tagged with the macOS quarantine attribute, the same flag a browser download
  carries, so Gatekeeper treats it accordingly

`--keep-dangerous` skips the neutralising and reports only. Use it when the
user explicitly wants the file as-is — for malware analysis, for instance — and
say plainly that it was left armed.

## Exit codes

| Code | Meaning | What to say |
|---|---|---|
| 0 | Downloaded and clean (or caution-level notes) | Report the notes |
| 1 | Something dangerous was found | Lead with that, not with "done" |
| 75 | Could not reach it — needs a human step | Relay the suggestion; offer `--hybrid` |

## Reporting it

Good: "Downloaded 3 files to ./assets — checked all three: two clean PNGs, and
the PDF carries embedded JavaScript, so open it with JS disabled."

Bad: "Downloaded the files." (Checked or not? The user cannot tell.)

Bad: "This file is safe." You checked it against known-dangerous shapes; that is
not the same as a guarantee. Say what was checked and what was found.
