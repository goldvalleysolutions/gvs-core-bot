# Multi-arch build used by .github/workflows/release.yml.
# Core image: <ns>/gvs-box-base. Role image: <ns>/<slug>-in-a-box, FROM the pinned core.
# The hello target overrides BASE_IMAGE to the bare name `gvs-box-base` and feeds the
# freshly built base through that named context, so the release (and its dry run)
# never depends on a base image already being on Docker Hub. A tagged context key
# (name:tag) is normalized to a registry ref and would not match.
variable "NS" { default = "dry-run" }
variable "VERSION" { default = "0.0.0" }
variable "MINOR" { default = "0.0" }

group "default" { targets = ["base", "hello"] }

target "_common" {
  context   = "."
  platforms = ["linux/amd64", "linux/arm64"]
}

target "base" {
  inherits   = ["_common"]
  dockerfile = "Dockerfile"
  args = {
    CORE_VERSION = VERSION
    IMAGE_TAG    = "${NS}/gvs-box-base:${VERSION}"
  }
  tags = ["${NS}/gvs-box-base:${VERSION}", "${NS}/gvs-box-base:${MINOR}", "${NS}/gvs-box-base:latest"]
}

target "hello" {
  inherits   = ["_common"]
  dockerfile = "boxes/hello/Dockerfile"
  contexts   = { "gvs-box-base" = "target:base" }
  args = {
    BASE_IMAGE = "gvs-box-base"
    CORE       = MINOR
    IMAGE_TAG  = "${NS}/hello-in-a-box:${VERSION}"
  }
  tags = ["${NS}/hello-in-a-box:${VERSION}", "${NS}/hello-in-a-box:${MINOR}", "${NS}/hello-in-a-box:latest"]
}

# Inbox Assistant product role (C1 proof). Not in the default group — release
# still publishes only base + hello until this role is mirrored out.
target "inbox-assistant" {
  inherits   = ["_common"]
  dockerfile = "boxes/inbox-assistant/Dockerfile"
  contexts   = { "gvs-box-base" = "target:base" }
  args = {
    CORE_IMAGE = "gvs-box-base"
    CORE       = MINOR
    IMAGE_TAG  = "${NS}/inbox-assistant-in-a-box:${VERSION}"
  }
  tags = [
    "${NS}/inbox-assistant-in-a-box:${VERSION}",
    "${NS}/inbox-assistant-in-a-box:${MINOR}",
    "${NS}/inbox-assistant-in-a-box:latest",
  ]
}

# Manuals Expert product role (C3). Not in the default group — release
# still publishes only base + hello until this role is mirrored out.
target "manuals-expert" {
  inherits   = ["_common"]
  dockerfile = "boxes/manuals-expert/Dockerfile"
  contexts   = { "gvs-box-base" = "target:base" }
  args = {
    CORE_IMAGE = "gvs-box-base"
    CORE       = MINOR
    IMAGE_TAG  = "${NS}/manuals-expert-in-a-box:${VERSION}"
  }
  tags = [
    "${NS}/manuals-expert-in-a-box:${VERSION}",
    "${NS}/manuals-expert-in-a-box:${MINOR}",
    "${NS}/manuals-expert-in-a-box:latest",
  ]
}

# Front Desk product role (C2 rebuild). Not in the default group — release
# still publishes only base + hello until this role is mirrored out.
target "front-desk" {
  inherits   = ["_common"]
  dockerfile = "boxes/front-desk/Dockerfile"
  contexts   = { "gvs-box-base" = "target:base" }
  args = {
    CORE_IMAGE = "gvs-box-base"
    CORE       = MINOR
    IMAGE_TAG  = "${NS}/front-desk-in-a-box:${VERSION}"
  }
  tags = [
    "${NS}/front-desk-in-a-box:${VERSION}",
    "${NS}/front-desk-in-a-box:${MINOR}",
    "${NS}/front-desk-in-a-box:latest",
  ]
}

# Extra generated role (CI scaffold-smoke). Not in the default group; set ROLE=<slug>.
variable "ROLE" { default = "" }

target "role" {
  inherits   = ["_common"]
  dockerfile = "boxes/${ROLE}/Dockerfile"
  contexts   = { "gvs-box-base" = "target:base" }
  args = {
    CORE_IMAGE = "gvs-box-base"
    CORE       = MINOR
    IMAGE_TAG  = "${NS}/${ROLE}-in-a-box:${VERSION}"
  }
  tags = ["${NS}/${ROLE}-in-a-box:${VERSION}", "${NS}/${ROLE}-in-a-box:${MINOR}", "${NS}/${ROLE}-in-a-box:latest"]
}
