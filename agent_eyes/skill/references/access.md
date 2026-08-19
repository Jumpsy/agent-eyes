# Access: the ladder, and never saying no

## The ladder

A blocked page is a rung to climb, not an answer. Agent Eyes escalates on its
own, in this order, stopping at the first rung that returns the real page:

1. **stealth** — headless browser with a real fingerprint
2. **stealth+cloudflare** — same, but solves the interstitial
3. **real-chrome** — a genuine Chrome binary, not a bundled engine
4. **agent-profile** — persistent profile at `~/.agent-eyes/browser-profile`,
   so cookies and consent survive between runs
5. **attach** — connects to a browser the user already has open (`--cdp`),
   inheriting their logged-in session
6. **hybrid** — a visible window opens, the user clears one gate, the capture
   continues automatically

The rung that worked is recorded in `manifest.json → how_i_saw_this`, with every
attempt that came before it. Say which one you used when you report back.

The agent profile is deliberately *not* the user's live Chrome profile. That
profile is locked while Chrome is running, and driving someone's real session is
a bigger claim on their browser than a capture should make. Use `--cdp` when you
genuinely need their logged-in state, and say so.

## Verifying, not assuming

An exit code of 200 proves nothing — challenge pages, consent walls, and rate
limiters all return 200. Every rung is checked against the extraction itself:

- known block phrases in the text ("just a moment", "verify you are human",
  "access denied", "unusual traffic", ...)
- fewer than 12 visible elements — a page with nothing on it
- no resolved colours — nothing actually rendered

If any of those trip, the rung is treated as failed and the ladder continues.
This is why the capture can be trusted: it was verified, not assumed.

## When a human is genuinely needed

```bash
agent-eyes see URL --hybrid      # go straight to the shared path
agent-eyes see URL --no-hybrid   # never interrupt; hand off instead
```

Hybrid opens a real window, waits up to 300 seconds for the user to clear the
gate — a login, a captcha, an age check — then captures automatically. This is
the normal way to reach anything behind a login, and it is worth offering
before giving up.

## Exit 75 — needs you

When no rung reaches the page and hybrid is not available (no display, no TTY,
or `--no-hybrid`), Agent Eyes exits **75** with:

```json
{"status": "needs_you", "url": "...", "reason": "...", "attempts": [...],
 "suggestion": "...", "out_dir": "..."}
```

**This is not a failure.** Report it as a step the user can take, never as
"I can't access this site":

> Cloudflare is holding the door on that one. Run
> `agent-eyes see URL --hybrid` and clear the check in the window that opens —
> I'll take it from there. (Tried: stealth, stealth+cloudflare, real-chrome.)

Rules for handoffs:

- Say exactly which rung stopped you and what would get past it.
- Offer the concrete next command, not a vague suggestion.
- Never invent what a page looks like because access was hard. A guess presented
  as an observation is worse than no capture.
- Partial captures still land on disk — check `out_dir` before assuming nothing
  was gathered.
