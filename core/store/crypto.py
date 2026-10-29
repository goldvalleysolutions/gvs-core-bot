"""AES-GCM master key for secrets in ``bot.db``. The key lives at ``/data/bot.key`` (0600)."""

from __future__ import annotations

import os
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

KEY_BYTES = 32
NONCE_BYTES = 12
KEY_MODE = 0o600


class MasterKey:
    """Random 32-byte key, created once per volume."""

    def __init__(self, path: Path) -> None:
        self.path = path
        if path.exists():
            self.raw = path.read_bytes()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.raw = os.urandom(KEY_BYTES)
            path.write_bytes(self.raw)
            os.chmod(path, KEY_MODE)
        if len(self.raw) != KEY_BYTES:
            raise ValueError(f"bot.key must be {KEY_BYTES} bytes")
        self._aes = AESGCM(self.raw)

    def encrypt(self, plaintext: str) -> bytes:
        nonce = os.urandom(NONCE_BYTES)
        return nonce + self._aes.encrypt(nonce, plaintext.encode(), None)

    def decrypt(self, blob: bytes) -> str:
        return self._aes.decrypt(blob[:NONCE_BYTES], blob[NONCE_BYTES:], None).decode()
