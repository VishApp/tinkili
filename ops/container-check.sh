#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
arch="$(docker info --format '{{.Architecture}}')"
case "$arch" in
  aarch64|arm64) web=linux/arm64 ;;
  *) web=linux/amd64 ;;
esac
docker build --platform linux/amd64 --build-arg WEB_PLATFORM="$web" -t tinkili:review .
id="$(docker run --platform linux/amd64 --network none --detach --read-only --tmpfs /tmp:rw,noexec,nosuid,size=32m tinkili:review)"
trap 'docker rm -f "$id" >/dev/null 2>&1 || true' EXIT
docker exec -i "$id" python - <ops/smoke.py
if docker run --platform linux/amd64 --network none --rm -e K_SERVICE=tinkili tinkili:review python -c "from app.platform.auth import validate_config; validate_config()" >/dev/null 2>&1; then
  echo "Cloud mode started without deployment configuration" >&2
  exit 1
fi
echo "PASS · cloud startup rejected missing settings"
