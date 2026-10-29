# syntax=docker/dockerfile:1
# bot-core: the stable Gold Valley Bots core image.
# Published as ghcr.io/goldvalleysolutions/bot-core:X.Y.Z (+ X.Y, sha-<7>). Never latest.
# Bot images build FROM a pinned X.Y and extend it only through docs/extending.md:
#   /bot            bot.yaml, role.md, skills/, tools/, theme.yaml, demo/, services/
#   tools registry  @tool in /bot/tools/*.py or the gvs_bot_core.tools entry-point group
#   services hook   optional /bot/services/*.py with start()/stop()
# Local build: make build   (tags bot-core:<VERSION>, bot-core:<X.Y>, bot-core:local)
ARG PYTHON_IMAGE=python:3.12-slim

# ---- builder: install pinned, hash-checked dependencies into a venv ----
FROM ${PYTHON_IMAGE} AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.txt /tmp/requirements.txt
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --require-hashes --only-binary=:all: -r /tmp/requirements.txt

# ---- runtime: small image, non-root, port 8080, /data volume ----
FROM ${PYTHON_IMAGE} AS runtime
ARG CORE_VERSION=0.0.0
ARG IMAGE_TAG=bot-core:dev
LABEL org.opencontainers.image.title="gvs-bot-core" \
      org.opencontainers.image.description="Gold Valley Bots core" \
      org.opencontainers.image.vendor="Gold Valley Solutions LLC" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="${CORE_VERSION}"
# cryptography 47+ Linux aarch64 wheels statically link OpenSSL 4.x, which
# probes SVE via `cntb` in OPENSSL_cpuid_setup. Docker Desktop on Apple Silicon
# (AppleHV) advertises SVE but does not execute it, so
# `import cryptography.hazmat.bindings._rust` dies SIGILL (exit 132, no logs).
# 50.0.2's manylinux_2_17 / 2_28 / 2_34 aarch64 wheels all contain that probe;
# cryptography<47 fails pip-audit. OPENSSL_armcap=0 is the documented workaround:
# https://github.com/pyca/cryptography/issues/14733
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OPENSSL_armcap=0 \
    GVS_CORE_VERSION=${CORE_VERSION} \
    GVS_IMAGE_TAG=${IMAGE_TAG} \
    GVS_BOT_DIR=/bot \
    GVS_DATA_DIR=/data
RUN groupadd --system --gid 10001 gvs \
 && useradd --system --uid 10001 --gid gvs --home-dir /app --no-create-home --shell /usr/sbin/nologin gvs \
 && mkdir -p /app /bot /data \
 && chown gvs:gvs /data
COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY VERSION LICENSE NOTICE ./
COPY schema/ ./schema/
COPY core/ ./core/
COPY keys/gvs_root.pub ./keys/gvs_root.pub
USER 10001:10001
EXPOSE 8080
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=4).status == 200 else 1)"]
CMD ["uvicorn", "core.app:app", "--host", "0.0.0.0", "--port", "8080", "--no-server-header"]
