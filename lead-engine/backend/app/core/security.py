import hashlib
import re
import secrets
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from .config import get_settings
from .timeutil import utcnow

_ph = PasswordHasher()
# Used to spend the same time on unknown emails as on wrong passwords.
DUMMY_HASH = _ph.hash("not-a-real-password-0")


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_problem(password: str) -> str | None:
    """Returns an error code, or None when the password is acceptable."""
    if len(password) < 8:
        return "password_too_short"
    if len(password) > 128:
        return "password_too_long"
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "password_needs_letter_and_digit"
    return None


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_jwt(subject: int | str, typ: str, minutes: int, **claims) -> str:
    now = utcnow()
    payload = {
        "sub": str(subject),
        "typ": typ,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=minutes)).timestamp()),
        **claims,
    }
    return jwt.encode(payload, get_settings().secret_key, algorithm="HS256")


def decode_jwt(token: str, typ: str) -> dict | None:
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return data if data.get("typ") == typ else None


def _fernet() -> Fernet:
    return Fernet(get_settings().encryption_key.encode())


def encrypt_secret(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt_secret(value: str) -> str | None:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return None


def secret_hint(value: str) -> str:
    """Last 4 characters only, for display: ••••a9F2."""
    return "••••" + value[-4:] if len(value) >= 12 else "••••"
