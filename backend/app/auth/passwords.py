from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError

MIN_LENGTH = 10
_hasher = PasswordHasher()
_dummy = _hasher.hash("not a real password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify(stored: str | None, password: str) -> bool:
    """Takes the same time whether or not the account exists."""
    try:
        _hasher.verify(stored or _dummy, password)
    except (Argon2Error, InvalidHashError):
        return False
    return stored is not None
