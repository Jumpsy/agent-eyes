# Changelog

Notable changes, newest first. Dates are the day the work landed.

## Unreleased

### Split in two

- The half that *acts* on a Mac — accessibility-layer input, the drawn pointer,
  the screen-edge glow, the pause bar, the handoff lock — moved to its own
  project, [Spooky Action](https://github.com/Jumpsy/spooky-action). Agent Eyes
  sees; Spooky Action acts. They are separate because plenty of people want an
  agent that can look at a website without one that can touch their machine,
  and bundling them means asking for a permission you never wanted to grant.
- `agent-eyes doctor` detects Spooky Action and tells you which half you have.
- Gone from this repo: `agent-eyes hands`, `control`, `pause`, `resume`,
  `config`, `click`, `type`, `key`. Everything they did lives on under `spooky`.
- Agent Eyes now asks for exactly one permission, Screen Recording. The input
  functions were removed outright rather than left unused, so the claim that it
  cannot touch your machine is enforced by there being no code to do it.

### Local models

- `agent-eyes describe` — a model on your machine looks at images and hands back
  a paragraph, so Claude spends tokens on the summary instead of the pixels.
- `agent-eyes models` — see what is available and pick one. Ollama is offered,
  never required, and never asked about twice.

### Video

- `agent-eyes record` and `agent-eyes frames` — for anything a still cannot
  hold.

### Downloads

- `agent-eyes get` and `agent-eyes scan` — what a file really is versus what it
  claimed to be, executables in disguise, script inside SVG, macro documents,
  archives that write outside the folder, plus clamav when present. Anything
  dangerous is renamed `.quarantined` and stripped of execute permission rather
  than deleted.

### Getting in and out

- `./install.sh` — clone the repo, run it, done. Everything lands in a
  virtualenv inside the folder, so nothing touches your system Python.
- `./uninstall.sh` — shows you what it will delete, waits for a yes, then names
  each thing as it goes. The browser engines are their own question, because
  that cache is shared with anything else here that uses Playwright. Leaving
  should be as easy as arriving.
- `agent-eyes setup` opens each permission pane itself, names the row to tick,
  and waits until it sees you accept it before moving on.

### Fixed

- The permission probe moved the pointer 9 pixels to test it. macOS coalesces a
  warp that small into nothing — cliclick exits 0 and the pointer never moves —
  so a granted permission reported as denied, sending people to a settings pane
  with nothing left to do on it. It steps 60 pixels now.

## 0.1.0

- First cut: `agent-eyes see` — screenshots at every breakpoint and theme,
  design tokens out of the live CSSOM, assets, component crops, UI states.
- The ladder: stealth browser → Cloudflare solving → real Chrome → persistent
  profile → attaching to a browser you already have open → a shared path where
  you clear one gate. Every rung verified against the extraction, because a
  challenge page returns HTTP 200 all day long.
- Exit 75 with a concrete suggestion when it truly needs you — a handoff, not a
  failure.
