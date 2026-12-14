"""
Password hashing and login tokens.

* Passwords are never stored. We store a bcrypt hash: a slow, salted one-way
  function, so a leaked database doesn't reveal passwords.
* After login the server hands out a JWT (a signed token that says "this is
  user X until date Y"). The signature uses config.JWT_SECRET, so a client
  can read the token but cannot forge or change it.
"""
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app import config


def hash_password(password: str) -> str:
    """bcrypt hash of a password (includes a random salt)."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    """True if `password` matches the stored hash."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:  # malformed hash
        return False


def create_token(user_id: str) -> str:
    """Signed JWT that identifies the user for config.TOKEN_DAYS days."""
    expires = datetime.now(timezone.utc) + timedelta(days=config.TOKEN_DAYS)
    return jwt.encode({"sub": user_id, "exp": expires}, config.JWT_SECRET, algorithm=config.JWT_ALGORITHM)


def read_token(token: str) -> str | None:
    """User id inside a valid token, or None if it is forged, broken or expired."""
    try:
        payload = jwt.decode(token, config.JWT_SECRET, algorithms=[config.JWT_ALGORITHM])
    except jwt.PyJWTError:
        return None
    return payload.get("sub")
