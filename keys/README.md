# GVS public key

`gvs_root.pub` is the Ed25519 public key baked into the base image. CI and local
tests use the matching **test** private key under `tests/fixtures/`. Mike's real
key replaces this file in a later core version (key rotation = core bump).

Never commit a private key. The CLI `cli/gvs-root` reads `~/.ssh/gvs_root_ed25519`
by default (`--key` to override).
