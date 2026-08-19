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

# IndexNow — tells Bing, Yandex and the rest that the page exists. No account,
# no dashboard; the key file next to the site is the whole proof of ownership.
key=$(ls docs/*.txt 2>/dev/null | grep -E '/[0-9a-f]{32}\.txt$' | head -1)
if [ -n "$key" ]; then
  name=$(basename "$key" .txt)
  curl -sS -X POST https://api.indexnow.org/indexnow \
    -H 'Content-Type: application/json; charset=utf-8' \
    -d '{"host":"jumpsy.github.io","key":"'"$name"'",
         "keyLocation":"https://jumpsy.github.io/agent-eyes/'"$name"'.txt",
         "urlList":["https://jumpsy.github.io/agent-eyes/"]}' \
    -o /dev/null -w '  indexnow: %{http_code}\n'
fi

echo
echo "  One thing left, and it needs a browser — GitHub has no API for it:"
echo "    · Settings → Social preview → upload docs/img/og.jpg"
echo
echo "  Google Search Console is already verified for jumpsy.github.io via"
echo "  docs/google470bab5cdf5e9d3a.html. Do not delete that file. If you"
echo "  forked this, replace it with your own and submit sitemap.xml there."
echo
