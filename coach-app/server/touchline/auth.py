"""Passwords, sign-in tokens and six-digit codes. Only fingerprints of secrets are stored, except the code key."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import struct
import threading
import time
from urllib.parse import quote

SCRYPT = {"n": 2**15, "r": 8, "p": 1, "dklen": 32, "maxmem": 64 * 1024 * 1024}
MIN_PASSWORD = 10


_AT_ONCE = threading.BoundedSemaphore(4)  # each check uses 32 MB, so a flood of them has to queue


def hash_password(password: str, salt: bytes | None = None) -> tuple[bytes, bytes]:
    salt = salt or secrets.token_bytes(16)
    with _AT_ONCE:
        return salt, hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)


_NOBODY = hash_password(secrets.token_urlsafe(12))


def check_password(password: str, user) -> bool:
    """Takes as long for an unknown email as for a known one."""
    salt, want = (user["salt"], user["hash"]) if user else _NOBODY
    return hmac.compare_digest(hash_password(password, salt)[1], want) and user is not None


def password_problem(password, email: str) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        return f"Use at least {MIN_PASSWORD} characters. A few random words work well."
    if len(password) > 200:
        return "Keep the password under 200 characters."
    if password.lower() in (email.lower(), "password12", "1234567890", "touchline1") or len(set(password)) < 4:
        return "That password is too easy to guess."
    return ""


def token() -> str:
    return secrets.token_urlsafe(32)


def fingerprint(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


def new_key() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode()


def code_at(key: str, step: int) -> str:
    """RFC 6238: the six digits an authenticator app shows."""
    mac = hmac.new(base64.b32decode(key), struct.pack(">Q", step), hashlib.sha1).digest()
    at = mac[-1] & 15
    return f"{(struct.unpack('>I', mac[at:at + 4])[0] & 0x7FFFFFFF) % 1000000:06d}"


def check_code(key: str, code: str, last: int) -> int:
    """The time step a code is good for, or 0. Each code works once."""
    now = int(time.time() // 30)
    code = "".join(c for c in str(code) if c.isdigit())
    for step in (now, now - 1, now + 1):
        if step > last and len(code) == 6 and hmac.compare_digest(code_at(key, step), code):
            return step
    return 0


def key_uri(key: str, email: str) -> str:
    return f"otpauth://totp/{quote('Touchline:' + email)}?secret={key}&issuer=Touchline"


def recovery_codes() -> tuple[list[str], str]:
    codes = [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(8)]
    return codes, json.dumps([fingerprint(c) for c in codes])


def spend_recovery(stored: str, code: str) -> str | None:
    """The remaining codes after using this one, or None if it isn't one of them."""
    left, mark = json.loads(stored), fingerprint(str(code).strip().lower())
    if mark not in left:
        return None
    left.remove(mark)
    return json.dumps(left)


class Limiter:
    """Slows down guessing: so many misses in a while, then a wait."""

    def __init__(self, most: int, seconds: int):
        self.most, self.seconds, self.miss, self.lock = most, seconds, {}, threading.Lock()

    def blocked(self, key: str) -> bool:
        with self.lock:
            now = time.time()
            if len(self.miss) > 5000:
                self.miss = {k: v for k, v in self.miss.items() if v and v[-1] > now - self.seconds}
            self.miss[key] = [t for t in self.miss.get(key, []) if t > now - self.seconds]
            return len(self.miss[key]) >= self.most

    def missed(self, key: str) -> None:
        with self.lock:
            self.miss.setdefault(key, []).append(time.time())

    def clear(self, key: str) -> None:
        with self.lock:
            self.miss.pop(key, None)
