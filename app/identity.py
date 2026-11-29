"""Anonymous browser identity and recovery codes.

- The browser holds a random 256-bit token in an HttpOnly cookie; JavaScript never sees it.
- The database stores only HMAC-SHA256(server secret, token), so a database copy alone cannot be used to
  impersonate a browser.
- Recovery codes (100 random bits) are stored only as HMACs, are shown once, and are replaced after use.
The identity belongs to one browser profile on one website address (origin), not to a physical device.
"""
import hashlib
import hmac
import os
import re
import secrets
from pathlib import Path

COOKIE = "mm_id"
COOKIE_MAX_AGE = 400 * 24 * 3600  # browsers cap cookie lifetime at 400 days; refreshed on every visit
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
DEVICE_RE = re.compile(r"^[0-9a-f]{64}$")
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTVWXYZ23456789"  # no 0/O/1/I/L/U to avoid misreading
CODE_LEN = 21  # 21 symbols from 30 = ~103 bits of randomness


def load_secret(configured: str, path: Path) -> bytes:
    """Server secret for HMACs: DEVICE_SECRET from the environment, else a generated file (mode 600)."""
    if configured and len(configured) >= 32:
        return configured.encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32))
    return path.read_text().strip().encode()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def valid_token(token: str | None) -> bool:
    return bool(token) and bool(TOKEN_RE.match(token))


def device_hash(secret: bytes, token: str) -> str:
    return hmac.new(secret, b"device:" + token.encode(), hashlib.sha256).hexdigest()


def new_recovery_code() -> str:
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LEN))
    return "-".join(raw[i:i + 7] for i in range(0, CODE_LEN, 7))


def normalize_code(code: str) -> str:
    c = re.sub(r"[\s-]", "", (code or "").upper()).replace("0", "O").replace("1", "I")
    return c if len(c) == CODE_LEN and all(ch in CODE_ALPHABET for ch in c) else ""


def code_hash(secret: bytes, code: str) -> str:
    return hmac.new(secret, b"recovery:" + normalize_code(code).encode(), hashlib.sha256).hexdigest()
