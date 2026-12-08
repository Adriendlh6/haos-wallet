from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import db  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "wallet.db"
    monkeypatch.setattr(db, "DB_PATH", path)
    return path


@pytest.fixture()
def client(db_path):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def accounts(client):
    def make(name: str, currency: str = "EUR", initial_balance: float = 0):
        response = client.post(
            "/api/accounts",
            json={"name": name, "currency": currency, "initial_balance": initial_balance},
        )
        assert response.status_code == 201, response.text
        return response.json()

    return make
