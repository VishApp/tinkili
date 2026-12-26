#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export TINKILI_MODE=local
export TINKILI_DB="${TINKILI_DB:-$PWD/tinkili.sqlite3}"
port="${PORT:-8185}"
if [[ ! -x .venv/bin/python ]]; then
  uv venv --python 3.12 .venv
fi
uv pip install --python .venv/bin/python -r requirements.txt
.venv/bin/python app/assistant/encoder.py
if [[ ! -f web/dist/index.html || "${REBUILD:-0}" == "1" ]]; then
  (cd web && npm ci --no-audit --no-fund && npm run build)
fi
set --
if [[ -n "${TINKILI_ENV_FILE:-}" ]]; then
  set -- --env-file "$TINKILI_ENV_FILE"
elif [[ -f .env ]]; then
  set -- --env-file .env
fi
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "$port" --no-proxy-headers --no-access-log "$@"
