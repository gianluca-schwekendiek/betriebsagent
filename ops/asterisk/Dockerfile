# syntax=docker/dockerfile:1@sha256:572cebbc2b15e6f84c077742952674889cb63cd5e9b80abdffcbe587b6f19183
# Telephone system of the prototype (decision 0065): Asterisk 22.12.0 LTS from source. There is no
# official image (checked 16.12.2026). Same base image as api, pinned by digest.
ARG PYTHON_IMAGE=python:3.14.11-slim-trixie@sha256:03d49e06b761277805c529646a538515c22d7b1e2240fc62b704b0e027a2ae2e

FROM ${PYTHON_IMAGE} AS build
# SHA-256 from downloads.asterisk.org (asterisk-22.12.0.sha256, read 17.12.2026). The bundled
# pjproject is fetched from the mirror Asterisk names in third-party/pjproject/Makefile.rules;
# its SHA-256 was taken on 17.12.2026, and Asterisk checks its own MD5 on top.
ARG ASTERISK_VERSION=22.12.0
ARG ASTERISK_SHA256=f8b2ba98aac6c4ff3376bc0a2868bea6ed577ca684efb7ec739ae6e8ce6e35e2
ARG PJPROJECT_VERSION=2.17
ARG PJPROJECT_SHA256=04b2eb1f0f01aa0ad1945b167171843448a51aa6b7c3e806496d434f13a112b7
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      build-essential pkg-config bzip2 patch curl ca-certificates \
      libssl-dev libsrtp2-dev libjansson-dev libxml2-dev libsqlite3-dev uuid-dev libedit-dev \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /build
RUN curl -fsSL -o asterisk.tar.gz \
      "https://downloads.asterisk.org/pub/telephony/asterisk/releases/asterisk-${ASTERISK_VERSION}.tar.gz" \
 && echo "${ASTERISK_SHA256}  asterisk.tar.gz" | sha256sum -c - \
 && mkdir -p /build/externals \
 && curl -fsSL -o "/build/externals/pjproject-${PJPROJECT_VERSION}.tar.bz2" \
      "https://raw.githubusercontent.com/asterisk/third-party/master/pjproject/${PJPROJECT_VERSION}/pjproject-${PJPROJECT_VERSION}.tar.bz2" \
 && echo "${PJPROJECT_SHA256}  /build/externals/pjproject-${PJPROJECT_VERSION}.tar.bz2" | sha256sum -c - \
 && tar xzf asterisk.tar.gz --strip-components=1 \
 && rm asterisk.tar.gz
# The bundled pjproject comes from the verified file above; nothing else is downloaded, and
# no sounds are installed. Modules are built as usual; modules.conf loads only the ones needed.
ENV EXTERNALS_CACHE_DIR=/build/externals
RUN ./configure --with-pjproject-bundled --with-jansson-bundled=no \
      --prefix=/usr --sysconfdir=/etc --localstatedir=/var \
 && make menuselect.makeopts \
 && menuselect/menuselect --disable BUILD_NATIVE --disable CORE-SOUNDS-EN-GSM \
      --disable-category MENUSELECT_CDR --disable-category MENUSELECT_CEL \
      --disable-category MENUSELECT_MOH --disable-category MENUSELECT_EXTRA_SOUNDS \
      menuselect.makeopts \
 && make -j"$(nproc)" \
 && make install DESTDIR=/out \
 && rm -rf /out/usr/share/man /out/usr/include /out/var/run

FROM ${PYTHON_IMAGE} AS runtime
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libssl3t64 libsrtp2-1 libjansson4 libxml2 libsqlite3-0 libedit2 openssl \
 && rm -rf /var/lib/apt/lists/* \
 && groupadd --gid 10001 pbx \
 && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin pbx
COPY --from=build /out/ /
# Every library Asterisk and its modules need must be present.
RUN missing=$(find /usr/sbin/asterisk /usr/lib/asterisk/modules -type f -exec ldd {} + 2>/dev/null \
      | grep "not found" || true) \
 && if [ -n "$missing" ]; then echo "$missing"; exit 1; fi
COPY ops/asterisk/conf/ /etc/asterisk-templates/
COPY ops/asterisk/entrypoint.py /usr/local/bin/pbx-entrypoint
# The entrypoint writes the configuration into a tmpfs as root, then Asterisk drops to user pbx.
ENTRYPOINT ["python", "/usr/local/bin/pbx-entrypoint"]
