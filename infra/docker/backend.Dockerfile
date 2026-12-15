# ecomsbd backend image.
#
# Two stages so the runtime layer carries no build toolchain, and a non-root
# user because this process holds courier credentials and customer phone data.

FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY pyproject.toml constraints.txt ./
COPY app ./app
# Pinned to the versions CI tested (constraints.txt); a dependency without a
# pin there would float, which tests/test_constraints.py refuses.
RUN pip install --upgrade pip && pip install -c constraints.txt .

# --------------------------------------------------------------------------- #

FROM python:3.12-slim AS runtime

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/srv/app" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    APP_ENV=production \
    PORT=8000 \
    TZ=UTC

# curl is used by the container healthcheck only.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 ecomsbd

COPY --from=builder /opt/venv /opt/venv

WORKDIR /srv/app
COPY --chown=ecomsbd:ecomsbd alembic.ini ./
COPY --chown=ecomsbd:ecomsbd migrations ./migrations
COPY --chown=ecomsbd:ecomsbd app ./app
# Ship bytecode so boot does not compile every module (boot is CPU-bound on 0.2 vCPU;
# measured ~17% less import CPU). unchecked-hash: the image is immutable, so skip the
# source mtime/hash check. py_compile writes these even with PYTHONDONTWRITEBYTECODE.
RUN python -m compileall -q --invalidation-mode unchecked-hash app migrations

USER ecomsbd
EXPOSE 8000

# Liveness only: readiness checks the database and belongs to the orchestrator,
# which can act on it, rather than to a container restart loop.
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -fsS "http://localhost:${PORT:-8000}/health/live" || exit 1

# Migrations run once as a controlled deployment job, never on container boot.
# P2: keep idle connections longer than uvicorn's 5 s default, so the platform's
# proxy does not reuse a connection at the moment uvicorn closes it (a reset the
# browser sees as a network error with no response).
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --timeout-keep-alive 75"]
