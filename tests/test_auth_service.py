import pytest

from docpilot.services.auth_service import (
    InvalidTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_hash_and_verify_password():
    hashed = hash_password("s3cret-pass!")
    assert hashed != "s3cret-pass!"
    assert verify_password("s3cret-pass!", hashed) is True
    assert verify_password("wrong-pass", hashed) is False


def test_create_and_decode_access_token(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-with-32-bytes-len!")
    token = create_access_token("user-123", "alice@example.com")
    payload = decode_access_token(token)
    assert payload.user_id == "user-123"
    assert payload.email == "alice@example.com"


def test_decode_expired_or_tampered_token_raises(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-secret-key-with-32-bytes-len!")
    expired = create_access_token("user-123", "alice@example.com", expires_minutes=-1)
    with pytest.raises(InvalidTokenError):
        decode_access_token(expired)

    with pytest.raises(InvalidTokenError):
        decode_access_token("not-a-jwt")
