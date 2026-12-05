"""TOTP per RFC 6238 (pyotp) with replay protection; QR code as SVG data URI (segno)."""

import base64
import secrets

import pyotp
import segno
from pyotp.exceptions import OTPVerificationError

ISSUER = "Business-Agent"
VALID_WINDOW = 1  # tolerate one time step of clock drift (RFC 6238)
CODE_DIGITS = 6
RECOVERY_CODE_COUNT = 10
_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 32 symbols = 5 bits each
_RECOVERY_LENGTH = 16  # 80 bits


def new_secret() -> str:
    """160-bit secret, base32 without padding (32 characters)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def provisioning_uri(secret: str, account: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name=ISSUER)


def qr_svg_data_uri(uri: str) -> str:
    return segno.make(uri, error="m", micro=False).svg_data_uri(scale=5)


def verify_code(
    secret: str, code: str, last_timecode: int | None, *, for_time: float | None = None
) -> int | None:
    """Return the accepted time step, or None if the code is wrong or was already used."""
    normalized = code.replace(" ", "").strip()
    if len(normalized) != CODE_DIGITS or not normalized.isascii() or not normalized.isdigit():
        return None
    try:
        timecode = pyotp.TOTP(secret).verify_and_get_timecode(
            normalized, for_time=for_time, valid_window=VALID_WINDOW
        )
    except OTPVerificationError:
        return None
    if last_timecode is not None and timecode <= last_timecode:
        return None
    return timecode


def _new_code() -> str:
    raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(_RECOVERY_LENGTH))
    return "-".join(raw[i : i + 4] for i in range(0, _RECOVERY_LENGTH, 4))


def new_recovery_codes() -> list[str]:
    return [_new_code() for _ in range(RECOVERY_CODE_COUNT)]


def new_setup_code() -> str:
    """The code for setting up the second factor, in the format of the recovery codes."""
    return _new_code()


def normalize_recovery_code(code: str) -> str:
    return code.upper().replace("-", "").replace(" ", "").strip()
