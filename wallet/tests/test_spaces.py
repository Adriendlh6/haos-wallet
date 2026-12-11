from __future__ import annotations

import json

from app import auth, db, spaces


def enable_multi(tmp_path, monkeypatch):
    options = tmp_path / "options.json"
    options.write_text(json.dumps({"multi_user": True}), encoding="utf-8")
    monkeypatch.setenv("WALLET_OPTIONS_PATH", str(options))
    monkeypatch.setenv("WALLET_MULTI_USER", "1")
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "wallet.db")
    spaces._initialized_paths.clear()
    assert spaces.configure_from_options() is True


def as_user(client, user_id, name="Alice", login=None):
    headers = {
        "X-Remote-User-Id": user_id,
        "X-Remote-User-Display-Name": name,
    }
    if login is not None:
        headers["X-Remote-User-Name"] = login
    return {"headers": headers}


def test_single_user_mode_unchanged(client, accounts):
    assert spaces.multi_user_enabled() is False
    accounts("Courant")
    assert len(client.get("/api/accounts").json()) == 1
    health = client.get("/api/health").json()
    assert health["multi_user"] is False
    assert "space" not in health


def test_multi_user_requires_header(tmp_path, monkeypatch):
    enable_multi(tmp_path, monkeypatch)
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        assert client.get("/api/health").json()["multi_user"] is True
        assert client.get("/api/accounts").status_code == 401
        assert client.get("/api/accounts", **as_user(client, "user-a")).status_code == 200


def test_spaces_are_isolated(tmp_path, monkeypatch):
    enable_multi(tmp_path, monkeypatch)
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        alice = as_user(client, "alice", "Alice")
        bob = as_user(client, "bob", "Bob")
        created = client.post(
            "/api/accounts",
            json={"name": "Courant Alice", "currency": "EUR"},
            **alice,
        )
        assert created.status_code == 201, created.text

        assert [a["name"] for a in client.get("/api/accounts", **alice).json()] == [
            "Courant Alice"
        ]
        assert client.get("/api/accounts", **bob).json() == []
        assert (tmp_path / "spaces" / "alice" / "wallet.db").exists()
        assert (tmp_path / "spaces" / "bob" / "wallet.db").exists()

        status = client.get("/api/auth/status", **alice).json()
        assert status["space"] == {"id": "alice", "name": "Alice"}


def test_first_user_inherits_legacy_database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "wallet.db")
    spaces._initialized_paths.clear()
    spaces.configure_from_options()  # off for seed
    import asyncio

    asyncio.run(db.init_db())
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        client.post("/api/accounts", json={"name": "Legacy", "currency": "EUR"})

    enable_multi(tmp_path, monkeypatch)
    with TestClient(app) as client:
        first = as_user(client, "owner", "Owner")
        second = as_user(client, "other", "Other")
        names = [a["name"] for a in client.get("/api/accounts", **first).json()]
        assert names == ["Legacy"]
        assert client.get("/api/accounts", **second).json() == []
        assert not (tmp_path / "wallet.db").exists()
        assert (tmp_path / "spaces" / ".legacy_claimed").read_text(encoding="utf-8") == "owner"


def test_reset_lock_clears_all_spaces(tmp_path, monkeypatch):
    enable_multi(tmp_path, monkeypatch)
    options = tmp_path / "options.json"
    from fastapi.testclient import TestClient
    from app.main import app
    import asyncio

    with TestClient(app) as client:
        for user_id in ("alice", "bob"):
            headers = as_user(client, user_id)["headers"]
            setup = client.post(
                "/api/auth/setup",
                json={"password": "secret", "timeout_minutes": 5},
                headers=headers,
            )
            assert setup.status_code == 200, setup.text
            assert client.get("/api/accounts", headers=headers).status_code == 401

        options.write_text(
            json.dumps({"multi_user": True, "reset_lock": True}), encoding="utf-8"
        )
        assert asyncio.run(auth.apply_reset_option()) is True
        for user_id in ("alice", "bob"):
            headers = as_user(client, user_id)["headers"]
            assert client.get("/api/accounts", headers=headers).status_code == 200


def test_ingress_user_exposed_without_multi_user(client):
    headers = {
        "X-Remote-User-Id": "hass-1",
        "X-Remote-User-Display-Name": "Camille",
        "X-Remote-User-Name": "camille",
    }
    health = client.get("/api/health", headers=headers).json()
    assert health["multi_user"] is False
    assert health["user"] == {
        "id": "hass-1",
        "name": "Camille",
        "login": "camille",
    }
    assert "space" not in health


def test_direct_login_selects_space(tmp_path, monkeypatch):
    enable_multi(tmp_path, monkeypatch)
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        alice = as_user(client, "alice", "Alice", login="alice")
        bob = as_user(client, "bob", "Bob", login="bob")
        for who, password in ((alice, "secret-a"), (bob, "secret-b")):
            setup = client.post(
                "/api/auth/setup",
                json={"password": password, "timeout_minutes": 5},
                **who,
            )
            assert setup.status_code == 200, setup.text
            client.post(
                "/api/accounts",
                json={"name": f"Compte {who['headers']['X-Remote-User-Display-Name']}", "currency": "EUR"},
                headers={
                    **who["headers"],
                    "X-Wallet-Token": setup.json()["token"],
                },
            )

        status = client.get("/api/auth/status").json()
        assert status["requires_username"] is True
        assert status["unlocked"] is False

        bad = client.post(
            "/api/auth/unlock",
            json={"username": "alice", "password": "wrong"},
        )
        assert bad.status_code == 401

        unknown = client.post(
            "/api/auth/unlock",
            json={"username": "charlie", "password": "secret-a"},
        )
        assert unknown.status_code == 401
        assert unknown.json()["detail"] == "Identifiant inconnu"

        unlocked = client.post(
            "/api/auth/unlock",
            json={"username": "Alice", "password": "secret-a"},
        )
        assert unlocked.status_code == 200, unlocked.text
        body = unlocked.json()
        assert body["user"]["id"] == "alice"
        token = body["token"]
        names = [
            a["name"]
            for a in client.get(
                "/api/accounts", headers={"X-Wallet-Token": token}
            ).json()
        ]
        assert names == ["Compte Alice"]

        bob_unlock = client.post(
            "/api/auth/unlock",
            json={"username": "bob", "password": "secret-b"},
        )
        bob_token = bob_unlock.json()["token"]
        bob_names = [
            a["name"]
            for a in client.get(
                "/api/accounts", headers={"X-Wallet-Token": bob_token}
            ).json()
        ]
        assert bob_names == ["Compte Bob"]


def test_backup_import_export_are_space_scoped(tmp_path, monkeypatch):
    enable_multi(tmp_path, monkeypatch)
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        alice = as_user(client, "alice", "Alice")
        bob = as_user(client, "bob", "Bob")
        created = client.post(
            "/api/accounts",
            json={"name": "Compte Alice", "currency": "EUR"},
            **alice,
        )
        assert created.status_code == 201, created.text
        backup = client.get("/api/backup/export", **alice)
        assert backup.status_code == 200, backup.text

        # Bob has empty space and importing Alice backup should only affect Bob.
        assert client.get("/api/accounts", **bob).json() == []
        imported = client.post("/api/backup/import", json=backup.json(), **bob)
        assert imported.status_code == 200, imported.text
        bob_names = [a["name"] for a in client.get("/api/accounts", **bob).json()]
        alice_names = [a["name"] for a in client.get("/api/accounts", **alice).json()]
        assert bob_names == ["Compte Alice"]
        assert alice_names == ["Compte Alice"]
