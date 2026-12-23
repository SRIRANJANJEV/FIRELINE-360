"""Password hashing and token primitives (standard library only).

- Passwords: scrypt (memory-hard KDF, hashlib; N=2^17, r=8, p=1 by default = OWASP minimum) with a per-password random salt. Format:
  scrypt$<n>$<r>$<p>$<salt_b64>$<hash_b64>. Verification is constant-time. Plaintext is never stored or logged.
- Tokens: 256-bit random URL-safe strings. Only their SHA-256 digest is stored, so a database leak does not yield
  usable sessions. Opaque server-side tokens need no signing secret and can be revoked instantly.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

SCRYPT_R, SCRYPT_P, DKLEN = 8, 1, 32


def _n() -> int:
    from app.core.config import settings
    return int(settings.auth_scrypt_n)


def _maxmem(n: int, r: int) -> int:
    return 128 * r * n * 2 + (1 << 20)  # scrypt needs ~128*r*N bytes; hashlib's default cap is 32 MiB


MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 256


class PasswordPolicyError(ValueError):
    pass


def check_password_policy(password: str, email: str | None = None) -> None:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise PasswordPolicyError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise PasswordPolicyError("Password is too long")
    classes = sum([any(c.islower() for c in password), any(c.isupper() for c in password), any(c.isdigit() for c in password),
                   any(not c.isalnum() for c in password)])
    if classes < 3:
        raise PasswordPolicyError("Password must mix at least three of: lowercase, uppercase, digits, symbols")
    if email and email.split("@")[0].lower() in password.lower() and len(email.split("@")[0]) >= 4:
        raise PasswordPolicyError("Password must not contain the email name")


def hash_password(password: str) -> str:
    salt, n = secrets.token_bytes(16), _n()
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=SCRYPT_R, p=SCRYPT_P, dklen=DKLEN, maxmem=_maxmem(n, SCRYPT_R))
    return "$".join(["scrypt", str(n), str(SCRYPT_R), str(SCRYPT_P), base64.b64encode(salt).decode(), base64.b64encode(dk).decode()])


def needs_rehash(stored: str | None) -> bool:
    """True when a stored hash uses weaker parameters than the current configuration."""
    try:
        algo, n, r, p, _, _ = (stored or "").split("$")
        return algo != "scrypt" or int(n) < _n() or int(r) < SCRYPT_R
    except ValueError:
        return True


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        # Burn comparable time so unknown accounts are not distinguishable by timing.
        n = _n()
        hashlib.scrypt(b"x", salt=b"0" * 16, n=n, r=SCRYPT_R, p=SCRYPT_P, dklen=DKLEN, maxmem=_maxmem(n, SCRYPT_R))
        return False
    try:
        algo, n, r, p, salt_b64, dk_b64 = stored.split("$")
        if algo != "scrypt":
            return False
        dk = hashlib.scrypt(password.encode("utf-8"), salt=base64.b64decode(salt_b64), n=int(n), r=int(r), p=int(p),
                            dklen=len(base64.b64decode(dk_b64)), maxmem=_maxmem(int(n), int(r)))
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except (ValueError, TypeError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
