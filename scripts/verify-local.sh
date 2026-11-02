#!/usr/bin/env bash
# verify-local.sh: run gvs-core-bot's checks locally and print a Markdown "Local verification" block.
# Usage: scripts/verify-local.sh [--allow-missing] [-h]
# Env:   GVS_E2E_REQUIRED=1   the Playwright e2e suite must run: missing pytest/playwright/chromium is a FAIL
#                             (even with --allow-missing) and the suite fails instead of skipping
#        PYTHON=python3       interpreter with requirements-dev.txt installed (default: .venv/bin/python if present)
#        VERIFY_SKIP="semgrep"  checks to skip (first word or full label); reason: VERIFY_SKIP_REASON
# Rows:  ruff check, ruff format --check, pytest unit (everything but tests/e2e), Playwright e2e
#        (desktop + mobile, stub LLM), docker build, mcp-e2e (both SKIP under --allow-missing without Docker), gitleaks, semgrep.
# Exit:  non-zero if any check FAILs, a required tool is MISSING (without --allow-missing), or the tree is dirty.
# Same row/flag conventions as gvs-factory scripts/verify-local.sh and the bot repos' scripts/verify-local.sh.
set -u

ALLOW_MISSING=0
for arg in "$@"; do
  case "$arg" in
    --allow-missing) ALLOW_MISSING=1 ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "unknown argument: $arg" >&2; exit 2 ;;
  esac
done

ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || { echo "not a git repository" >&2; exit 2; }
cd "$ROOT" || exit 2
PY=${PYTHON:-}
if [ -z "$PY" ]; then if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi; fi
read -r -a SKIPS <<<"${VERIFY_SKIP:-}"
SKIP_REASON=${VERIFY_SKIP_REASON:-not part of this run}
LOG_DIR=$(mktemp -d "${TMPDIR:-/tmp}/verify-local.XXXXXX")
ROWS=()
FAILED=0
E2E_REQUIRED=${GVS_E2E_REQUIRED:-0}

have() { command -v "$1" >/dev/null 2>&1; }
add_row() { ROWS+=("| \`$1\` | $2 | $3 |"); }
log_name() { printf '%s' "$1" | tr -c 'A-Za-z0-9._-' '_' | cut -c1-60 | tr -d '\n'; printf -- '-%08x' "$(printf '%s' "$1" | cksum | awk '{print $1}')"; }
skip() { add_row "$1" "SKIP ($2)" "0s"; }
run() {
  local label=$1; shift
  local k start rc logf
  for k in "${SKIPS[@]}"; do
    if [ "$k" = "${label%% *}" ] || [ "$k" = "$label" ]; then skip "$label" "$SKIP_REASON"; return 0; fi
  done
  logf="$LOG_DIR/$(log_name "$label").log"
  start=$(date +%s)
  "$@" >"$logf" 2>&1
  rc=$?
  if [ $rc -eq 0 ]; then add_row "$label" PASS "$(( $(date +%s) - start ))s"
  else add_row "$label" "FAIL (exit $rc, log $logf)" "$(( $(date +%s) - start ))s"; FAILED=1; fi
  return $rc
}
# missing <label> <why> [required]: SKIP under --allow-missing unless required, else FAIL
missing() {
  if [ $ALLOW_MISSING -eq 1 ] && [ "${3:-}" != required ]; then add_row "$1" "SKIP (MISSING: $2, allowed)" "0s"
  else add_row "$1" "FAIL (MISSING: $2)" "0s"; FAILED=1; fi
}
py_has() { "$PY" -c "import $1" >/dev/null 2>&1; }

if [ -n "$(git status --porcelain)" ]; then TREE="DIRTY (uncommitted changes; results do not match the head SHA)"; DIRTY=1; else TREE="clean"; DIRTY=0; fi

