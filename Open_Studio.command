#!/usr/bin/env bash
# Double-clickable macOS launcher for the OUT-ALIVE 3D Storytelling Studio Portal.
set -euo pipefail

ROOT="/Users/xer0/.gemini/antigravity/scratch/OUT-ALIVE"
cd "$ROOT"

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [ -d "$ROOT/.venv/bin" ]; then
  export PATH="$ROOT/.venv/bin:$PATH"
fi

PORT="${OUTALIVE_PORT:-8766}"
URL="http://127.0.0.1:${PORT}"

# Stop any prior studio_server instance on this port so double-clicking always loads latest UI
lsof -tiTCP:"${PORT}" -sTCP:LISTEN | xargs kill 2>/dev/null || true
sleep 0.3

# Open Studio Portal automatically once server binds
(sleep 1.4 && open "$URL") &

echo "============================================================"
echo "  OUT-ALIVE — 'In This Town' 3D Storytelling Studio"
echo "  Portal URL: $URL"
echo "  Mac kept awake while rendering (caffeinate)."
echo "  Press Ctrl+C to stop the Studio server."
echo "============================================================"
echo ""

PYTHON_BIN="$ROOT/.venv/bin/python"
[ -x "$PYTHON_BIN" ] || PYTHON_BIN="$(command -v python3)"
exec caffeinate -i -m "$PYTHON_BIN" "$ROOT/scripts/studio_server.py"
