"""Password hashing, login rate limiting and signed session tokens."""
import base64
import hashlib
import hmac
import os
import time

_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, salt_hex, digest_hex = stored.split("$")
        if algo != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=_N, r=_R, p=_P)
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False


class LoginLimiter:
    """After max_attempts wrong passwords in a row, refuse logins for lockout_seconds."""

    def __init__(self, max_attempts: int = 5, lockout_seconds: float = 900, clock=time.monotonic):
        self.max_attempts = max_attempts
        self.lockout_seconds = lockout_seconds
        self.clock = clock
        self.failures = 0
        self.locked_until = 0.0

    def locked(self) -> bool:
        if self.locked_until and self.clock() >= self.locked_until:
            self.locked_until = 0.0
            self.failures = 0
        return self.locked_until > 0

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.max_attempts:
            self.locked_until = self.clock() + self.lockout_seconds

    def reset(self) -> None:
        self.failures = 0
        self.locked_until = 0.0


def _sign(secret: str, payload: str) -> str:
    mac = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


def make_session(secret: str, now: float, days: int = 30) -> str:
    payload = str(int(now + days * 86400))
    return f"{payload}.{_sign(secret, payload)}"


def check_session(secret: str, token: str, now: float) -> bool:
    if not token or "." not in token:
        return False
    payload, sig = token.split(".", 1)
    if not hmac.compare_digest(sig, _sign(secret, payload)):
        return False
    try:
        return int(payload) > now
    except ValueError:
        return False
