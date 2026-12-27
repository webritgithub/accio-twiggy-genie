#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
: "$PORT"

# Restore the versioned catalogue into the mounted data directory.
cp .catalogue-seed/*.json data/

# Both processes run in this web service.
export COMMERCE_API_URL="http://127.0.0.1:$PORT"
export MCP_URL="http://127.0.0.1:8001/mcp"
export MCP_SERVER_URL="http://127.0.0.1:8001"

mcp_pid=""
api_pid=""

cleanup() {
    trap - EXIT
    if [[ -n "$api_pid" ]]; then kill "$api_pid" 2>/dev/null || true; fi
    if [[ -n "$mcp_pid" ]]; then kill "$mcp_pid" 2>/dev/null || true; fi
    if [[ -n "$api_pid" ]]; then wait "$api_pid" 2>/dev/null || true; fi
    if [[ -n "$mcp_pid" ]]; then wait "$mcp_pid" 2>/dev/null || true; fi
}

trap cleanup EXIT
trap 'exit 0' TERM INT

python -m mcp_server.server &
mcp_pid=$!
python -m uvicorn commerce_api.main:app --host 0.0.0.0 --port "$PORT" &
api_pid=$!

# Exit and clean up if either process stops.
if wait -n "$mcp_pid" "$api_pid"; then
    exit 1
else
    exit "$?"
fi
