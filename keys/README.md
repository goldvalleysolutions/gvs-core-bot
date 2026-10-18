# GVS public key

`gvs_root.pub` is Mike's Ed25519 public key, baked into the base image. Production
token verification always loads this file (OpenSSH Ed25519 only). CI and local
pytest point verification at a test key pair through a pytest-only override; they
do not change this file.

Never commit a private key. The CLI `cli/gvs-root` reads `~/.ssh/gvs_root` on
Mike's machines by default (`--key` to override).
