#!/usr/bin/env bash
# Run an image and require GET /health = 200 within a time limit (AC-1).
# Usage: scripts/smoke.sh <image> [host-port] [timeout-seconds]
set -euo pipefail
image="${1:?usage: scripts/smoke.sh <image> [port] [timeout]}"
port="${2:-8080}"
timeout="${3:-60}"
name="smoke-$(echo "$image" | tr -c 'a-zA-Z0-9' '-')$$"
vol="${name}-data"

cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; docker volume rm "$vol" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker run -d --name "$name" -p "127.0.0.1:${port}:8080" -v "${vol}:/data" "$image" >/dev/null
start=$(date +%s)
until curl -fsS "http://127.0.0.1:${port}/health" -o /tmp/health.json 2>/dev/null; do
  if (( $(date +%s) - start >= timeout )); then
    echo "FAIL $image: /health not 200 within ${timeout}s" >&2
    docker logs "$name" >&2 || true
    exit 1
  fi
  sleep 1
done
elapsed=$(( $(date +%s) - start ))
uid=$(docker exec "$name" id -u)
if [[ "$uid" == "0" ]]; then echo "FAIL $image runs as root" >&2; exit 1; fi
echo "OK $image: /health 200 in ${elapsed}s (limit ${timeout}s), uid=${uid}"
cat /tmp/health.json; echo
