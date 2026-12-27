"""Hashed tenant API keys.

The raw key is shown once, when it is created. Only the SHA-256 hash is
stored. A request is accepted when the hash of the presented key matches the
stored hash for that tenant. The comparison uses ``hmac.compare_digest`` so
the time taken does not depend on how many characters matched.

SHA-256 is enough here because the key is 32 random bytes, not a human
password. A slow password hash (bcrypt, argon2) would add latency to every
ingest call and would not make a random 256-bit key meaningfully harder to
guess.
"""

import hashlib
import hmac
import secrets


def hash_api_key(api_key: str) -> str:
    """Return the hex SHA-256 of ``api_key``. The raw key is not stored."""
    if not api_key:
        raise ValueError("api_key must not be empty")
    return hashlib.sha256(api_key.encode("utf-8")).hexdigest()


def api_key_matches(api_key: str, stored_hash: str) -> bool:
    """True when ``api_key`` hashes to ``stored_hash``."""
    if not api_key or not stored_hash:
        return False
    presented = hash_api_key(api_key)
    return hmac.compare_digest(presented, stored_hash)


def new_api_key() -> str:
    """Return a new random key. Print it once; store only ``hash_api_key``."""
    return secrets.token_urlsafe(32)
