#!/usr/bin/env bash
# The parts of a GitHub repo that live outside the files.
#
# Description, topics, homepage and social preview are what GitHub search and
# every link unfurl actually read — and none of them are in git. Run this once
# after the repo exists, and again whenever the pitch changes.
#
#   gh auth login && ./.github/repo-settings.sh

set -euo pipefail
repo="${1:-Jumpsy/agent-eyes}"

gh repo edit "$repo" \
  --description "Real vision for any AI agent. Screenshots it can actually look at, the design system read out of the live CSSOM, and every downloaded file checked before it is handed over — on any website, and on your own screen." \
  --homepage "https://jumpsy.github.io/agent-eyes/" \
  --enable-issues --enable-discussions --enable-wiki=false

# Topics are GitHub's own keywords. Twenty is the cap; these are the twenty
# somebody would actually type when looking for this.
gh repo edit "$repo" \
  --add-topic ai-agent \
  --add-topic screenshot \
  --add-topic computer-vision \
  --add-topic design-tokens \
  --add-topic web-scraping \
  --add-topic playwright \
  --add-topic browser-automation \
  --add-topic claude \
  --add-topic claude-code \
  --add-topic anthropic \
  --add-topic llm-agent \
  --add-topic agentic-ai \
  --add-topic mcp \
  --add-topic screen-capture \
  --add-topic macos \
  --add-topic python \
  --add-topic cli \
  --add-topic ui-design \
  --add-topic competitive-analysis \
  --add-topic vision-language-model

# GitHub Pages, served straight out of docs/ on main.
gh api -X POST "repos/$repo/pages" \
  -f "source[branch]=main" -f "source[path]=/docs" 2>/dev/null ||
  gh api -X PUT "repos/$repo/pages" -f "source[branch]=main" -f "source[path]=/docs"

echo
echo "  Two things left, both of which need a browser:"
echo "    · Settings → Social preview → upload docs/img/og.jpg"
echo "    · Submit https://jumpsy.github.io/agent-eyes/sitemap.xml"
echo "      to Google Search Console and Bing Webmaster Tools"
echo
