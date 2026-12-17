# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# Dockerfile frontend 1.29, pinned by digest (multi-arch index, queried 2026-12-13).
# Base images pinned by tag and digest (multi-arch index, queried 2026-11-28).
ARG PYTHON_IMAGE=python:3.14.11-slim-trixie@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.10@sha256:a3ea1357342c1a4bf9a0c53a3deb1b55379aefa037338d8113d5771efa01774f
ARG NODE_IMAGE=node:26.13.1-trixie-slim@sha256:abe7e5a82b61a8ef67b315b85497c9e65173387ccf2f4a029248184b8e020be5
# Go toolchain for the AWS credential helper, build stage only (queried 2026-12-17).
ARG GO_IMAGE=golang:1.27.5-trixie@sha256:0927a69e8e51ee2a7c8a9eebd81faf0dc9b363f3192a7e84f8c9b41635565f3c

FROM ${UV_IMAGE} AS uv
FROM ${NODE_IMAGE} AS node

# The Debian packages of the base image with the security fixes released since (addendum 0057).
FROM ${PYTHON_IMAGE} AS python
RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*

FROM python AS base
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/srv/backend:/srv/mocks:/srv/sandbox:/srv/mailbridge
COPY --from=uv /uv /uvx /bin/
WORKDIR /srv

# Runtime dependencies only (no dev group), from the hashed lockfile.
FROM base AS deps
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev

# Credential helper of AWS IAM Roles Anywhere (decision 0045), built for the build's architecture
# from the source of its release with the flags of its Makefile. The Go checksum database checks
# every module; golang.org/x/net is raised above the release's own version (addendum 0045).
FROM ${GO_IMAGE} AS signing-helper
ARG SIGNING_HELPER_VERSION=1.8.7
ENV GOTOOLCHAIN=local
WORKDIR /src
RUN go mod download "github.com/aws/rolesanywhere-credential-helper@v${SIGNING_HELPER_VERSION}" \
 && cp -R "$(go env GOMODCACHE)/github.com/aws/rolesanywhere-credential-helper@v${SIGNING_HELPER_VERSION}/." . \
 && chmod -R u+w . \
 && go get golang.org/x/net@v0.64.0 \
 && go build -buildmode=pie -trimpath -o /aws_signing_helper \
    -ldflags "-X 'github.com/aws/rolesanywhere-credential-helper/cmd.Version=${SIGNING_HELPER_VERSION}' -linkmode=external -w -s" \
    main.go \
 && /aws_signing_helper version

FROM base AS runtime
COPY --from=signing-helper /aws_signing_helper /usr/local/bin/aws_signing_helper
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app \
 && mkdir /sandbox-jobs && chown app:app /sandbox-jobs
COPY --from=deps /opt/venv /opt/venv
# Owned by root: the app cannot change its own code. The mocks have their own image.
COPY pyproject.toml ./
COPY backend ./backend
COPY data/benchmark ./data/benchmark
# Templates of the systems an admin may connect (decision 0053); read only.
COPY pipelines ./pipelines
USER app
EXPOSE 8000
# Logs as JSON lines (app/core/logging.py), uvicorn's own lines included.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--loop", "asyncio", "--proxy-headers", "--timeout-graceful-shutdown", "10", "--ws", "websockets-sansio", "--ws-max-size", "4096", "--log-config", "/srv/backend/app/core/logging.json"]

# Mock systems with their test data (decision 0015), separate from the API image since milestone 9.
# Its own user: init-secrets gives uid 10002 its own two secrets (decision 0007).
FROM base AS mocks
RUN groupadd --system --gid 10002 mocks \
 && useradd --system --uid 10002 --gid mocks --no-create-home --shell /usr/sbin/nologin mocks
COPY --from=deps /opt/venv /opt/venv
# Owned by root, like the API's code.
COPY mocks ./mocks
COPY data/seed ./data/seed
USER mocks
EXPOSE 8100
CMD ["uvicorn", "--factory", "mock_systems.main:create_app", "--host", "0.0.0.0", "--port", "8100", "--loop", "asyncio"]

# Mail adapter (decision 0061): IMAP and SMTP for n8n with the standard library and FastAPI from
# the lockfile. No app code, no secrets, nothing stored; no access log (it would hold the paths).
FROM base AS mail-bridge
RUN groupadd --system --gid 10001 bridge \
 && useradd --system --uid 10001 --gid bridge --no-create-home --shell /usr/sbin/nologin bridge
COPY --from=deps /opt/venv /opt/venv
# Owned by root, like the API's code.
COPY mailbridge ./mailbridge
USER bridge
EXPOSE 8300
CMD ["uvicorn", "--factory", "mail_bridge.main:create_app", "--host", "0.0.0.0", "--port", "8300", "--loop", "asyncio", "--no-access-log"]

# Embedding benchmark with a local model (docs/decisions/0029): runtime packages plus the benchmark
# group. Not for operation; the Bedrock key is never mounted here.
FROM base AS benchmark
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --group benchmark
COPY pyproject.toml ./
COPY backend ./backend
COPY data/benchmark ./data/benchmark
ENV HF_HUB_DISABLE_TELEMETRY=1
ENTRYPOINT ["python", "-m", "app.benchmark.cli"]

# Sandbox runner (decision 0036): only lxml and pypdf from the lockfile, no app code, no secrets.
# Compose runs it without network, under gVisor in CI and on the server; one job per start.
FROM base AS sandbox-deps
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --only-group sandbox

FROM python AS sandbox
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/srv/sandbox
RUN groupadd --system --gid 10001 runner \
 && useradd --system --uid 10001 --gid runner --no-create-home --shell /usr/sbin/nologin runner \
 && mkdir /jobs && chown runner:runner /jobs
COPY --from=sandbox-deps /opt/venv /opt/venv
# Owned by root: the runner cannot change its own code.
COPY sandbox/sandbox_runner /srv/sandbox/sandbox_runner
RUN python -m compileall -q /srv/sandbox
WORKDIR /srv
USER runner
CMD ["python", "-m", "sandbox_runner.main"]

# Tooling image for "docker compose run --rm dev <task>": Python with dev group plus Node.
FROM base AS dev
# Node 26 needs libatomic, which python:*-slim does not ship.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libatomic1 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
 && ln -s ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
 && node --version && npm --version
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked
