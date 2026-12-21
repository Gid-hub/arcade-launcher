#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ -x "$SCRIPT_DIR/.venv/bin/python3" ]; then
    PYTHON="$SCRIPT_DIR/.venv/bin/python3"
else
    PYTHON="python3"
fi

set +e
"$PYTHON" "$SCRIPT_DIR/src/launcher.py" "$@"
RC=$?
if [ "$RC" -ne 0 ]; then
    sudo -n plymouth quit >/dev/null 2>&1 || plymouth quit >/dev/null 2>&1 || true
fi
exit "$RC"
