#!/usr/bin/env bash
# make demo: the gateway on API_PORT and the dashboard on WEB_PORT. Ctrl-C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."
API_PORT="${API_PORT:-8401}"
WEB_PORT="${WEB_PORT:-3401}"
for port in "$API_PORT" "$WEB_PORT"; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "port $port is in use. Stop that process or run: make demo API_PORT=... WEB_PORT=..." >&2
    exit 1
  fi
done
.venv/bin/python -m uvicorn routewise.app:app --host 127.0.0.1 --port "$API_PORT" &
API_PID=$!
(cd web && API_URL="http://127.0.0.1:$API_PORT" npx next dev -p "$WEB_PORT") &
WEB_PID=$!
trap 'kill $API_PID $WEB_PID 2>/dev/null; pkill -P $WEB_PID 2>/dev/null; wait 2>/dev/null' EXIT INT TERM
echo "gateway   http://127.0.0.1:$API_PORT/v1/chat/completions  (key: rw-demo-console)"
echo "dashboard http://localhost:$WEB_PORT/app"
wait
