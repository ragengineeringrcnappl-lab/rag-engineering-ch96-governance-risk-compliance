import pytest

from app.security.tokens import TokenError, issue_token, verify_token

SECRET = "unit-test-secret-of-sufficient-length-0123456789"


def test_round_trip_returns_claims_and_expiry():
    token = issue_token({"sub": "prod-lin", "roles": ["product_owner"]}, SECRET, 60, now=1_000)
    claims = verify_token(token, SECRET, now=1_030)
    assert claims["sub"] == "prod-lin"
    assert claims["roles"] == ["product_owner"]
    assert claims["exp"] == 1_060


def test_expired_token_is_refused_at_exact_expiry():
    token = issue_token({"sub": "x"}, SECRET, 60, now=1_000)
    with pytest.raises(TokenError, match="expired"):
        verify_token(token, SECRET, now=1_060)


def test_wrong_secret_is_a_bad_signature():
    token = issue_token({"sub": "x"}, SECRET, 60, now=1_000)
    with pytest.raises(TokenError, match="bad signature"):
        verify_token(token, "another-secret-value-that-is-long-enough-000", now=1_001)


def test_tampered_claims_are_refused():
    token = issue_token({"sub": "steward-park", "roles": ["data_steward"]}, SECRET, 60, now=1_000)
    payload, signature = token.split(".")
    forged = payload[:-1] + ("A" if payload[-1] != "A" else "B")
    with pytest.raises(TokenError):
        verify_token(f"{forged}.{signature}", SECRET, now=1_001)


@pytest.mark.parametrize("bad", ["", "no-dot-here", "a.b.c"])
def test_malformed_tokens_fail_closed(bad):
    with pytest.raises(TokenError):
        verify_token(bad, SECRET, now=1_000)
