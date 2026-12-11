from __future__ import annotations

import asyncio
import json
import sqlite3

import pytest

from app import auth, db

PASSWORD = "secret42"


@pytest.fixture(autouse=True)
def _reset_throttle():
    auth.reset_throttle()
    yield
    auth.reset_throttle()


def header(token: str) -> dict[str, str]:
    return {"X-Wallet-Token": token}


def enable_lock(client, password: str = PASSWORD, timeout: int = 5) -> str:
    response = client.post(
        "/api/auth/setup", json={"password": password, "timeout_minutes": timeout}
    )
    assert response.status_code == 200, response.text
    return response.json()["token"]


def test_api_is_open_until_a_password_is_configured(client):
    assert client.get("/api/accounts").status_code == 200
    status = client.get("/api/auth/status").json()
    assert status == {
        "enabled": False,
        "unlocked": True,
        "timeout_minutes": 5,
        "multi_user": False,
        "requires_username": False,
    }


def test_locked_api_requires_token(client):
    token = enable_lock(client)

    assert client.get("/api/accounts").status_code == 401
    assert client.get("/api/accounts").json() == {"detail": "locked"}
    assert client.get("/api/accounts", headers=header("wrong")).status_code == 401
    assert client.get("/api/accounts", headers=header(token)).status_code == 200
    # Public routes stay reachable.
    assert client.get("/api/health").status_code == 200
    status = client.get("/api/auth/status").json()
    assert status["enabled"] is True and status["unlocked"] is False
    status = client.get("/api/auth/status", headers=header(token)).json()
    assert status["unlocked"] is True


def test_setup_validation_and_second_setup(client):
    assert client.post("/api/auth/setup", json={"password": "abc"}).status_code == 422
    assert (
        client.post(
            "/api/auth/setup", json={"password": PASSWORD, "timeout_minutes": 0}
        ).status_code
        == 422
    )
    enable_lock(client)
    assert client.post("/api/auth/setup", json={"password": "another"}).status_code == 409


def test_password_is_stored_hashed(client, db_path):
    enable_lock(client)
    conn = sqlite3.connect(db_path)
    stored = conn.execute(
        "SELECT value FROM app_settings WHERE key = 'password_hash'"
    ).fetchone()[0]
    tokens = [r[0] for r in conn.execute("SELECT token_hash FROM auth_sessions")]
    conn.close()
    assert PASSWORD not in stored
    assert stored.startswith("scrypt$")
    assert all(len(t) == 64 for t in tokens)


def test_unlock_and_manual_lock(client):
    first = enable_lock(client)

    bad = client.post("/api/auth/unlock", json={"password": "nope"})
    assert bad.status_code == 401
    assert bad.json()["detail"] == "Mot de passe incorrect"

    response = client.post("/api/auth/unlock", json={"password": PASSWORD})
    assert response.status_code == 200
    token = response.json()["token"]
    assert token != first
    assert client.get("/api/accounts", headers=header(token)).status_code == 200

    assert client.post("/api/auth/lock", headers=header(token)).status_code == 204
    assert client.get("/api/accounts", headers=header(token)).status_code == 401
    # Other sessions are unaffected.
    assert client.get("/api/accounts", headers=header(first)).status_code == 200


def test_session_expires_after_inactivity(client, monkeypatch):
    clock = {"now": 1_000_000.0}
    monkeypatch.setattr(auth, "_now", lambda: clock["now"])
    token = enable_lock(client, timeout=5)

    clock["now"] += 4 * 60
    assert client.get("/api/accounts", headers=header(token)).status_code == 200
    # Activity slides the expiry window.
    clock["now"] += 4 * 60
    assert client.get("/api/accounts", headers=header(token)).status_code == 200
    clock["now"] += 6 * 60
    assert client.get("/api/accounts", headers=header(token)).status_code == 401
    # Expired sessions stay expired.
    assert client.get("/api/accounts", headers=header(token)).status_code == 401

    response = client.post("/api/auth/unlock", json={"password": PASSWORD})
    assert response.status_code == 200


