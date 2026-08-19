# Capturing a page

## Choosing an intent

`--intent` sets the whole recipe. Getting it right is the difference between a
4-second answer and a 90-second one.

| Intent | Breakpoints | Themes | Components | States | Assets | Use when |
|---|---|---|---|---|---|---|
| `quick` | desktop | light | no | no | no | "what does this look like" |
| `default` | mobile, desktop | light | yes | no | yes | most asks |
| `design` | desktop | light, dark | yes | yes | no | "what's their design system" |
| `brand` | desktop | light | no | no | yes | "get their logo / palette / fonts" |
| `responsive` | mobile → wide | light, dark | no | no | no | "is it broken on mobile" |
| `clone` | mobile, desktop | light, dark | yes | yes | yes | "rebuild this page" |
| `full` | all | light, dark | yes | yes | yes | leave no stone unturned |

Override pieces of it directly:

```bash
agent-eyes see URL --breakpoint mobile --breakpoint wide
agent-eyes see URL --dark
agent-eyes see URL --out ./research --name competitor-a
```

Breakpoint sizes: `mobile` 390×844, `tablet` 834×1112, `desktop` 1440×900,
`wide` 1920×1080.

## What gets written

```
manifest.json   how_i_saw_this, read_this_first, summary, counts, plan, diagnostics
design.json     the design system (see design-system.md)
page.json       everything, including every asset URL that was found
screens/        <breakpoint>[-<theme>]-viewport.png and -full.png
                plus -full-readable-NN.jpg — downscaled, sliced, openable
components/     nav / hero / button / card / form / input / footer / modal /
                table / pricing / badge / avatar — cropped from the live page
states/         <component>-hover.png, <component>-focus.png
assets/         icons/ images/ logos/ fonts/
```

Before capturing, the page is settled: network idle, then an incremental scroll
to the bottom to trigger lazy-loaded images and on-scroll animations, then back
to the top. Content that only appears on scroll will be in the shot.

## Reading the output like an agent

1. `manifest.json → read_this_first.look_at` — open these images first.
2. `manifest.json → summary` — colours, fonts, spacing scale, token count, at a glance.
3. `design.json` — when you need exact values.
4. `components/` — when you need one piece rather than the whole page.
5. `page.json` — when you need an asset URL the downloader skipped.

## Pointing it somewhere other than the default

```bash
AGENT_EYES_HOME=/path/to/dir agent-eyes see URL     # moves everything
agent-eyes see URL --out ./captures                 # just this capture
```
