from __future__ import annotations

import asyncio
import sqlite3

from app import db


def post_tx(client, **payload):
    response = client.post("/api/transactions", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def set_reconciled(client, tx_id: int, value: bool):
    return client.put(f"/api/transactions/{tx_id}/reconciled", json={"reconciled": value})


def listing(client, **params):
    response = client.get("/api/transactions", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def transfer_legs(client, account_a: int, account_b: int):
    leg_a = listing(client, account_id=account_a)["items"][0]
    leg_b = listing(client, account_id=account_b)["items"][0]
    return leg_a, leg_b


def test_new_transactions_are_not_reconciled(client, accounts):
    account = accounts("Courant")
    tx = post_tx(client, type="expense", account_id=account["id"], amount=10, date="2026-03-01")
    assert tx["reconciled"] is False
    assert client.get(f"/api/transactions/{tx['id']}").json()["reconciled"] is False


def test_toggle_reconciled(client, accounts):
    account = accounts("Courant")
    tx = post_tx(client, type="expense", account_id=account["id"], amount=10, date="2026-03-01")

    response = set_reconciled(client, tx["id"], True)
    assert response.status_code == 200
    assert response.json()["reconciled"] is True
    assert client.get(f"/api/transactions/{tx['id']}").json()["reconciled"] is True

    response = set_reconciled(client, tx["id"], False)
    assert response.json()["reconciled"] is False


def test_unknown_transaction_and_invalid_payload(client):
    assert set_reconciled(client, 999, True).status_code == 404
    response = client.put("/api/transactions/1/reconciled", json={"reconciled": "peut-etre"})
    assert response.status_code == 422


def test_filter_by_reconciled(client, accounts):
    account = accounts("Courant")
    first = post_tx(client, type="expense", account_id=account["id"], amount=1, date="2026-03-01")
    post_tx(client, type="expense", account_id=account["id"], amount=2, date="2026-03-02")
    set_reconciled(client, first["id"], True)

    done = listing(client, reconciled="true")
    todo = listing(client, reconciled="false")
    everything = listing(client)
    assert [tx["id"] for tx in done["items"]] == [first["id"]]
    assert done["total"] == 1
    assert todo["total"] == 1 and todo["items"][0]["id"] != first["id"]
    assert everything["total"] == 2


def test_transfer_legs_are_reconciled_independently(client, accounts):
    source = accounts("Courant")
    target = accounts("Livret")
    post_tx(
        client,
        type="transfer",
        account_id=source["id"],
        to_account_id=target["id"],
        amount=50,
        date="2026-03-01",
    )
    out_leg, in_leg = transfer_legs(client, source["id"], target["id"])

    set_reconciled(client, out_leg["id"], True)
    out_leg, in_leg = transfer_legs(client, source["id"], target["id"])
    assert out_leg["reconciled"] is True
    assert in_leg["reconciled"] is False


def test_editing_keeps_reconciliation(client, accounts):
    source = accounts("Courant")
    target = accounts("Livret")
    other = accounts("Autre")
    post_tx(
        client,
        type="transfer",
        account_id=source["id"],
        to_account_id=target["id"],
        amount=50,
        date="2026-03-01",
    )
    out_leg, in_leg = transfer_legs(client, source["id"], target["id"])
    set_reconciled(client, out_leg["id"], True)
    set_reconciled(client, in_leg["id"], True)

    # Same destination: both legs stay reconciled.
    payload = {
        "type": "transfer",
        "account_id": source["id"],
        "to_account_id": target["id"],
        "amount": 60,
        "date": "2026-03-02",
    }
    assert client.put(f"/api/transactions/{out_leg['id']}", json=payload).status_code == 200
    out_leg, in_leg = transfer_legs(client, source["id"], target["id"])
    assert out_leg["reconciled"] is True and in_leg["reconciled"] is True
    assert in_leg["amount"] == 60

    # New destination: the recreated leg starts unreconciled.
    payload["to_account_id"] = other["id"]
    assert client.put(f"/api/transactions/{out_leg['id']}", json=payload).status_code == 200
    out_leg, in_leg = transfer_legs(client, source["id"], other["id"])
    assert out_leg["reconciled"] is True
    assert in_leg["reconciled"] is False

    # A plain transaction keeps its state when edited.
    tx = post_tx(client, type="expense", account_id=source["id"], amount=5, date="2026-03-03")
    set_reconciled(client, tx["id"], True)
    updated = client.put(
        f"/api/transactions/{tx['id']}",
        json={"type": "expense", "account_id": source["id"], "amount": 7, "date": "2026-03-03"},
    ).json()
    assert updated["reconciled"] is True


def test_reconciled_column_is_added_to_existing_v5_database(db_path, monkeypatch):
    original = list(db.MIGRATIONS)
    monkeypatch.setattr(db, "MIGRATIONS", original[:5])
    asyncio.run(db.init_db())

    conn = sqlite3.connect(db_path)
    conn.execute("INSERT INTO accounts (name) VALUES ('Courant')")
    conn.execute(
        "INSERT INTO transactions (account_id, amount, date) VALUES (1, -5, '2026-03-01')"
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(db, "MIGRATIONS", original)
    asyncio.run(db.init_db())
    asyncio.run(db.init_db())  # idempotent

    conn = sqlite3.connect(db_path)
    assert conn.execute("SELECT reconciled FROM transactions").fetchone()[0] == 0
    assert conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == len(original)
    conn.close()
