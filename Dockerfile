# PURPOSE: Honeycomb Cloud MCP Cluster Server — hardened multi-stage image (CELL XVIII).
# syntax=docker/dockerfile:1
# Honeycomb Cloud MCP Cluster Server — hardened multi-stage image (CELL XVIII).
# Stage 1 builds an isolated venv from requirements.txt (empty by design: the
# server is stdlib-only). Stage 2 is a slim, non-root, read-only-friendly runtime.

# ---------- stage 1: dependency build ----------
FROM python:3.12-slim AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build
COPY requirements.txt ./
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --upgrade pip \
 && /opt/venv/bin/pip install -r requirements.txt

# ---------- stage 2: runtime ----------
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    PATH="/opt/venv/bin:$PATH" \
    HONEYCOMB_VAULT=/data/vault_store.db \
    HONEYCOMB_RATE_LIMIT=120

RUN groupadd --gid 10001 honeycomb \
 && useradd --uid 10001 --gid 10001 --no-create-home \
            --shell /usr/sbin/nologin honeycomb

COPY --from=builder /opt/venv /opt/venv

WORKDIR /app
COPY --chown=10001:10001 honeycomb/ ./honeycomb/
COPY --chown=10001:10001 honeycomb_mcp_server.py pickle_rick_terminal.py ./
COPY --chown=10001:10001 config/ ./config/
COPY --chown=10001:10001 canon/ ./canon/
COPY --chown=10001:10001 scripts/ ./scripts/
COPY --chown=10001:10001 tests/ ./tests/

RUN mkdir -p /data && chown 10001:10001 /data

USER 10001:10001
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=4).status == 200 else 1)"

ENTRYPOINT ["python", "honeycomb_mcp_server.py"]
CMD ["--hybrid", "8080", "--host", "0.0.0.0"]
