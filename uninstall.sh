#!/usr/bin/env bash
# Agent Eyes — the exit. One command, and it is like it was never here.
#
# Uninstallers usually leave three things behind: a state directory nobody
# mentions, a symlink on your PATH, and a few hundred megabytes of browser
# engine. This removes all three and tells you exactly what it removed.

set -uo pipefail

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
home="${AGENT_EYES_HOME:-$HOME/.agent-eyes}"
link="$HOME/.local/bin/agent-eyes"
skill="$HOME/.claude/skills/agent-eyes"

yes=0
for a in "$@"; do [ "$a" = "--yes" ] || [ "$a" = "-y" ] && yes=1; done

say()  { printf '\n  %s\n' "$*"; }
# Read the answer from the terminal, not from stdin — this script gets piped
# often enough (curl | bash, ssh, CI) that stdin is frequently not a person.
# If there is no terminal at all, fall back to stdin rather than hanging.
ask()  { reply=""
         # /dev/tty exists even with no controlling terminal — it just fails to
         # open — so try the read itself rather than testing the file.
         read -r reply 2>/dev/null < /dev/tty || read -r reply 2>/dev/null || reply=""; }
gone() { printf '  ✓ removed %s\n' "$*"; }
kept() { printf '  · %s\n' "$*"; }

say "Removing Agent Eyes."
printf '\n  This will delete:\n'
[ -d "$home"       ] && printf '    %s\n' "$home  (captures, settings, browser profile)"
[ -d "$here/.venv" ] && printf '    %s\n' "$here/.venv  (the Python install)"
[ -L "$link"       ] && printf '    %s\n' "$link"
[ -L "$skill"      ] && printf '    %s\n' "$skill  (the Claude Code skill)"
printf '\n  It will NOT touch this folder itself, or any captures you moved elsewhere.\n'

if [ -d "$home" ]; then
  size="$(du -sh "$home" 2>/dev/null | cut -f1 | tr -d ' ')"
  captures="$(find "$home/captures" -maxdepth 1 -mindepth 1 -type d 2>/dev/null | wc -l | tr -d ' ')"
  [ "${captures:-0}" -gt 0 ] &&
    printf '\n  Heads up: %s holds %s captures (%s). Copy anything you want first.\n' \
      "$home/captures" "$captures" "${size:-?}"
fi

if [ "$yes" -eq 0 ]; then
  printf '\n  Go ahead? [y/N] '
  ask
  case "$reply" in [yY]*) ;; *) say "Left everything alone."; exit 0 ;; esac
fi

echo ""

if [ -d "$home" ]; then rm -rf "$home" && gone "$home"; fi

# Only our own symlink. Two checkouts, or a pip install elsewhere, and blindly
# deleting this breaks the one you kept.
if [ -L "$link" ]; then
  points_at="$(readlink "$link")"
  case "$points_at" in
    "$here"/*) rm -f "$link" && gone "$link" ;;
    *) kept "left $link alone — it points at $points_at, not this folder" ;;
  esac
elif [ -e "$link" ]; then
  kept "left $link alone — it is a real file, not our symlink"
fi

if [ -L "$skill" ]; then
  points_at="$(readlink "$skill")"
  case "$points_at" in
    "$here"/*) rm -f "$skill" && gone "$skill" ;;
    *) kept "left $skill alone — it points at $points_at, not this folder" ;;
  esac
elif [ -e "$skill" ]; then
  kept "left $skill alone — it is a real directory, not our symlink"
fi

if [ -d "$here/.venv" ]; then rm -rf "$here/.venv" && gone "$here/.venv"; fi

# Playwright's browser engines live outside the venv and are the largest thing
# this ever put on your disk — usually more than everything else combined. But
# that cache is shared: anything else on this machine using Playwright is using
# the same folder, so this is its own question with its own answer.
pw="$HOME/Library/Caches/ms-playwright"
if [ -d "$pw" ]; then
  pwsize="$(du -sh "$pw" 2>/dev/null | cut -f1 | tr -d ' ')"
  say "The browser engines are $pwsize, in $pw."
  printf '  That cache is shared with anything else here that uses Playwright.\n'
  if [ "$yes" -eq 1 ]; then
    kept "left the browser engines alone — remove them with: rm -rf \"$pw\""
  else
    printf '\n  Remove them too? [y/N] '
    ask
    case "$reply" in
      [yY]*) rm -rf "$pw" && gone "$pw ($pwsize)" ;;
      *)     kept "left the browser engines alone — remove them later with: rm -rf \"$pw\"" ;;
    esac
  fi
fi

say "Done. To remove the last of it:"
printf '\n      rm -rf "%s"\n\n' "$here"
