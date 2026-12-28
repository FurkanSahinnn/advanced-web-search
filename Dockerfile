# syntax=docker/dockerfile:1

###############################################################################
# Stage 1 - build the React / Vite single-page app.
#
# vite.config.ts emits the bundle to ../backend/advanced_web_search/web, so the
# directory layout is recreated here. The result is plain JS, so in a multi-arch
# build this stage runs once, on the machine's own architecture.
###############################################################################
FROM --platform=$BUILDPLATFORM node:22-bookworm-slim AS frontend

WORKDIR /app/frontend

# Dependencies first: this layer is reused until the manifest or lockfile change.
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN npm install -g "$(node -p "require('./package.json').packageManager")" \
    && pnpm install --frozen-lockfile

COPY frontend/ ./
RUN pnpm run build


###############################################################################
# Stage 2 - install the backend and its locked dependencies into /opt/venv.
###############################################################################
FROM python:3.15-slim-bookworm AS backend

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Dependencies first: source changes do not reinstall them.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

COPY README.md LICENSE hatch_build.py ./
COPY backend/ ./backend/
COPY --from=frontend /app/backend/advanced_web_search/web ./backend/advanced_web_search/web
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable


###############################################################################
# Stage 3 - runtime. One process serves the JSON/SSE API *and* the SPA.
###############################################################################
FROM python:3.15-slim-bookworm AS runtime

# System libraries:
#   libgomp1        -> required by onnxruntime (fastembed embeddings + reranker)
#   ca-certificates -> HTTPS to web/academic sources + model downloads
#   curl            -> container HEALTHCHECK
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=backend /opt/venv /opt/venv

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    # Tells the app that the host's programs (claude, codex, opencode) are out of reach.
    AWSEARCH_CONTAINER=1 \
    # Bind on all interfaces: 127.0.0.1 is unreachable from outside the container.
    AWSEARCH_HOST=0.0.0.0 \
    AWSEARCH_PORT=8787 \
    # SQLite db, embedding-model cache and HTTP cache live here; mount a volume.
    AWSEARCH_DATA_DIR=/data

# Run unprivileged. Pre-create /data owned by the app user so a named volume
# mounted there inherits the correct ownership on first use.
RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /data /app \
    && chown appuser:appuser /data
USER appuser
WORKDIR /app

VOLUME ["/data"]
EXPOSE 8787

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=5 \
    CMD curl -fsS http://localhost:8787/api/health || exit 1

# --no-browser: there is no browser inside the container.
CMD ["advanced-web-search", "--no-browser"]
