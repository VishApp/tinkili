#!/bin/zsh
set -eu
cd "${0:A:h}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
url=http://127.0.0.1:8196
if curl --noproxy '*' -fsS --max-time 2 "$url/" 2>/dev/null | grep -q '<title>Tinkili Studio</title>'; then
  open "$url/"
  exit 0
fi
python3 studio.py &
proxy=$!
trap 'kill "$proxy" 2>/dev/null || true' EXIT
for attempt in {1..40}; do
  if curl --noproxy '*' -fsS --max-time 3 "$url/" 2>/dev/null | grep -q '<title>Tinkili Studio</title>'; then
    open "$url/"
    echo "Keep this window open while using Studio. Press Control-C to disconnect."
    wait "$proxy"
    exit 0
  fi
  kill -0 "$proxy" 2>/dev/null || exit 1
  sleep 1
done
echo "Studio did not start. Check the signed-in Google Cloud account."
exit 1
