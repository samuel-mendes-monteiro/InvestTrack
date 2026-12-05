#!/bin/sh
# Renders architecture.html into docs/architecture.pdf with headless Chrome.
set -eu
here="$(cd "$(dirname "$0")" && pwd)"
chrome="${CHROME:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}"
"$chrome" --headless=new --disable-gpu --no-pdf-header-footer \
  --print-to-pdf="$here/../architecture.pdf" "file://$here/architecture.html"
