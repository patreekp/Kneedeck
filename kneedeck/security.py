"""Optional PIN for the configuration and every write action (DESIGN.md §3.10).

The hash lives in .env as KNEEDECK_PIN_HASH ("pbkdf2_sha256$<iterations>$<salt hex>$<hash hex>").
Clients send the PIN in the `X-Kneedeck-Pin` header. Without a PIN set, everything is open (home LAN).
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

from fastapi import HTTPException, Request

PIN_KEY = "KNEEDECK_PIN_HASH"
HEADER = "X-Kneedeck-Pin"
_ITER = 200_000
_VERIFIED: set[bytes] = set()   # sha256(pin + stored hash) of PINs already checked


def hash_pin(pin: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, _ITER)
    return f"pbkdf2_sha256${_ITER}${salt.hex()}${h.hex()}"


def verify_pin(pin: str, stored: str) -> bool:
    try:
        algo, it, salt, h = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        calc = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(calc.hex(), h)
    except (ValueError, TypeError):
        return False


def require_pin(request: Request) -> None:
    """FastAPI dependency for write endpoints."""
    stored = request.app.state.settings.secret(PIN_KEY)
    if not stored:
        return
    pin = request.headers.get(HEADER, "")
    key = hashlib.sha256(f"{pin}:{stored}".encode()).digest()
    if key in _VERIFIED:          # the live link sends a position every second: don't redo PBKDF2 each time
        return
    if not verify_pin(pin, stored):
        raise HTTPException(status_code=401, detail="pin")
    if len(_VERIFIED) > 32:
        _VERIFIED.clear()
    _VERIFIED.add(key)
