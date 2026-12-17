# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# Voice gateway of the prototype (decision 0065). Built from the repository root:
#   docker build -f voicegw/Dockerfile .
# Same base images as backend/Dockerfile, pinned by digest; packages from voicegw/uv.lock.
ARG PYTHON_IMAGE=python:3.14.11-slim-trixie@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.10@sha256:a3ea1357342c1a4bf9a0c53a3deb1b55379aefa037338d8113d5771efa01774f

FROM ${UV_IMAGE} AS uv

# Credential helper of AWS IAM Roles Anywhere (decision 0045), checked like in backend/Dockerfile.
FROM ${PYTHON_IMAGE} AS signing-helper
ARG TARGETARCH
RUN --mount=type=bind,source=ops/aws/fetch_signing_helper.py,target=/fetch.py \
    python /fetch.py "$TARGETARCH" /aws_signing_helper

FROM ${PYTHON_IMAGE} AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/srv/voicegw
COPY --from=uv /uv /bin/
WORKDIR /srv/voicegw
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=voicegw/uv.lock,target=uv.lock \
    --mount=type=bind,source=voicegw/pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev
COPY --from=signing-helper /aws_signing_helper /usr/local/bin/aws_signing_helper
RUN groupadd --system --gid 10001 voicegw \
 && useradd --system --uid 10001 --gid voicegw --no-create-home --shell /usr/sbin/nologin voicegw
# Owned by root: voicegw cannot change its own code. The two tools for the secrets run as root
# in their own containers without network.
COPY voicegw/voicegw ./voicegw
COPY ops/elevenlabs/elevenlabs_key.py ops/asterisk/sip_account.py /srv/tools/
USER voicegw
CMD ["python", "-m", "voicegw.main"]
