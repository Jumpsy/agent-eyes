---
name: agent-eyes
description: >
  MUST USE when the task involves what something LOOKS like, not just what it
  says — "clone this landing page", "what font/colours does X use", "match this
  design", "rebuild this UI", "is my site broken on mobile", "what does this
  page look like", "get their logo/icons/screenshots".

  Also MUST USE when the user shares a URL and wants the design, layout,
  component structure, spacing, or assets — not the article text.

  Also MUST USE to download files from the web — images, PDFs, fonts,
  archives, anything — because every file it downloads is inspected afterwards
  for executables in disguise, script-bearing SVGs, macro documents, and
  archive traversal, instead of being handed over unchecked.

  Also MUST USE for anything on the user's own screen: "what's on my screen",
  "look at this window", "read this app", or any desktop step a headless
  browser cannot reach.

  Gives the agent real vision: screenshots at every breakpoint and theme,
  design tokens read from the live CSSOM (never guessed from pixels),
  component crops, hover/focus states, and downloaded images/icons/logos/fonts.

  NOT for: reading article text (use a text fetcher — this is heavier);
  posting, buying, or any write action on someone's site; clicking or typing
  anywhere (this skill only looks — the `spooky` command acts, if installed).
metadata:
  openclaw:
    homepage: https://github.com/Jumpsy/agent-eyes
---

# Agent Eyes — real vision for the agent

You can read the internet. You cannot see it. This skill closes that gap.

## The one rule that matters

**Never reason about a design from JSON alone.** Every capture writes a
`read_this_first.look_at` list. Those are image files. Open them with your
file-reading tool and actually look before you describe, clone, or critique
anything. The JSON tells you the exact values; the image tells you whether you
understood the page. You need both, in that order.

## Look at a web page

```bash
agent-eyes see https://example.com --intent design
```

Pick the intent to match the ask — it decides breakpoints, themes, whether
components get cropped, and whether assets get downloaded:

| The user wants | `--intent` | You get |
|---|---|---|
| "what does this look like" | `quick` | Desktop shot, colours, fonts. Fast. |
| "rebuild / clone this" | `clone` | Every breakpoint, components, states, all assets |
| "match their brand" | `brand` | Logos, icons, palette, typography, fonts |
| "what's their design system" | `design` | Tokens, spacing scale, radii, shadows, components |
| "does it work on mobile" | `responsive` | Mobile → wide, both themes |
| everything | `full` | All of the above. Slow, thorough. |

Output lands in `~/.agent-eyes/captures/<site>/`:

```
manifest.json     start here — how it was seen, what to look at, summary
design.json       the design system: colours, type, spacing, radii, shadows, tokens
page.json         raw extraction, including spacingRaw and every asset URL
screens/          *-viewport.png, *-full.png, *-full-readable-NN.jpg  ← open these
components/       nav, hero, button, card, form, footer... cropped individually
states/           hover and focus captures
assets/           icons/ images/ logos/ fonts/ — real downloaded files
```

Full-page shots are often 2880×20000+. **Open the `-readable-NN.jpg` slices**,
not the raw PNG — same page, downscaled and cut into panels you can actually
take in. `manifest.json → read_this_first.look_at` already names the right ones.

## Read the design system, don't eyeball it

`design.json` is measured from the live CSSOM, so the values are exact:

- `colors.all / background / text / border` — hex, ranked by how much of the
  page they cover, with the roles they play
- `typography.families / sizes / weights / lineHeights / fontFaces`
- `spacing` — the frequency-ranked scale the design is really built on
  (`spacingRaw` keeps the unfiltered sub-pixel truth if you need it)
- `radii`, `shadows`, `borders`, `gradients`, `transitions`, `zIndexes`
- `customProperties` — the site's own declared tokens, the closest thing to
  reading their design file. Recovered even from cross-origin stylesheets.

When you clone a UI, take values from here. Do not sample colours off a
screenshot — anti-aliasing and image compression will lie to you.

## Look at the user's screen

For anything a headless browser cannot reach — a native app, a logged-in
desktop session, a thing the user is pointing at:

```bash
agent-eyes screen                        # whole screen
agent-eyes screen --window               # user clicks the window to capture
agent-eyes screen --region 0,0,1200,800  # a specific rectangle
agent-eyes screen --grid                 # adds a labelled coordinate overlay
agent-eyes doctor                        # what this machine can actually do
```

`--grid` writes a second copy with labelled x,y gridlines, so a position can be
read off the image instead of guessed at.

Agent Eyes only looks — it has no way to click or type. Acting on what it sees
is a separate tool: [Spooky Action](https://github.com/Jumpsy/spooky-action),
installed as `spooky`. Check with `agent-eyes doctor`; if it is there, prefer
`spooky press` over coordinates, because it presses the *element* rather than a
pixel that may have moved since the screenshot.

```bash
agent-eyes screen --grid        # see it
spooky tree Safari              # what is actually pressable
spooky press Safari 27          # act on it
```

Always screenshot again after acting, to confirm what actually happened.

## Download anything — then check it

```bash
agent-eyes get https://example.com/pack.zip --out ./assets
agent-eyes scan ./assets            # check files already on disk
```

Downloads escalate the same way captures do: plain fetch first, a real browser
session if the host refuses. **Every file is inspected before it is reported** —
real type vs claimed type, executable content, script-bearing SVG/HTML/PDF,
office macros, archive path traversal, decompression bombs, and clamav when the
machine has it. Dangerous files are renamed `.quarantined` and stripped of
execute permission rather than deleted.

`see` checks its own downloaded assets too — `manifest.json →
downloaded_files_checked`.

**Always tell the user the check happened and what it found.** "Downloaded 3
files" leaves them assuming it was checked. Exit 1 means something dangerous
was found: lead with that, not with "done". Details in
[references/downloads.md](references/downloads.md).

## Never say "I can't"

This is the point of the tool. When a page fights back, Agent Eyes climbs an
access ladder by itself — stealth browser → Cloudflare solving → real Chrome →
a persistent profile → attaching to a browser you already have open → asking
the user to clear one gate in a visible window.

So do not tell the user a site is inaccessible. Escalate:

```bash
agent-eyes see URL --headed        # watch it happen
agent-eyes see URL --hybrid        # window opens, user clears the gate, capture continues
agent-eyes see URL --cdp http://localhost:9222   # attach to their logged-in browser
```

If every rung is exhausted, the tool exits **75** with
`{"status": "needs_you", ...}`. **That is not a failure and must never be
reported as one.** It carries a `suggestion` — relay it as one concrete thing
the user can do, and offer the hybrid path. A capture the user helped with is a
success.

Never fabricate what a page looks like because access was hard. Either you saw
it, or you say exactly which rung stopped you and what would get past it.

## Check the capture before you trust it

A challenge page returns HTTP 200 all day long. Agent Eyes verifies it got the
real page, and records how in `manifest.json → how_i_saw_this`. Before drawing
conclusions, glance at `diagnostics`:

- `styleSheetsBlocked` vs `stylesheetsRecovered` — how much of the token layer
  was cross-origin and whether it was recovered out-of-band
- `visibleElements` — a near-empty page means you were served a wall, not a site

## Detailed references

- [references/capture.md](references/capture.md) — intents, breakpoints, themes, output layout
- [references/design-system.md](references/design-system.md) — reading tokens, cloning a UI faithfully
- [references/access.md](references/access.md) — the ladder, hybrid handoff, exit 75
- [references/screen.md](references/screen.md) — desktop capture, grid targeting, input control
- [references/downloads.md](references/downloads.md) — downloading files and checking what arrived
