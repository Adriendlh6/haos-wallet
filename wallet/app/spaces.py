"""Multi-user spaces: one Home Assistant user = one SQLite database.

When ``multi_user`` is enabled in the add-on options (or ``WALLET_MULTI_USER=1``),
each request is bound to ``/data/spaces/<user_id>/wallet.db`` using the ingress
header ``X-Remote-User-Id``. The first user to open the app after activation
inherits the legacy ``/data/wallet.db`` if it still exists.

Direct access (port 8099) uses a directory of known users and a token→user
session registry so unlock can select an space without ingress headers.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import db

USER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
LOGIN_SLUG_RE = re.compile(r"[^a-z0-9._@+-]+")

_current_path: ContextVar[Path | None] = ContextVar("wallet_db_path", default=None)
_current_space: ContextVar[Space | None] = ContextVar("wallet_space", default=None)
_multi_user = False
_initialized_paths: set[Path] = set()


@dataclass(frozen=True)
class Space:
    user_id: str
    name: str
    db_path: Path
    login: str = ""


def data_dir() -> Path:
    return db.DB_PATH.parent


def spaces_dir() -> Path:
    return data_dir() / "spaces"


def legacy_claim_path() -> Path:
    return spaces_dir() / ".legacy_claimed"


def options_path() -> Path:
    override = os.environ.get("WALLET_OPTIONS_PATH")
    return Path(override) if override else data_dir() / "options.json"


def read_options() -> dict[str, Any]:
    path = options_path()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def configure_from_options() -> bool:
    """Load multi_user from options.json / env. Returns whether it is enabled."""
    global _multi_user
    options = read_options()
    env = os.environ.get("WALLET_MULTI_USER", "").strip().lower()
    if env in {"1", "true", "yes", "on"}:
        _multi_user = True
    elif env in {"0", "false", "no", "off"}:
        _multi_user = False
    else:
        _multi_user = options.get("multi_user") is True
    return _multi_user


def multi_user_enabled() -> bool:
    return _multi_user


def current_db_path() -> Path:
    return _current_path.get() or db.DB_PATH


def current_space() -> Space | None:
    return _current_space.get()


def set_request_space(space: Space | None) -> tuple[Any, Any]:
    """Bind this request's DB; returns context tokens to reset later."""
    path_token = _current_path.set(space.db_path if space else None)
    space_token = _current_space.set(space)
    return path_token, space_token


def reset_request_space(tokens: tuple[Any, Any]) -> None:
    path_token, space_token = tokens
    _current_path.reset(path_token)
    _current_space.reset(space_token)


def _header_map(scope_headers: list[tuple[bytes, bytes]]) -> dict[str, str]:
    return {
        name.decode("latin-1").lower(): value.decode("latin-1")
        for name, value in scope_headers
    }


def _now() -> float:
    return time.time()


def slug_login(*candidates: str, fallback: str) -> str:
    """Pick a stable login slug from HA username / display name / id."""
    for raw in candidates:
        text = (raw or "").strip().casefold()
        if not text:
            continue
        cleaned = LOGIN_SLUG_RE.sub("-", text).strip("-._@+")
        if cleaned:
            return cleaned[:64]
    return fallback[:64]


def parse_identity(
    scope_headers: list[tuple[bytes, bytes]] | None = None,
    *,
    headers: dict[str, str] | None = None,
) -> dict[str, str] | None:
    """Read HA identity from ingress headers (no DB binding required)."""
    if headers is None:
        headers = _header_map(scope_headers or [])
    user_id = (headers.get("x-remote-user-id") or os.environ.get("WALLET_USER_ID") or "").strip()
    if not user_id or not USER_ID_RE.match(user_id):
        return None
    login_raw = (
        headers.get("x-remote-user-name") or os.environ.get("WALLET_USER_LOGIN") or ""
    ).strip()
    name = (
        headers.get("x-remote-user-display-name")
        or login_raw
        or os.environ.get("WALLET_USER_NAME")
        or user_id
    ).strip()
    login = slug_login(login_raw, name, fallback=user_id)
    return {"id": user_id, "name": name, "login": login}


def parse_user(
    scope_headers: list[tuple[bytes, bytes]] | None = None,
    *,
    headers: dict[str, str] | None = None,
) -> Space | None:
    """Build a Space from ingress headers or local env fallbacks."""
    identity = parse_identity(scope_headers, headers=headers)
    if identity is None:
        return None
    return Space(
        user_id=identity["id"],
        name=identity["name"],
        login=identity["login"],
        db_path=spaces_dir() / identity["id"] / "wallet.db",
    )


