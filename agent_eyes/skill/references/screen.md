# Seeing and driving the user's screen

For anything a headless browser cannot reach: native apps, logged-in desktop
sessions, an installer, a thing the user is pointing at right now.

```bash
agent-eyes doctor        # what this machine can actually do, verified not assumed
```

`doctor` launches the browser engine rather than trusting that an import
succeeded, and reports which permissions are missing with the exact fix. Run it
before telling the user something is unavailable.

## Capturing

```bash
agent-eyes screen                          # everything
agent-eyes screen --display 2              # one display
agent-eyes screen --region 0,0,1200,800    # x,y,w,h
agent-eyes screen --window                 # user clicks the window to capture
agent-eyes screen --delay 3                # time to switch apps first
agent-eyes screen --no-cursor              # hide the pointer
agent-eyes screen --out /path/shot.png
```

The cursor is included by default — it shows where the user is pointing, which
is usually the thing they are asking about.

## Locating things accurately

Do not guess coordinates from a screenshot. Overlay a labelled grid and read the
target's position off it:

```bash
agent-eyes screen --grid --grid-step 100
agent-eyes grid /path/to/existing.png --grid-step 50
```

## Acting on it

Agent Eyes cannot click or type — that is deliberate, and it is a separate
tool: [Spooky Action](https://github.com/Jumpsy/spooky-action), the `spooky`
command. `agent-eyes doctor` says whether it is installed.

```bash
spooky tree Safari             # indexed list of what is pressable
spooky press Safari 27         # press element 27, cursor never moves
spooky type Safari 12 "hello"
```

Prefer that over coordinates whenever the element is exposed: it presses the
element rather than a pixel, so a sheet that shifted between the screenshot and
the action still gets the right target. Coordinate clicking exists as
`spooky real click`, and it borrows the user's cursor — treat it as the
fallback it is.

**Screenshot again after every action.** Confirm what happened rather than
assuming it landed. If the screen did not change, say so instead of continuing
to act blind.

## Permissions

Screen capture needs Screen Recording. That is the only permission Agent Eyes
needs — it never asks for Accessibility, because it never sends input. (Spooky
Action does, and asks for it itself.) When the permission is missing, the error
carries the exact path to fix it — relay that, rather than reporting a generic
failure.

## Working with the user, not around them

Desktop control is shared ground. The user is sitting there.

- Say what you are about to click before you click it.
- Never click through a confirmation dialog on the user's behalf unless they
  asked for exactly that.
- For anything destructive, irreversible, or outward-facing — sending, deleting,
  purchasing, posting — take the screenshot, describe what you see, and let them
  press the button.
