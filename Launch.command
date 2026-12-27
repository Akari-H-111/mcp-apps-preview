#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if curl -qfsS --max-time 1 http://127.0.0.1:8912/api/server 2>/dev/null | grep -q '"demo": true'; then
  open http://127.0.0.1:8912/
  exit 0
fi
exec python3 -B -m mcp_apps_preview serve --demo --port 8912 --open
