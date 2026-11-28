#!/usr/bin/env bash
# Hivedeck MCP server installer (Linux / macOS)
#
#   HIVEDECK_PASSWORD='hub-admin-password' \
#     curl -fsSL https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/install-mcp.sh | bash
#
# Options (environment):
#   HIVEDECK_API       hub API base (default https://hivedeck.perch-kingsnake.ts.net/api;
#                      automatically switched to http://127.0.0.1:8787/api when a
#                      local hub is present)
#   HIVEDECK_USER      hub username (default admin)
#   HIVEDECK_PASSWORD  hub password (required for first run)
set -euo pipefail

RAW="https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/hivedeck-mcp.py"
DIR="$HOME/.hivedeck"

echo "=== Hivedeck MCP server installer ==="

PY="$(command -v python3 || command -v python || true)"
if [ -z "$PY" ]; then
    echo "ERROR: Python 3.8+ is required. Install python3 and re-run."
    exit 1
fi
echo "python: $PY ($("$PY" --version 2>&1))"

mkdir -p "$DIR"
if [ -f "$DIR/hivedeck-mcp.py" ] && [ "${HIVEDECK_FORCE:-0}" != "1" ]; then
    echo "existing install found; refreshing from GitHub (set HIVEDECK_FORCE=0 to keep it)"
fi
echo "downloading server..."
if ! curl -fsSL "$RAW" -o "$DIR/hivedeck-mcp.py"; then
    echo "ERROR: could not download $RAW"
    echo "       (private repo? copy tools/hivedeck-mcp.py to $DIR/hivedeck-mcp.py manually)"
    exit 1
fi
chmod +x "$DIR/hivedeck-mcp.py"

export HIVEDECK_API="${HIVEDECK_API:-https://hivedeck.perch-kingsnake.ts.net/api}"
export HIVEDECK_USER="${HIVEDECK_USER:-admin}"
if [ -z "${HIVEDECK_PASSWORD:-}" ]; then
    printf "hub password for %s: " "$HIVEDECK_USER"
    read -r HIVEDECK_PASSWORD
    export HIVEDECK_PASSWORD
fi

echo
echo "registering with local MCP clients..."
"$PY" "$DIR/hivedeck-mcp.py" --install-config

echo
echo "checking connectivity..."
"$PY" "$DIR/hivedeck-mcp.py" --selftest || {
    echo
    echo "The server installed but could not reach the hub."
    echo "Check that Tailscale is up and HIVEDECK_PASSWORD is correct."
}

echo
echo "Done. Restart your MCP client (T3 Code, Claude Desktop, Cursor, opencode)."
