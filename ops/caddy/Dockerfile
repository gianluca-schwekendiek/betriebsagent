# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# Dockerfile frontend 1.29, pinned by digest (multi-arch index, queried 2026-12-13).
# Base images pinned by tag and digest (multi-arch index, queried 2026-11-28).
ARG NODE_IMAGE=node:26.13.1-trixie-slim@sha256:abe7e5a82b61a8ef67b315b85497c9e65173387ccf2f4a029248184b8e020be5
ARG CADDY_IMAGE=caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0

FROM ${NODE_IMAGE} AS web-build
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --ignore-scripts --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM ${CADDY_IMAGE} AS runtime
# The Alpine packages of the base image with the fixes released since (addendum 0057).
RUN apk upgrade --no-cache
COPY ops/caddy/Caddyfile /etc/caddy/Caddyfile
COPY --from=web-build /web/dist /srv/web
