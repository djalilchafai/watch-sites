#!/bin/sh
# Regenerate docs/screenshot.png from the fictional example (needs Chromium or Chrome).
set -eu
app=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
browser=$(command -v chromium || command -v chromium-browser || command -v google-chrome)
install -d -m 0700 "$work/amw-private"
install -m 0600 "$app/settings.example.json" "$work/amw-private/settings.json"
"$app/amw-cron.sh" "$work/amw-private" >/dev/null
"$browser" --headless=new --disable-gpu --hide-scrollbars --window-size=1200,310 \
  --virtual-time-budget=8000 --screenshot="$app/docs/screenshot.png" "file://$work/htdocs/amw/index.html" 2>/dev/null
echo "$app/docs/screenshot.png"