def test_change_password_and_timeout(client):
    token = enable_lock(client)
    other = client.post("/api/auth/unlock", json={"password": PASSWORD}).json()["token"]

    wrong = client.post(
        "/api/auth/settings",
        headers=header(token),
        json={"current_password": "bad", "new_password": "newsecret"},
    )
    assert wrong.status_code == 401

    response = client.post(
        "/api/auth/settings",
        headers=header(token),
        json={"current_password": PASSWORD, "new_password": "newsecret", "timeout_minutes": 15},
    )
    assert response.status_code == 200
    assert response.json()["timeout_minutes"] == 15

    # Other sessions are closed, the current one stays valid.
    assert client.get("/api/accounts", headers=header(other)).status_code == 401
    assert client.get("/api/accounts", headers=header(token)).status_code == 200
    assert client.post("/api/auth/unlock", json={"password": PASSWORD}).status_code == 401
    assert client.post("/api/auth/unlock", json={"password": "newsecret"}).status_code == 200
    assert client.get("/api/auth/status").json()["timeout_minutes"] == 15


def test_settings_require_a_token(client):
    enable_lock(client)
    response = client.post(
        "/api/auth/settings", json={"current_password": PASSWORD, "timeout_minutes": 30}
    )
    assert response.status_code == 401


def test_disable_removes_the_lock(client):
    token = enable_lock(client)
    assert (
        client.post(
            "/api/auth/disable", headers=header(token), json={"current_password": "bad"}
        ).status_code
        == 401
    )
    response = client.post(
        "/api/auth/disable", headers=header(token), json={"current_password": PASSWORD}
    )
    assert response.status_code == 204
    assert client.get("/api/accounts").status_code == 200
    assert client.get("/api/auth/status").json()["enabled"] is False
    assert (
        client.post(
            "/api/auth/disable", json={"current_password": PASSWORD}
        ).status_code
        == 409
    )


def test_unlock_without_lock_is_refused(client):
    assert client.post("/api/auth/unlock", json={"password": PASSWORD}).status_code == 409


def test_failed_attempts_are_throttled(client, monkeypatch):
    clock = {"now": 5_000.0}
    monkeypatch.setattr(auth, "_now", lambda: clock["now"])
    enable_lock(client)

    for _ in range(auth.MAX_FREE_ATTEMPTS):
        response = client.post("/api/auth/unlock", json={"password": "nope"})
        assert response.status_code == 401
    # Even the right password is refused while blocked.
    blocked = client.post("/api/auth/unlock", json={"password": PASSWORD})
    assert blocked.status_code == 429
    assert "réessayez" in blocked.json()["detail"]

    clock["now"] += 10
    assert client.post("/api/auth/unlock", json={"password": PASSWORD}).status_code == 200
    # A success resets the counter.
    assert client.post("/api/auth/unlock", json={"password": "nope"}).status_code == 401


def test_reset_lock_option_removes_the_lock(client, db_path):
    enable_lock(client)
    assert client.get("/api/accounts").status_code == 401

    options = db_path.parent / "options.json"
    options.write_text(json.dumps({"reset_lock": False}), encoding="utf-8")
    assert asyncio.run(auth.apply_reset_option()) is False
    assert client.get("/api/accounts").status_code == 401

    options.write_text(json.dumps({"reset_lock": True}), encoding="utf-8")
    assert asyncio.run(auth.apply_reset_option()) is True
    assert client.get("/api/accounts").status_code == 200
    assert client.get("/api/auth/status").json()["enabled"] is False


def test_auth_tables_are_added_to_existing_v4_database(db_path, monkeypatch):
    original = list(db.MIGRATIONS)
    monkeypatch.setattr(db, "MIGRATIONS", original[:4])
    asyncio.run(db.init_db())

    conn = sqlite3.connect(db_path)
    conn.execute("INSERT INTO accounts (name) VALUES ('Courant')")
    conn.commit()
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "app_settings" not in tables
    conn.close()

    monkeypatch.setattr(db, "MIGRATIONS", original)
    asyncio.run(db.init_db())
    asyncio.run(db.init_db())  # idempotent

    conn = sqlite3.connect(db_path)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"app_settings", "auth_sessions"} <= tables
    assert conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 1
    assert conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == len(original)
    conn.close()