def claim_legacy_database(user_id: str) -> None:
    """Move the shared wallet.db into the first user's space, once."""
    legacy = db.DB_PATH
    claim = legacy_claim_path()
    spaces_dir().mkdir(parents=True, exist_ok=True)
    if claim.exists() or not legacy.exists():
        return
    target_dir = spaces_dir() / user_id
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "wallet.db"
    if target.exists():
        claim.write_text(user_id, encoding="utf-8")
        return
    # Exclusive claim marker first when possible; fall back if another process won.
    try:
        fd = os.open(claim, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(user_id)
    except FileExistsError:
        return
    try:
        shutil.move(str(legacy), str(target))
    except OSError:
        # Leave the claim so we do not hand the same legacy DB to someone else.
        pass


async def ensure_space_ready(space: Space) -> Space:
    """Claim legacy data if needed, then run migrations for this space."""
    claim_legacy_database(space.user_id)
    # Refresh path in case legacy was moved into this space.
    path = spaces_dir() / space.user_id / "wallet.db"
    if path != space.db_path or not space.login:
        space = Space(
            user_id=space.user_id,
            name=space.name,
            login=space.login or slug_login(space.name, fallback=space.user_id),
            db_path=path,
        )
    tokens = set_request_space(space)
    try:
        if path not in _initialized_paths:
            await db.init_db()
            _initialized_paths.add(path)
    finally:
        reset_request_space(tokens)
    if multi_user_enabled():
        upsert_directory_user(space)
    return space


def iter_space_db_paths() -> list[Path]:
    root = spaces_dir()
    if not root.exists():
        return []
    return sorted(root.glob("*/wallet.db"))


def space_public_dict(space: Space | None = None) -> dict[str, str] | None:
    space = space if space is not None else current_space()
    if space is None:
        return None
    return {"id": space.user_id, "name": space.name}


def user_public_dict(space: Space | None = None) -> dict[str, str] | None:
    space = space if space is not None else current_space()
    if space is None:
        return None
    return {
        "id": space.user_id,
        "name": space.name,
        "login": space.login or slug_login(space.name, fallback=space.user_id),
    }


# --------------------------------------------------------------- directory


def directory_path() -> Path:
    return spaces_dir() / "directory.json"


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def read_directory() -> dict[str, Any]:
    raw = _read_json(directory_path(), {"users": {}})
    users = raw.get("users") if isinstance(raw, dict) else {}
    return {"users": users if isinstance(users, dict) else {}}


def upsert_directory_user(space: Space) -> None:
    directory = read_directory()
    users = directory["users"]
    login = space.login or slug_login(space.name, fallback=space.user_id)
    users[space.user_id] = {"login": login, "name": space.name}
    _write_json(directory_path(), {"users": users})


def resolve_directory_user(username: str) -> Space | None:
    """Match username (case-insensitive) against login or display name."""
    needle = (username or "").strip().casefold()
    if not needle:
        return None
    users = read_directory()["users"]
    for user_id, meta in users.items():
        if not isinstance(meta, dict) or not USER_ID_RE.match(user_id):
            continue
        login = str(meta.get("login") or "").strip()
        name = str(meta.get("name") or "").strip()
        if needle in {login.casefold(), name.casefold()}:
            return Space(
                user_id=user_id,
                name=name or login or user_id,
                login=login or slug_login(name, fallback=user_id),
                db_path=spaces_dir() / user_id / "wallet.db",
            )
    return None


def space_from_user_id(user_id: str) -> Space | None:
    if not user_id or not USER_ID_RE.match(user_id):
        return None
    meta = read_directory()["users"].get(user_id)
    name = user_id
    login = user_id
    if isinstance(meta, dict):
        name = str(meta.get("name") or user_id)
        login = str(meta.get("login") or slug_login(name, fallback=user_id))
    path = spaces_dir() / user_id / "wallet.db"
    if not path.exists() and not isinstance(meta, dict):
        return None
    return Space(user_id=user_id, name=name, login=login, db_path=path)


# --------------------------------------------------------- direct sessions


def direct_sessions_path() -> Path:
    return spaces_dir() / "direct_sessions.json"


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def read_direct_sessions() -> dict[str, Any]:
    raw = _read_json(direct_sessions_path(), {"sessions": {}})
    sessions = raw.get("sessions") if isinstance(raw, dict) else {}
    return {"sessions": sessions if isinstance(sessions, dict) else {}}


def register_direct_session(token: str, user_id: str, timeout_minutes: int) -> None:
    payload = read_direct_sessions()
    sessions = payload["sessions"]
    now = _now()
    cutoff = now - max(1, timeout_minutes) * 60
    sessions = {
        key: value
        for key, value in sessions.items()
        if isinstance(value, dict) and float(value.get("last_seen", 0)) >= cutoff
    }
    sessions[_token_hash(token)] = {"user_id": user_id, "last_seen": now}
    _write_json(direct_sessions_path(), {"sessions": sessions})


def touch_direct_session(token: str, timeout_minutes: int) -> str | None:
    """Refresh a direct session; return user_id or None if missing/expired."""
    if not token:
        return None
    payload = read_direct_sessions()
    sessions = payload["sessions"]
    key = _token_hash(token)
    entry = sessions.get(key)
    if not isinstance(entry, dict):
        return None
    now = _now()
    last_seen = float(entry.get("last_seen", 0))
    if now - last_seen > max(1, timeout_minutes) * 60:
        sessions.pop(key, None)
        _write_json(direct_sessions_path(), {"sessions": sessions})
        return None
    user_id = str(entry.get("user_id") or "")
    if not USER_ID_RE.match(user_id):
        sessions.pop(key, None)
        _write_json(direct_sessions_path(), {"sessions": sessions})
        return None
    entry["last_seen"] = now
    sessions[key] = entry
    _write_json(direct_sessions_path(), {"sessions": sessions})
    return user_id


def clear_direct_session(token: str | None) -> None:
    if not token:
        return
    payload = read_direct_sessions()
    sessions = payload["sessions"]
    if sessions.pop(_token_hash(token), None) is not None:
        _write_json(direct_sessions_path(), {"sessions": sessions})


def extract_wallet_token(scope_headers: list[tuple[bytes, bytes]]) -> str | None:
    for name, value in scope_headers:
        if name == b"x-wallet-token":
            text = value.decode("latin-1").strip()
            return text or None
    return None