# 1. Lint
if py_has ruff || have ruff; then
  RUFF=("$PY" -m ruff); py_has ruff || RUFF=(ruff)
  run "ruff check ." "${RUFF[@]}" check .
  run "ruff format --check ." "${RUFF[@]}" format --check .
else missing "ruff check ." "ruff not installed"; fi

# 2. Unit tests
UNIT_LABEL="pytest --ignore=tests/e2e (unit)"
if ! py_has pytest; then missing "$UNIT_LABEL" "pytest not installed for $PY"
elif run "$UNIT_LABEL" "$PY" -m pytest -q -p no:cacheprovider --ignore=tests/e2e; then
  last=$(grep -E '[0-9]+ (passed|failed)' "$LOG_DIR/$(log_name "$UNIT_LABEL").log" | tail -1 | tr -d '=' | sed 's/^ *//;s/ in [0-9.]*s.*$//')
  ROWS[-1]=${ROWS[-1]/| PASS |/| PASS ($last) |}
fi

# 3. Playwright e2e, stub LLM, desktop + mobile
E2E_LABEL="pytest tests/e2e (Playwright, stub LLM, desktop + mobile)"
REQ=""; [ "$E2E_REQUIRED" = 1 ] && REQ=required
if ! py_has pytest || ! py_has playwright; then
  missing "$E2E_LABEL" "pytest/playwright not installed for $PY" $REQ
elif run "$E2E_LABEL" env GVS_E2E_REQUIRED="$E2E_REQUIRED" "$PY" -m pytest tests/e2e -q -p no:cacheprovider -rs; then
  last=$(grep -E '[0-9]+ (passed|failed|skipped)' "$LOG_DIR/$(log_name "$E2E_LABEL").log" | tail -1 | tr -d '=' | sed 's/^ *//;s/ in [0-9.]*s.*$//')
  ROWS[-1]=${ROWS[-1]/| PASS |/| PASS ($last) |}
fi

# 4. Docker image build
if have docker && docker info >/dev/null 2>&1; then
  run "docker build -t core-bot:verify ." docker build -q -t core-bot:verify .
else
  why="docker not installed"; have docker && why="docker daemon not reachable"
  missing "docker build -t core-bot:verify ." "$why"
fi

# 4b. MCP e2e against the image (official MCP client, all 3 modes; same as `make mcp-e2e`)
MCP_LABEL="mcp-e2e (scripts/mcp_e2e.py --image core-bot:verify)"
if have docker && docker info >/dev/null 2>&1; then
  run "$MCP_LABEL" "$PY" scripts/mcp_e2e.py --image core-bot:verify --bot tests/fixtures/sample-bot
else
  why="docker not installed"; have docker && why="docker daemon not reachable"
  missing "$MCP_LABEL" "$why"
fi

# 5. Repo-wide security scans
if have gitleaks; then run "gitleaks dir ." gitleaks dir . --redact --no-banner; else missing "gitleaks" "not installed"; fi
if have semgrep; then run "semgrep scan --config p/ci --error" semgrep scan --config p/ci --error --quiet --metrics=off --disable-version-check
else missing "semgrep" "not installed"; fi

[ $DIRTY -eq 1 ] && FAILED=1

cat <<OUT
## Local verification

- Repo: $(basename "$(git config --get remote.origin.url 2>/dev/null || echo "$ROOT")" .git)
- Branch: $(git rev-parse --abbrev-ref HEAD)
- Head SHA: $(git rev-parse HEAD)
- Tree: $TREE
- Time: $(TZ=America/New_York date '+%Y-%m-%d %H:%M') America/New_York
- Flags: $([ $ALLOW_MISSING -eq 1 ] && echo --allow-missing || echo none); GVS_E2E_REQUIRED=$E2E_REQUIRED

| Command | Result | Duration |
|---|---|---|
OUT
printf '%s\n' "${ROWS[@]}"
echo
if [ $FAILED -eq 0 ]; then echo "Overall: PASS"; else echo "Overall: FAIL"; fi
exit $FAILED
