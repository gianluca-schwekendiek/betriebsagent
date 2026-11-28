import time

import pyotp

from app.auth import totp


def test_secret_has_160_bits() -> None:
    assert len(totp.new_secret()) == 32


def test_accepts_current_code_and_rejects_replay() -> None:
    secret = totp.new_secret()
    now = time.time()
    code = pyotp.TOTP(secret).at(now)
    timecode = totp.verify_code(secret, code, None, for_time=now)
    assert timecode is not None
    assert totp.verify_code(secret, code, timecode, for_time=now) is None


def test_accepts_next_step_after_use() -> None:
    secret = totp.new_secret()
    now = time.time()
    first = totp.verify_code(secret, pyotp.TOTP(secret).at(now), None, for_time=now)
    assert first is not None
    later = now + 30
    assert (
        totp.verify_code(secret, pyotp.TOTP(secret).at(later), first, for_time=later) == first + 1
    )


def test_rejects_malformed_codes() -> None:
    secret = totp.new_secret()
    arabic_indic_digits = "".join(chr(0x0661 + i) for i in range(6))
    for bad in ["", "12345", "1234567", "12a456", arabic_indic_digits]:
        assert totp.verify_code(secret, bad, None) is None


def test_recovery_codes_format() -> None:
    codes = totp.new_recovery_codes()
    assert len(codes) == totp.RECOVERY_CODE_COUNT
    assert len(set(codes)) == len(codes)
    assert all(len(totp.normalize_recovery_code(c)) == 16 for c in codes)


def test_provisioning_uri_and_qr() -> None:
    uri = totp.provisioning_uri(totp.new_secret(), "mitarbeiter@beispiel.test")
    assert uri.startswith("otpauth://totp/")
    assert "issuer=Business-Agent" in uri
    assert totp.qr_svg_data_uri(uri).startswith("data:image/svg+xml")
