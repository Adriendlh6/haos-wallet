"""Multi-user spaces: one Home Assistant user = one SQLite database.

When ``multi_user`` is enabled in the add-on options (or ``WALLET_MULTI_USER=1``),
each request is bound to ``/data/spaces/<user_id>/wallet.db`` using the ingress
header ``X-Remote-User-Id``. The first user to open the app after activation
inherits the legacy ``/data/wallet.db`` if it still exists.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import db

USER_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_current_path: ContextVar[Path | None] = ContextVar("wallet_db_path", default=None)
_current_space: ContextVar[Space | None] = ContextVar("wallet_space", default=None)
_multi_user = False
_initialized_paths: set[Path] = set()


@dataclass(frozen=True)
class Space:
    user_id: str
    name: str
    db_path: Path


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


def parse_user(
    scope_headers: list[tuple[bytes, bytes]] | None = None,
    *,
    headers: dict[str, str] | None = None,
) -> Space | None:
    """Build a Space from ingress headers or local env fallbacks."""
    if headers is None:
        headers = _header_map(scope_headers or [])
    user_id = (headers.get("x-remote-user-id") or os.environ.get("WALLET_USER_ID") or "").strip()
    if not user_id or not USER_ID_RE.match(user_id):
        return None
    name = (
        headers.get("x-remote-user-display-name")
        or headers.get("x-remote-user-name")
        or os.environ.get("WALLET_USER_NAME")
        or user_id
    ).strip()
    return Space(user_id=user_id, name=name, db_path=spaces_dir() / user_id / "wallet.db")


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


async def ensure_space_ready(space: Space) -> None:
    """Claim legacy data if needed, then run migrations for this space."""
    claim_legacy_database(space.user_id)
    # Refresh path in case legacy was moved into this space.
    path = spaces_dir() / space.user_id / "wallet.db"
    if path != space.db_path:
        space = Space(user_id=space.user_id, name=space.name, db_path=path)
    tokens = set_request_space(space)
    try:
        if path not in _initialized_paths:
            await db.init_db()
            _initialized_paths.add(path)
    finally:
        reset_request_space(tokens)


def iter_space_db_paths() -> list[Path]:
    root = spaces_dir()
    if not root.exists():
        return []
    return sorted(root.glob("*/wallet.db"))


def space_public_dict() -> dict[str, str] | None:
    space = current_space()
    if space is None:
        return None
    return {"id": space.user_id, "name": space.name}
