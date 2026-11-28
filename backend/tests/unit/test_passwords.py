import pytest

from app.auth import passwords


def test_hash_and_verify_roundtrip() -> None:
    hashed = passwords.hash_password("correct horse battery")
    assert passwords.verify_password("correct horse battery", hashed) == (True, None)
    assert passwords.verify_password("wrong password!!", hashed)[0] is False


@pytest.mark.parametrize("candidate", ["short", "x" * 129])
def test_policy_rejects_length(candidate: str) -> None:
    with pytest.raises(passwords.PasswordPolicyError):
        passwords.hash_password(candidate)
