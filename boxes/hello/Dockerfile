# syntax=docker/dockerfile:1
# Hello in a Box: the reference role image = a pinned core base image + this box folder.
# Only the /box extension point is used: no RUN steps, no core code changes (B1, AC-14).
#   Local:   make build tags gvs-box-base:<X.Y.Z> and :<X.Y> first. Default
#            BASE_IMAGE=gvs-box-base:${CORE} so FROM is the pin (never latest).
#            `docker build --build-arg BASE_IMAGE=gvs-box-base:0.1 -f boxes/hello/Dockerfile .`
#            still works.
#   Release: docker-bake.hcl overrides BASE_IMAGE to the bare name `gvs-box-base` and
#            feeds the freshly built `base` target through that named context. A tagged
#            FROM (name:tag) is treated as a registry ref and would pull from Hub.
# CORE pins the core as X.Y (never latest); it must equal `core:` in box.yaml (tests check).
ARG CORE=0.1
ARG BASE_IMAGE=gvs-box-base:${CORE}
FROM ${BASE_IMAGE}
ARG CORE=0.1
ARG BASE_IMAGE
ARG IMAGE_TAG=hello-in-a-box:dev
LABEL org.opencontainers.image.title="Hello in a Box" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.base.name="gvs-box-base:${CORE}"
ENV GVS_IMAGE_TAG=${IMAGE_TAG}
COPY boxes/hello/ /box/
