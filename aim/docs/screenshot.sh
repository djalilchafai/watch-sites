#!/bin/sh
# Regenerate docs/screenshot.png from the fictional demo (needs Chromium or Chrome).
set -eu
app=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd -P)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
browser=$(command -v chromium || command -v chromium-browser || command -v google-chrome)
install -d -m 0700 "$work/aim-private"
install -m 0600 "$app/settings.example.json" "$work/aim-private/settings.json"
"$app/aim-cron.sh" "$work/aim-private" --demo >/dev/null 2>&1
"$browser" --headless=new --disable-gpu --hide-scrollbars --window-size=1200,760 \
  --virtual-time-budget=8000 --screenshot="$app/docs/screenshot.png" "file://$work/htdocs/aim/demo.html" 2>/dev/null
echo "$app/docs/screenshot.png"
