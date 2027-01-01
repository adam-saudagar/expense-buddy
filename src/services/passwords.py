import hashlib
import hmac
import secrets

_PBKDF2_ITERATIONS = 200_000
_SALT_BYTES = 16
_PREFIX = "pbkdf2_sha256"


def hash_password(password: str) -> str:
    """
    Input: a plaintext password.
    Output: an encoded string "pbkdf2_sha256$<iterations>$<salt_hex>$<hash_hex>" for
    storing in viewers.password_hash; a fresh random salt is generated each call.
    """
    salt = secrets.token_bytes(_SALT_BYTES)
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS
    )
    return f"{_PREFIX}${_PBKDF2_ITERATIONS}${salt.hex()}${derived.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    """
    Input: a plaintext password and a stored encoded hash.
    Output: True when the password matches, compared in constant time; False when it
    does not match or the stored value is malformed.
    """
    try:
        prefix, iterations_text, salt_hex, hash_hex = encoded.split("$")
        if prefix != _PREFIX:
            return False
        iterations = int(iterations_text)
        if iterations <= 0:
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (AttributeError, ValueError):
        return False
    derived = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return hmac.compare_digest(derived, expected)
