#!/usr/bin/env bash
# Agent Eyes — clone, run this, done.
#
# It builds into a virtualenv inside this folder, so nothing touches your
# system Python and deleting the folder uninstalls it completely.

set -euo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$here"

say() { printf '\n  %s\n' "$*"; }
ok()  { printf '  ✓ %s\n' "$*"; }

say "Agent Eyes"

# ---------------------------------------------------------------- python
python=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1; then
    if "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)'; then
      python="$c"; break
    fi
  fi
done
if [ -z "$python" ]; then
  say "Needs Python 3.10 or newer, and I could not find one."
  say "On a Mac:  brew install python@3.12"
  exit 1
fi
ok "$($python -V)"

# ---------------------------------------------------------------- venv
if [ ! -x .venv/bin/python ]; then
  "$python" -m venv .venv
fi
# A venv made by uv (or with --without-pip) has no pip in it. Put one there
# rather than failing, and only start over if even that will not work.
if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
  .venv/bin/python -m ensurepip --upgrade >/dev/null 2>&1 || true
fi
if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
  say "Rebuilding the virtualenv — the one here has no pip."
  rm -rf .venv
  "$python" -m venv .venv
fi
.venv/bin/python -m pip install --quiet --upgrade pip
ok "virtualenv ready"

say "Installing (this pulls a browser engine, so give it a minute)…"
.venv/bin/python -m pip install --quiet -e .
ok "agent-eyes installed"

# ---------------------------------------------------------------- browser
.venv/bin/agent-eyes install-browsers >/dev/null 2>&1 && ok "browser engine ready" || true

# ---------------------------------------------------------------- skill
# Claude Code reads skills out of ~/.claude/skills. A symlink rather than a
# copy, so the skill is whatever this checkout says it is — including after a
# git pull, and including gone after ./uninstall.sh.
skills="$HOME/.claude/skills"
if [ -d "$HOME/.claude" ]; then
  mkdir -p "$skills"
  target="$skills/agent-eyes"
  if [ -e "$target" ] && [ ! -L "$target" ]; then
    say "Left $target alone — something is already there that is not our symlink."
  else
    ln -sfn "$here/agent_eyes/skill" "$target"
    ok "skill linked into ~/.claude/skills — Claude Code will pick it up next start"
  fi
fi

# ---------------------------------------------------------------- shortcut
mkdir -p "$HOME/.local/bin"
ln -sf "$here/.venv/bin/agent-eyes" "$HOME/.local/bin/agent-eyes"
ok "agent-eyes linked into ~/.local/bin"

case ":$PATH:" in
  *":$HOME/.local/bin:"*) ;;
  *) say "Add this to your shell profile so \`agent-eyes\` works anywhere:"
     printf '\n      export PATH="$HOME/.local/bin:$PATH"\n' ;;
esac

say "Done. Two things worth running now:"
printf '\n      agent-eyes doctor    what this machine can see and do\n'
printf '      agent-eyes setup     grant Screen Recording — the one permission it needs\n\n'
