# syntax=docker/dockerfile:1
# Hello in a Box: the reference role image = a pinned core base image + this box folder.
# Only the /box extension point is used: no RUN steps, no core code changes (B1, AC-14).
#   Local:   make build   (builds gvs-box-base:<X.Y.Z> and :<X.Y> first, then this image)
#   Release: docker-bake.hcl sets BASE_IMAGE=<ns>/gvs-box-base and feeds the freshly
#            built base in through the `base` named context.
# CORE pins the core as X.Y (never latest); it must equal `core:` in box.yaml (tests check).
ARG BASE_IMAGE=gvs-box-base
ARG CORE=0.1
FROM ${BASE_IMAGE}:${CORE} AS base

FROM base
ARG BASE_IMAGE
ARG CORE
ARG IMAGE_TAG=hello-in-a-box:dev
LABEL org.opencontainers.image.title="Hello in a Box" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.base.name="${BASE_IMAGE}:${CORE}"
ENV GVS_IMAGE_TAG=${IMAGE_TAG}
COPY boxes/hello/ /box/
