#!/usr/bin/env bash
#
# Starts Advanced Web Search (macOS / Linux) with the environment that
# ./setup.sh recorded in .awsearch_env. Arguments go to the app:
#
#   ./start.sh
#   ./start.sh --port 9000 --no-browser
#
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

if [ ! -f ".awsearch_env" ]; then
    echo "Not set up yet. Run ./setup.sh first." >&2
    exit 1
fi

# The value may contain spaces: keep everything after '='.
PY="$(sed -n 's/^AWSEARCH_PY=//p' .awsearch_env | head -n 1)"
if [ -z "$PY" ] || [ ! -x "$PY" ]; then
    echo "The Python recorded by setup is gone: '${PY:-<empty>}'. Run ./setup.sh again." >&2
    exit 1
fi

if ! "$PY" -c "import advanced_web_search"; then
    echo "The app is not installed in $PY. Run ./setup.sh again." >&2
    exit 1
fi

if [ ! -f "backend/advanced_web_search/web/index.html" ]; then
    echo "WARNING: the web UI is not built, only the API will work. Run ./setup.sh again." >&2
elif [ uv.lock -nt .awsearch_env ]; then
    echo "WARNING: dependencies changed since the last setup. Run ./setup.sh again." >&2
fi

exec "$PY" -m advanced_web_search "$@"
