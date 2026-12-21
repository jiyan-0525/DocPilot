import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

_DEV_JWT_SECRET = "docpilot-dev-secret-change-in-production"
_ALGORITHM = "HS256"
_DEFAULT_EXPIRE_MINUTES = 60 * 24 * 7  # 7 days

_password_hasher = PasswordHash.recommended()


class InvalidTokenError(Exception):
    """Raised when an access token is missing, malformed, or expired."""


@dataclass(frozen=True)
class TokenPayload:
    user_id: str
    email: str


def _jwt_secret() -> str:
    return os.getenv("JWT_SECRET") or _DEV_JWT_SECRET


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored hash."""
    return _password_hasher.verify(password, password_hash)


def create_access_token(
    user_id: str,
    email: str,
    *,
    expires_minutes: int = _DEFAULT_EXPIRE_MINUTES,
) -> str:
    """Create a signed HS256 JWT access token for a user."""
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "email": email,
        "iat": now,
        "exp": now + timedelta(minutes=expires_minutes),
    }
    return jwt.encode(payload, _jwt_secret(), algorithm=_ALGORITHM)


def decode_access_token(token: str) -> TokenPayload:
    """Decode and validate an HS256 JWT access token."""
    try:
        payload = jwt.decode(token, _jwt_secret(), algorithms=[_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise InvalidTokenError("Invalid or expired access token") from exc

    user_id = payload.get("sub")
    email = payload.get("email")
    if not isinstance(user_id, str) or not user_id or not isinstance(email, str):
        raise InvalidTokenError("Token missing required claims")
    return TokenPayload(user_id=user_id, email=email)
