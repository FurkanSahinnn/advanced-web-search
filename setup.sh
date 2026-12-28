#!/usr/bin/env bash
#
# First-time setup and updates for Advanced Web Search (macOS / Linux).
#
# Installs the locked backend dependencies into .venv, builds the web UI and
# records the Python interpreter in ".awsearch_env" for ./start.sh. Safe to run
# again, for example after `git pull`: it only redoes what is out of date.
#
#   ./setup.sh          # asks a few questions
#   ./setup.sh --yes    # no questions, recommended choices
#   ./start.sh          # then start the app
#
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

WEB_INDEX="backend/advanced_web_search/web/index.html"
MIN_NODE_MAJOR=20

usage() {
    cat <<'EOF'
Usage: ./setup.sh [options]

  -y, --yes          Ask nothing and use the recommended choices.
  --method METHOD    uv     .venv managed by uv (default when uv is installed)
                     venv   .venv made by your own Python (default otherwise)
                     conda  a conda environment
  --python X.Y       Python version for a new environment.
  --conda-env NAME   conda environment name (default: advanced-web-search).
  --models           Also download the embedding + reranker models (~3.4 GB).
  --no-ui            Do not build the web UI.
  -h, --help         Show this help.
EOF
}

have() { command -v "$1" >/dev/null 2>&1; }
die() { echo "ERROR: $*" >&2; exit 1; }
warn() { echo "WARNING: $*" >&2; }

YES=0 METHOD="" PYTHON_VERSION="" CONDA_ENV_NAME="" MODELS=0 BUILD_UI=1
while [ $# -gt 0 ]; do
    case "$1" in
        -y | --yes) YES=1 ;;
        --models) MODELS=1 ;;
        --no-ui) BUILD_UI=0 ;;
        --method | --python | --conda-env)
            [ $# -ge 2 ] || die "$1 needs a value."
            case "$1" in
                --method) METHOD="$2" ;;
                --python) PYTHON_VERSION="$2" ;;
                --conda-env) CONDA_ENV_NAME="$2" ;;
            esac
            shift ;;
        -h | --help) usage; exit 0 ;;
        *) usage >&2; die "unknown option: $1" ;;
    esac
    shift
done

# ask "prompt" "default" -> echoes the answer (the default on empty input or --yes)
ask() {
    local ans=""
    if [ "$YES" -eq 0 ]; then read -r -p "$1 [$2]: " ans || true; fi
    echo "${ans:-$2}"
}

# confirm "prompt" -> 0 on yes, 1 otherwise (No is the default, also with --yes)
confirm() {
    local ans=""
    if [ "$YES" -eq 0 ]; then read -r -p "$1 [y/N]: " ans || true; fi
    case "$ans" in [yY] | [yY][eE][sS]) return 0 ;; *) return 1 ;; esac
}

# --- Python version, from requires-python in pyproject.toml -------------------
PY_MIN="$(sed -nE 's/^requires-python = ">=([0-9.]+),<([0-9.]+)"$/\1/p' pyproject.toml)"
PY_END="$(sed -nE 's/^requires-python = ">=([0-9.]+),<([0-9.]+)"$/\2/p' pyproject.toml)"
if [ -z "$PY_MIN" ] || [ -z "$PY_END" ]; then die "cannot read requires-python from pyproject.toml."; fi

# python_ok PYTHON -> 0 when it runs and its version is supported
python_ok() {
    "$1" -c "
import sys
low, end = (tuple(map(int, v.split('.'))) for v in sys.argv[1:])
sys.exit(not low <= sys.version_info[:2] < end)" "$PY_MIN" "$PY_END" >/dev/null 2>&1
}

# vector_ok PYTHON -> 0 when its SQLite can load the vector search extension. The
# Python of python.org and the one of macOS cannot.
vector_ok() {
    "$1" -c "
import sqlite3, sys
sys.exit(not hasattr(sqlite3.Connection, 'enable_load_extension'))" >/dev/null 2>&1
}

find_python() {
    local name fallback=""
    if [ -n "$PYTHON_VERSION" ]; then set -- "python$PYTHON_VERSION"
    else set -- python3 python python3.13 python3.12 python3.14 python3.11; fi
    for name in "$@"; do
        if have "$name" && python_ok "$name"; then
            if vector_ok "$name"; then command -v "$name"; return 0; fi
            fallback="${fallback:-$(command -v "$name")}"
        fi
    done
    [ -n "$fallback" ] && echo "$fallback"
}

