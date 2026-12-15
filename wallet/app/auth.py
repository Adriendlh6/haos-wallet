"""Optional password lock: hashing, unlock sessions and brute-force throttling.

Everything relies on the standard library. A session token is random and only
its SHA-256 digest is stored. Sessions expire after ``lock_timeout_minutes`` of
inactivity (sliding expiry).
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time
from typing import Any

from . import db

SETTING_PASSWORD = "password_hash"
SETTING_TIMEOUT = "lock_timeout_minutes"
SETTING_PERIOD_START_DAY = "period_start_day"
DEFAULT_TIMEOUT_MINUTES = 5
MIN_TIMEOUT_MINUTES = 1
MAX_TIMEOUT_MINUTES = 1440
DEFAULT_PERIOD_START_DAY = 1
MIN_PERIOD_START_DAY = 1
MAX_PERIOD_START_DAY = 28

MAX_FREE_ATTEMPTS = 5
MAX_BLOCK_SECONDS = 300

_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1


def _now() -> float:
    """Current time (seconds); isolated so tests can simulate inactivity."""
    return time.time()


# --------------------------------------------------------------- passwords


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=32,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_hex, digest_hex = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(
            password.encode("utf-8"),
            salt=bytes.fromhex(salt_hex),
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(digest_hex) // 2,
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


# ---------------------------------------------------------------- throttle


class TooManyAttempts(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__(retry_after)
        self.retry_after = retry_after


_failures = 0
_blocked_until = 0.0


def reset_throttle() -> None:
    global _failures, _blocked_until
    _failures = 0
    _blocked_until = 0.0


def check_throttle() -> None:
    remaining = _blocked_until - _now()
    if remaining > 0:
        raise TooManyAttempts(int(remaining) + 1)


def register_failure() -> None:
    global _failures, _blocked_until
    _failures += 1
    if _failures >= MAX_FREE_ATTEMPTS:
        delay = min(MAX_BLOCK_SECONDS, 2 ** (_failures - MAX_FREE_ATTEMPTS + 1))
        _blocked_until = _now() + delay


# --------------------------------------------------------------- settings


async def get_setting(conn: Any, key: str) -> str | None:
    cursor = await conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,))
    row = await cursor.fetchone()
    return row["value"] if row else None


async def set_setting(conn: Any, key: str, value: str) -> None:
    await conn.execute(
        """
        INSERT INTO app_settings (key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
        """,
        (key, value),
    )


async def get_password_hash(conn: Any) -> str | None:
    return await get_setting(conn, SETTING_PASSWORD)


async def get_period_start_day(conn: Any) -> int:
    """Global reporting period start day (1 = calendar month, up to 28)."""
    raw = await get_setting(conn, SETTING_PERIOD_START_DAY)
    try:
        day = int(raw) if raw is not None else DEFAULT_PERIOD_START_DAY
    except (TypeError, ValueError):
        day = DEFAULT_PERIOD_START_DAY
    return max(MIN_PERIOD_START_DAY, min(MAX_PERIOD_START_DAY, day))


async def set_period_start_day(conn: Any, day: int) -> int:
    day = max(MIN_PERIOD_START_DAY, min(MAX_PERIOD_START_DAY, int(day)))
    await set_setting(conn, SETTING_PERIOD_START_DAY, str(day))
    return day


async def is_enabled(conn: Any) -> bool:
    return await get_password_hash(conn) is not None


async def get_timeout_minutes(conn: Any) -> int:
    value = await get_setting(conn, SETTING_TIMEOUT)
    try:
        return max(MIN_TIMEOUT_MINUTES, int(value)) if value else DEFAULT_TIMEOUT_MINUTES
    except ValueError:
        return DEFAULT_TIMEOUT_MINUTES


async def enable(conn: Any, password: str, timeout_minutes: int) -> None:
    await set_setting(conn, SETTING_PASSWORD, hash_password(password))
    await set_setting(conn, SETTING_TIMEOUT, str(timeout_minutes))
    await conn.commit()


async def disable(conn: Any) -> None:
    await conn.execute(
        "DELETE FROM app_settings WHERE key IN (?, ?)",
        (SETTING_PASSWORD, SETTING_TIMEOUT),
    )
    await conn.execute("DELETE FROM auth_sessions")
    await conn.commit()


# --------------------------------------------------------------- sessions


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def create_session(conn: Any) -> str:
    token = secrets.token_urlsafe(32)
    now = _now()
    timeout = await get_timeout_minutes(conn)
    # Opportunistic cleanup of expired sessions.
    await conn.execute(
        "DELETE FROM auth_sessions WHERE last_seen < ?", (now - timeout * 60,)
    )
    await conn.execute(
        "INSERT INTO auth_sessions (token_hash, last_seen) VALUES (?, ?)",
        (_token_hash(token), now),
    )
    await conn.commit()
    return token


async def validate_session(conn: Any, token: str | None) -> bool:
    """Return True if the token is valid, refreshing its inactivity timer."""
    if not token:
        return False
    token_hash = _token_hash(token)
    cursor = await conn.execute(
        "SELECT last_seen FROM auth_sessions WHERE token_hash = ?", (token_hash,)
    )
    row = await cursor.fetchone()
    if row is None:
        return False
    now = _now()
    timeout = await get_timeout_minutes(conn)
    if now - float(row["last_seen"]) > timeout * 60:
        await conn.execute(
            "DELETE FROM auth_sessions WHERE token_hash = ?", (token_hash,)
        )
        await conn.commit()
        return False
    await conn.execute(
        "UPDATE auth_sessions SET last_seen = ? WHERE token_hash = ?", (now, token_hash)
    )
    await conn.commit()
    return True


async def delete_session(conn: Any, token: str | None) -> None:
    if token:
        await conn.execute(
            "DELETE FROM auth_sessions WHERE token_hash = ?", (_token_hash(token),)
        )
        await conn.commit()


async def delete_other_sessions(conn: Any, token: str | None) -> None:
    await conn.execute(
        "DELETE FROM auth_sessions WHERE token_hash <> ?",
        (_token_hash(token) if token else "",),
    )
    await conn.commit()


# ------------------------------------------------------------ add-on reset


def options_path():
    from . import spaces

    return spaces.options_path()


async def apply_reset_option() -> bool:
    """Remove the lock when the add-on option ``reset_lock`` is enabled.

    In multi-user mode every space database is cleared so a forgotten password
    can always be recovered from the add-on configuration.
    """
    from . import spaces

    options = spaces.read_options()
    if options.get("reset_lock") is not True:
        return False

    if spaces.multi_user_enabled():
        paths = spaces.iter_space_db_paths()
        if db.DB_PATH.exists():
            paths = [db.DB_PATH, *paths]
        for path in paths:
            tokens = spaces.set_request_space(
                spaces.Space(user_id="_reset", name="_reset", db_path=path)
            )
            try:
                async with db.get_connection() as conn:
                    await disable(conn)
            finally:
                spaces.reset_request_space(tokens)
    else:
        async with db.get_connection() as conn:
            await disable(conn)
    print("reset_lock is enabled: the password lock has been removed.", flush=True)
    return True
