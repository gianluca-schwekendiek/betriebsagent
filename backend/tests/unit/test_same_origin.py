import pytest

from app.api.security import is_same_origin

ORIGIN = "https://localhost:8443"


@pytest.mark.parametrize(
    ("headers", "expected"),
    [
        ({"sec-fetch-site": "same-origin", "origin": ORIGIN}, True),
        ({"sec-fetch-site": "same-origin"}, True),
        ({"origin": ORIGIN}, True),
        ({"sec-fetch-site": "cross-site", "origin": ORIGIN}, False),
        ({"sec-fetch-site": "same-site"}, False),
        ({"origin": "https://evil.example"}, False),
        ({}, False),
    ],
)
def test_is_same_origin(headers: dict[str, str], expected: bool) -> None:
    assert is_same_origin(headers, ORIGIN) is expected
