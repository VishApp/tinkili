#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
envdir="${TINKILI_TEST_ENV:-$PWD/.venv}"
if [[ ! -x "$envdir/bin/python" ]]; then
  uv venv --python 3.12 "$envdir"
fi
uv pip install --python "$envdir/bin/python" -r requirements-dev.txt
export TINKILI_MODE=local
unset K_SERVICE SARVAM_API_KEY RAZORPAY_TEST_KEY_ID RAZORPAY_TEST_KEY_SECRET
"$envdir/bin/ruff" check app tests ops
"$envdir/bin/python" app/assistant/encoder.py
"$envdir/bin/python" -m pytest -q --cov=app --cov-report=term
(cd web && npm ci --no-fund --no-audit && npm run build && npm test)
tmp="$(mktemp -d)"
server=""
cleanup(){
  if [[ -n "$server" ]]; then kill "$server" 2>/dev/null || true; fi
  rm -rf "$tmp"
}
trap cleanup EXIT
port="${TINKILI_TEST_PORT:-18285}"
base="http://127.0.0.1:$port"
if curl -fsS "$base/api/health" >/dev/null 2>&1; then
  echo "Test port $port is in use. Set TINKILI_TEST_PORT." >&2
  exit 1
fi
export TINKILI_DB="$tmp/qa.sqlite3"
"$envdir/bin/python" -m uvicorn app.main:app --host 127.0.0.1 --port "$port" --no-proxy-headers --no-access-log &
server=$!
for _ in {1..50}; do
  if curl -fsS "$base/api/health" >/dev/null 2>&1; then break; fi
  sleep .2
done
kill -0 "$server"
(cd web && npm run test:browser -- "$base" && npm run test:pickup -- "$base" && node tests/photos.mjs "$base" && node tests/discovery.mjs "$base" && node tests/market.mjs "$base" && node tests/counter-receipts.mjs "$base")
kill "$server"
wait "$server" || true
server=""
# A non-secret sentinel enables the microphone control. These checks must send zero clips.
TINKILI_INTERPRETER=offline SARVAM_API_KEY=disabled-for-mic-tests "$envdir/bin/python" -m uvicorn app.main:app --host 127.0.0.1 --port "$port" --no-proxy-headers --no-access-log &
server=$!
for _ in {1..50}; do
  if curl -fsS "$base/api/health" >/dev/null 2>&1; then break; fi
  sleep .2
done
kill -0 "$server"
(cd web && npm run test:mic -- "$base" && node tests/conversation.mjs "$base")
