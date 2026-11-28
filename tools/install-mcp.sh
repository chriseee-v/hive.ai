#!/usr/bin/env bash
# Hivedeck MCP Server installer — run on any machine connected to Hivedeck.
# Usage: curl -fsSL https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/install-mcp.sh | bash
set -euo pipefail

HIVEDECK_API="${HIVEDECK_API:-http://127.0.0.1:8787/api}"

echo "=== Hivedeck MCP Server installer ==="

# Check Python
if ! command -v python3 &>/dev/null && ! command -v python &>/dev/null; then
    echo "ERROR: Python 3.10+ is required. Install it first."
    exit 1
fi
PYTHON=$(command -v python3 || command -v python)

# Check/install mcp + httpx
if ! $PYTHON -c "import mcp, httpx" 2>/dev/null; then
    echo "Installing mcp and httpx..."
    $PYTHON -m pip install mcp httpx --quiet 2>&1 | tail -3
fi

# Download the MCP server
INSTALL_DIR="${HOME}/.hivedeck"
mkdir -p "$INSTALL_DIR"
curl -fsSL "https://raw.githubusercontent.com/chriseee-v/hive.ai/main/tools/hivedeck-mcp.py" -o "$INSTALL_DIR/hivedeck-mcp.py"
chmod +x "$INSTALL_DIR/hivedeck-mcp.py"

# Create wrapper
cat > "$INSTALL_DIR/hivedeck-mcp" << WRAPPER
#!/usr/bin/env bash
HIVEDECK_API="${HIVEDECK_API}" exec $PYTHON "$INSTALL_DIR/hivedeck-mcp.py"
WRAPPER
chmod +x "$INSTALL_DIR/hivedeck-mcp"

# Symlink to PATH
if [ -w /usr/local/bin ]; then
    ln -sf "$INSTALL_DIR/hivedeck-mcp" /usr/local/bin/hivedeck-mcp
elif [ -d "$HOME/.local/bin" ]; then
    ln -sf "$INSTALL_DIR/hivedeck-mcp" "$HOME/.local/bin/hivedeck-mcp"
else
    mkdir -p "$HOME/.local/bin"
    ln -sf "$INSTALL_DIR/hivedeck-mcp" "$HOME/.local/bin/hivedeck-mcp"
    echo "Add $HOME/.local/bin to your PATH"
fi

echo ""
echo "Installed! Test with: hivedeck-mcp"
echo ""
echo "MCP config for Claude Desktop / Cursor / etc:"
echo '  {'
echo '    "mcpServers": {'
echo '      "hivedeck": {'
echo '        "command": "hivedeck-mcp",'
echo '        "args": [],'
echo "        \"env\": { \"HIVEDECK_API\": \"$HIVEDECK_API\" }"
echo '      }'
echo '    }'
echo '  }'
echo ""
echo "For T3 Code: add the above to your MCP settings."
echo "For Claude Desktop: add to ~/Library/Application Support/Claude/claude_desktop_config.json"
echo "For Cursor: add to ~/.cursor/mcp.json"
