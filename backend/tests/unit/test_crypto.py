import base64
import secrets

import pytest
from cryptography.exceptions import InvalidTag

from app.auth.crypto import SecretBox


def _box() -> SecretBox:
    return SecretBox(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())


def test_roundtrip() -> None:
    box = _box()
    assert box.decrypt(box.encrypt(b"secret", b"aad"), b"aad") == b"secret"


def test_wrong_aad_or_tampering_fails() -> None:
    box = _box()
    blob = box.encrypt(b"secret", b"aad")
    with pytest.raises(InvalidTag):
        box.decrypt(blob, b"other")
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(InvalidTag):
        box.decrypt(tampered, b"aad")


def test_rejects_short_key() -> None:
    with pytest.raises(ValueError, match="32 bytes"):
        SecretBox(base64.urlsafe_b64encode(b"short").decode())
