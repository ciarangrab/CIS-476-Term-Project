"""Password and security-answer hashing (PBKDF2-HMAC-SHA256, standard library only)."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets

_PREFIX = "pbkdf2_sha256"
# Iterations are stored inside each hash, so changing this never breaks existing hashes.
# The environment override exists so the test suite can run quickly.
_ITERATIONS = int(os.environ.get("DRIVESHARE_PBKDF2_ITERATIONS", "210000"))


def hash_secret(secret: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", secret.encode("utf-8"), salt, _ITERATIONS)
    return f"{_PREFIX}${_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_secret(secret: str, stored: str) -> bool:
    try:
        prefix, iterations, salt_hex, digest_hex = stored.split("$")
        if prefix != _PREFIX:
            return False
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac(
            "sha256", secret.encode("utf-8"), bytes.fromhex(salt_hex), int(iterations)
        )
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(actual, expected)


def normalize_answer(answer: str) -> str:
    """Security answers are compared case-insensitively and ignore surrounding spaces."""
    return answer.strip().lower()
