# Multi-arch build used by .github/workflows/release.yml (Docker Hub; merge to main publishes)
# and the GHCR publish job. Core image only: <ns>/core-bot. Bot images live in
# their own repos and build FROM a pinned core. Never tag latest.
variable "NS" { default = "dry-run" }
variable "VERSION" { default = "0.0.0" }
variable "MINOR" { default = "0.0" }

group "default" { targets = ["core"] }

target "_common" {
  context   = "."
  platforms = ["linux/amd64", "linux/arm64"]
}

target "core" {
  inherits   = ["_common"]
  dockerfile = "Dockerfile"
  args = {
    CORE_VERSION = VERSION
    IMAGE_TAG    = "${NS}/core-bot:${VERSION}"
  }
  tags = ["${NS}/core-bot:${VERSION}", "${NS}/core-bot:${MINOR}"]
}