no_python_help() {
    cat >&2 <<EOF
ERROR: no suitable Python found (need ${PYTHON_VERSION:-$PY_MIN or newer, below $PY_END}).
The easiest fix is uv, which downloads the right Python by itself:

    curl -LsSf https://astral.sh/uv/install.sh | sh

(or: brew install uv). Open a new terminal, then run ./setup.sh again.
EOF
    exit 1
}

echo "=================================================================="
echo "  Advanced Web Search - setup"
echo "=================================================================="
SYSTEM_PYTHON="$(find_python || true)"
echo "System: $(uname -s) / $(uname -m)"
echo "  - uv:     $(have uv && uv --version 2>/dev/null || echo "not found")"
echo "  - python: ${SYSTEM_PYTHON:-none with a supported version}"
echo "  - node:   $(have node && node --version 2>/dev/null || echo "not found (needed to build the UI)")"
echo

# --- Choose how to install ----------------------------------------------------
if [ -z "$METHOD" ]; then
    METHOD="venv"
    if have uv; then METHOD="uv"; fi
    # An earlier setup that chose conda stays there when it is run again.
    if [ -f .awsearch_env ] && grep -q '^AWSEARCH_ENV_KIND=conda$' .awsearch_env && have conda; then
        METHOD="conda"
        CONDA_ENV_NAME="${CONDA_ENV_NAME:-$(sed -n 's/^AWSEARCH_CONDA_ENV=//p' .awsearch_env)}"
    fi
    if [ "$YES" -eq 0 ]; then
        echo "How do you want to install?"
        echo "  uv     .venv managed by uv: fast, downloads Python if needed"
        echo "  venv   .venv made by your own Python"
        echo "  conda  a conda environment (advanced)"
        METHOD="$(ask "Method" "$METHOD")"
    fi
fi

# --- Create the environment and install the backend ---------------------------
# uv.lock pins every dependency. uv installs from it directly; for the other
# methods it is exported and installed into the environment's interpreter.
install_locked() {
    local py="$1" requirements
    local uv_cmd=(uv)
    if ! have uv; then
        "$py" -m pip --version >/dev/null 2>&1 || die "$py has no pip. Install uv and run ./setup.sh --method uv."
        "$py" -m pip install --quiet --upgrade uv ||
            die "pip could not install into $py (see above)."
        uv_cmd=("$py" -m uv)
    fi
    requirements="$(mktemp)"
    "${uv_cmd[@]}" export --quiet --locked --no-dev --no-emit-project --output-file "$requirements"
    "${uv_cmd[@]}" pip install --python "$py" -r "$requirements"
    "${uv_cmd[@]}" pip install --python "$py" --no-deps -e .
    rm -f "$requirements"
}

case "$METHOD" in
    uv)
        have uv || die "uv is not installed. See https://docs.astral.sh/uv/ or use --method venv."
        echo "==> Installing into .venv from uv.lock (uv)"
        uv_args=(--locked --no-dev --inexact) # inexact: keep extras installed by hand
        # onnxruntime has no Python 3.14 build for Intel Macs.
        if [ -z "$PYTHON_VERSION" ] && [ "$(uname -s)-$(uname -m)" = "Darwin-x86_64" ]; then
            PYTHON_VERSION="3.13"
        fi
        if [ -n "$PYTHON_VERSION" ]; then uv_args+=(--python "$PYTHON_VERSION"); fi
        export UV_PROJECT_ENVIRONMENT="$SCRIPT_DIR/.venv"
        uv sync "${uv_args[@]}"
        PY=".venv/bin/python"
        if ! vector_ok "$PY"; then
            echo "==> This Python cannot run vector search, using one from uv instead"
            uv sync "${uv_args[@]}" --managed-python ||
                echo "WARNING: uv could not install its own Python (see above)."
        fi
        unset UV_PROJECT_ENVIRONMENT
        ;;
    venv)
        PY=".venv/bin/python"
        # Keep a working .venv; replace one that is broken, too old or without pip.
        if [ -n "$PYTHON_VERSION" ] || ! python_ok "$PY" || ! "$PY" -m pip --version >/dev/null 2>&1; then
            [ -n "$SYSTEM_PYTHON" ] || no_python_help
            echo "==> Creating .venv with $SYSTEM_PYTHON"
            "$SYSTEM_PYTHON" -m venv --clear .venv ||
                die "python could not create a venv. On Debian/Ubuntu: sudo apt install python3-venv"
        fi
        echo "==> Installing into .venv from uv.lock"
        install_locked "$PY"
        ;;
    conda)
        have conda || die "conda is not installed. Install it first, or use --method uv or venv."
        CONDA_ENV_NAME="$(ask "conda environment name" "${CONDA_ENV_NAME:-advanced-web-search}")"
        conda_python() { conda run -n "$CONDA_ENV_NAME" python -c "import sys; print(sys.executable)" 2>/dev/null; }
        if ! conda_python >/dev/null; then
            echo "==> Creating the conda environment '$CONDA_ENV_NAME'"
            conda create -y -n "$CONDA_ENV_NAME" "python=${PYTHON_VERSION:-3.12}" pip
        fi
        PY="$(conda_python)" || die "conda environment '$CONDA_ENV_NAME' has no working Python."
        python_ok "$PY" || die "'$CONDA_ENV_NAME' uses $("$PY" --version 2>&1), which is not supported."
        echo "==> Installing into conda environment '$CONDA_ENV_NAME' from uv.lock"
        install_locked "$PY"
        ;;
    *) die "unknown method: $METHOD (use uv, venv or conda)." ;;
