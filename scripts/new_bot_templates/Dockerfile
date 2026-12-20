# syntax=docker/dockerfile:1
# {{NAME}}: generated bot image = a pinned core base + this bot/ folder.
# Copy-only: no RUN that changes core. Same layering as every Gold Valley Bot.
#   Local:   make build CORE_IMAGE=core-bot:{{CORE}}
#   Registry: goldvalleysolutions/core-bot:{{CORE}} (public Docker Hub, no docker login)
# CORE pins the core as X.Y (never latest); it must equal `core:` in bot/bot.yaml.
ARG CORE={{CORE}}
ARG CORE_IMAGE=goldvalleysolutions/core-bot:${CORE}
FROM ${CORE_IMAGE}
ARG CORE={{CORE}}
ARG CORE_IMAGE
ARG IMAGE_TAG={{IMAGE}}:dev
LABEL org.opencontainers.image.title="{{NAME}}" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.base.name="core-bot:${CORE}"
ENV GVS_IMAGE_TAG=${IMAGE_TAG}
COPY bot/ /bot/
