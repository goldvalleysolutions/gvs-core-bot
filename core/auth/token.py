"""GVS-signed Ed25519 login tokens (short-lived, box-bound, one-time nonce)."""

from __future__ import annotations

import json
import time
from base64 import urlsafe_b64decode, urlsafe_b64encode
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
    load_ssh_private_key,
    load_ssh_public_key,
)

from core.config.loader import REPO_ROOT
from core.store import BoxStore

# Internal subject. Never sent to box-admin pages or public API responses.
SUBJECT = "gvs"
MAX_TTL_S = 15 * 60
DEFAULT_TTL_S = MAX_TTL_S
PUBLIC_KEY_PATH = Path(__file__).resolve().parents[2] / "keys" / "gvs_root.pub"
if not PUBLIC_KEY_PATH.is_file():
    PUBLIC_KEY_PATH = REPO_ROOT / "keys" / "gvs_root.pub"


class TokenError(ValueError):
    """The token is missing, expired, replayed, bound to another box, or forged."""


def _b64e(raw: bytes) -> str:
    return urlsafe_b64encode(raw).decode().rstrip("=")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return urlsafe_b64decode(text + pad)


def load_public_key(path: Path | None = None) -> Ed25519PublicKey:
    data = (path or PUBLIC_KEY_PATH).read_bytes()
    key = load_ssh_public_key(data)
    if not isinstance(key, Ed25519PublicKey):
        raise TokenError("GVS public key must be Ed25519")
    return key


def load_private_key(path: Path, password: bytes | None = None) -> Ed25519PrivateKey:
    key = load_ssh_private_key(path.read_bytes(), password=password)
    if not isinstance(key, Ed25519PrivateKey):
        raise TokenError("GVS private key must be Ed25519")
    return key


def public_openssh(key: Ed25519PrivateKey) -> str:
    raw = key.public_key().public_bytes(Encoding.OpenSSH, PublicFormat.OpenSSH)
    return raw.decode() + " gvs-test\n"


def sign_token(
    private_key: Ed25519PrivateKey,
    box_id: str,
    nonce: str,
    ttl_s: int = DEFAULT_TTL_S,
    now: float | None = None,
) -> str:
    ttl_s = min(max(int(ttl_s), 1), MAX_TTL_S)
    now_i = int(now if now is not None else time.time())
    payload = {"v": 1, "sub": SUBJECT, "box": box_id, "exp": now_i + ttl_s, "n": nonce}
    body = json.dumps(payload, separators=(",", ":")).encode()
    return f"{_b64e(body)}.{_b64e(private_key.sign(body))}"


def verify_token(
    token: str,
    store: BoxStore,
    public_key: Ed25519PublicKey | None = None,
    now: float | None = None,
) -> dict:
    try:
        body_b64, sig_b64 = token.split(".", 1)
        body = _b64d(body_b64)
        payload = json.loads(body)
    except (ValueError, json.JSONDecodeError) as exc:
        raise TokenError("malformed token") from exc
    key = public_key or load_public_key()
    try:
        key.verify(_b64d(sig_b64), body)
    except InvalidSignature as exc:
        raise TokenError("bad signature") from exc
    now_i = int(now if now is not None else time.time())
    if payload.get("sub") != SUBJECT:
        raise TokenError("bad subject")
    if payload.get("box") != store.box_id:
        raise TokenError("wrong box")
    if int(payload.get("exp", 0)) < now_i:
        raise TokenError("expired")
    nonce = payload.get("n")
    if not nonce or not store.use_nonce(str(nonce)):
        raise TokenError("replayed")
    store.log("gvs", "gvs_login", f"nonce={nonce}", source="auth")
    return payload