esac
if ! vector_ok "$PY"; then
    echo "WARNING: this Python cannot load SQLite extensions, so sources are searched by words only,"
    echo "         not by meaning. To fix it, install uv and run: ./setup.sh --method uv"
fi

# Absolute, but do NOT resolve symlinks: .venv/bin/python is a symlink to the
# base interpreter, and following it would leave the venv.
PY="$(cd "$(dirname "$PY")" && pwd)/$(basename "$PY")"
"$PY" -c "import advanced_web_search" || die "the backend does not import in $PY."
echo "==> Python: $PY ($("$PY" --version 2>&1))"

# Recorded before the UI build, so that a failed build still leaves a working API.
{
    echo "# Advanced Web Search environment - written by setup. Machine-specific; do not commit."
    echo "AWSEARCH_PY=$PY"
    echo "AWSEARCH_ENV_KIND=$METHOD"
    if [ "$METHOD" = conda ]; then echo "AWSEARCH_CONDA_ENV=$CONDA_ENV_NAME"; fi
} >.awsearch_env

# --- Build the web UI ---------------------------------------------------------
ui_is_current() {
    [ -f "$WEB_INDEX" ] || return 1
    local changed
    changed="$(find frontend -name node_modules -prune -o -type f ! -name '*.tsbuildinfo' \
        -newer "$WEB_INDEX" -print)"
    [ -z "$changed" ]
}

build_ui() {
    local node_major wanted major=0
    local pnpm_cmd=(pnpm)
    if ! have node; then warn "Node.js not found. Install Node.js $MIN_NODE_MAJOR or newer."; return 1; fi
    node_major="$(node -p 'process.versions.node.split(".")[0]')"
    if [ "$node_major" -lt "$MIN_NODE_MAJOR" ]; then
        warn "Node.js $node_major is too old. Install Node.js $MIN_NODE_MAJOR or newer."
        return 1
    fi
    # pnpm 10+ switches to the version pinned in package.json by itself. Without
    # it, npx (part of Node.js) fetches that same version.
    if have pnpm; then major="$(pnpm --version 2>/dev/null | cut -d. -f1)"; fi
    case "$major" in '' | *[!0-9]*) major=0 ;; esac
    if [ "$major" -lt 10 ]; then
        wanted="$(sed -nE 's/.*"packageManager": "(pnpm@[^"+]+).*/\1/p' frontend/package.json)"
        pnpm_cmd=(npx --yes "$wanted")
    fi
    # CI=true: pnpm must not stop to ask whether it may recreate node_modules.
    (cd frontend && CI=true "${pnpm_cmd[@]}" install --frozen-lockfile && "${pnpm_cmd[@]}" run build)
}

UI_READY=1
if [ "$BUILD_UI" -eq 0 ]; then
    echo "==> Skipping the web UI (--no-ui)"
elif ui_is_current; then
    echo "==> Web UI is up to date"
else
    echo "==> Building the web UI"
    if ! build_ui; then UI_READY=0; fi
fi

# --- Optional: pre-download the models ----------------------------------------
if [ "$MODELS" -eq 1 ] || confirm "Download the embedding + reranker models now (~3.4 GB)?"; then
    echo "==> Downloading models (this can take a while)..."
    "$PY" -c "from advanced_web_search.embeddings import embedder, reranker; embedder.warm_up(); reranker.warm_up()" ||
        warn "model download failed. They download on the first run instead."
fi

echo
echo "=================================================================="
if [ "$UI_READY" -eq 1 ]; then
    echo "  Setup complete. Start the app with:   ./start.sh"
else
    echo "  Setup finished WITHOUT the web UI (see the warning above)."
    echo "  Fix the problem and run ./setup.sh again. The API works already."
fi
echo "=================================================================="
