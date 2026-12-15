from __future__ import annotations

import asyncio
import sqlite3

from app import db

from test_budgets import category_id, make_budget, spend


def create(client, **overrides):
    payload = {"name": "Compte"}
    payload.update(overrides)
    response = client.post("/api/accounts", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def dashboard(client, **params):
    params.setdefault("month", "2026-03")
    response = client.get("/api/dashboard", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_new_fields_have_defaults(client):
    account = create(client)
    assert account["bank_name"] == ""
    assert account["overdraft_limit"] == 0
    assert account["max_balance"] is None
    assert account["excluded"] is False
    assert account["archived"] is False
    assert account["color"] == "#0f6b56"


def test_create_and_update_advanced_fields(client):
    account = create(
        client,
        name="Compte courant",
        bank_name="  Ma Banque ",
        overdraft_limit=500,
        max_balance=10000,
        excluded=True,
        color="#112233",
    )
    assert account["bank_name"] == "Ma Banque"
    assert account["overdraft_limit"] == 500
    assert account["max_balance"] == 10000
    assert account["excluded"] is True
    assert account["color"] == "#112233"

    response = client.put(
        f"/api/accounts/{account['id']}",
        json={"bank_name": "Autre banque", "overdraft_limit": 100, "excluded": False},
    )
    assert response.status_code == 200, response.text
    updated = response.json()
    assert updated["bank_name"] == "Autre banque"
    assert updated["overdraft_limit"] == 100
    assert updated["excluded"] is False
    # Untouched fields are preserved.
    assert updated["max_balance"] == 10000
    assert updated["color"] == "#112233"
    assert updated["name"] == "Compte courant"


def test_max_balance_can_be_removed_with_null(client):
    account = create(client, max_balance=500)
    response = client.put(f"/api/accounts/{account['id']}", json={"max_balance": None})
    assert response.status_code == 200
    assert response.json()["max_balance"] is None

    # A null on any other field leaves it unchanged.
    response = client.put(
        f"/api/accounts/{account['id']}", json={"bank_name": "Banque", "overdraft_limit": None}
    )
    assert response.json()["overdraft_limit"] == 0
    assert response.json()["bank_name"] == "Banque"


def test_validations(client):
    bad_payloads = [
        {"overdraft_limit": -1},
        {"max_balance": 0},
        {"max_balance": -5},
        {"color": "rouge"},
        {"bank_name": "x" * 121},
    ]
    for extra in bad_payloads:
        response = client.post("/api/accounts", json={"name": "Compte", **extra})
        assert response.status_code == 422, extra

    account = create(client)
    for extra in bad_payloads:
        response = client.put(f"/api/accounts/{account['id']}", json=extra)
        assert response.status_code == 422, extra


def test_transaction_list_day_balances_for_account(client, accounts):
    account = accounts("Courant", initial_balance=100)
    post_tx(client, type="expense", account_id=account["id"], amount=30, date="2026-03-05")
    post_tx(client, type="income", account_id=account["id"], amount=50, date="2026-03-05")
    post_tx(client, type="expense", account_id=account["id"], amount=10, date="2026-03-06")

    data = client.get(
        "/api/transactions", params={"account_id": account["id"], "limit": 50}
    ).json()
    assert data["day_balances"]["2026-03-05"] == 120
    assert data["day_balances"]["2026-03-06"] == 110

    global_list = client.get("/api/transactions", params={"limit": 50}).json()
    assert global_list.get("day_balances") == {}


def test_excluded_account_is_ignored_by_dashboard(client, accounts):
    shown = accounts("Courant", initial_balance=100)
    hidden = create(client, name="Pro", initial_balance=1000, excluded=True)
    food = category_id(client, "Alimentation")
    spend(client, shown["id"], 30, "2026-03-10", food)
    spend(client, hidden["id"], 400, "2026-03-11", food)
    client.post(
        "/api/transactions",
        json={"type": "income", "account_id": hidden["id"], "amount": 900, "date": "2026-03-12"},
    )

    data = dashboard(client)
    assert data["expense"] == 30
    assert data["income"] == 0
    assert data["balances"] == [{"currency": "EUR", "balance": 70}]
    assert [item["total"] for item in data["spending_by_category"]] == [30]
    assert data["account_count"] == 2

    # The account itself still reports its own balance.
    accounts_by_id = {a["id"]: a for a in client.get("/api/accounts").json()}
    assert accounts_by_id[hidden["id"]]["balance"] == 1000 - 400 + 900


def test_excluded_account_is_ignored_by_budgets(client, accounts):
    shown = accounts("Courant")
    hidden = create(client, name="Pro", excluded=True)
    food = category_id(client, "Alimentation")
    spend(client, shown["id"], 50, "2026-03-05", food)
    spend(client, hidden["id"], 120, "2026-03-06", food)
    budget = make_budget(client, category_ids=[food])
    assert budget["spent"] == 50


def test_archived_account_is_hidden_from_totals_but_keeps_history(client, accounts):
    open_account = accounts("Courant", initial_balance=100)
    closed = create(client, name="Ancien", initial_balance=500)
    food = category_id(client, "Alimentation")
    spend(client, closed["id"], 20, "2026-03-04", food)
    tx = client.get("/api/transactions", params={"account_id": closed["id"]}).json()["items"][0]

    response = client.put(f"/api/accounts/{closed['id']}", json={"archived": True})
    assert response.status_code == 200
    assert response.json()["archived"] is True

    data = dashboard(client)
    assert data["balances"] == [{"currency": "EUR", "balance": 100}]
    assert data["account_count"] == 1
    # History stays in the analysis (account is archived but not excluded).
    assert data["expense"] == 20

    # No new transaction or transfer on a closed account.
    response = client.post(
        "/api/transactions",
        json={"type": "expense", "account_id": closed["id"], "amount": 5, "date": "2026-03-20"},
    )
    assert response.status_code == 400
    assert "clôturé" in response.json()["detail"]
    response = client.post(
        "/api/transactions",
        json={
            "type": "transfer",
            "account_id": open_account["id"],
            "to_account_id": closed["id"],
            "amount": 5,
            "date": "2026-03-20",
        },
    )
    assert response.status_code == 400

    # Existing transactions on the closed account can still be edited.
    response = client.put(
        f"/api/transactions/{tx['id']}",
        json={
            "type": "expense",
            "account_id": closed["id"],
            "amount": 25,
            "date": "2026-03-04",
            "category_id": food,
        },
    )
    assert response.status_code == 200, response.text

    # Reactivating allows new transactions again.
    client.put(f"/api/accounts/{closed['id']}", json={"archived": False})
    response = client.post(
        "/api/transactions",
        json={"type": "expense", "account_id": closed["id"], "amount": 5, "date": "2026-03-20"},
    )
    assert response.status_code == 201


def test_existing_transfer_with_archived_peer_remains_editable(client, accounts):
    source = accounts("Courant", initial_balance=100)
    target = accounts("Livret")
    response = client.post(
        "/api/transactions",
        json={
            "type": "transfer",
            "account_id": source["id"],
            "to_account_id": target["id"],
            "amount": 40,
            "date": "2026-03-03",
        },
    )
    assert response.status_code == 201, response.text
    transfer = response.json()
    client.put(f"/api/accounts/{target['id']}", json={"archived": True})

    response = client.put(
        f"/api/transactions/{transfer['id']}",
        json={
            "type": "transfer",
            "account_id": source["id"],
            "to_account_id": target["id"],
            "amount": 60,
            "date": "2026-03-03",
        },
    )
    assert response.status_code == 200, response.text


def test_only_closed_accounts_leaves_empty_dashboard(client):
    account = create(client, initial_balance=10, archived=True)
    data = dashboard(client)
    assert data["balances"] == []
    assert data["account_count"] == 0
    assert account["archived"] is True


def test_account_options_are_added_to_existing_v3_database(db_path, monkeypatch):
    original = list(db.MIGRATIONS)
    monkeypatch.setattr(db, "MIGRATIONS", original[:3])
    asyncio.run(db.init_db())

    conn = sqlite3.connect(db_path)
    conn.execute("INSERT INTO accounts (name, initial_balance) VALUES ('Courant', 12)")
    conn.commit()
    conn.close()

    monkeypatch.setattr(db, "MIGRATIONS", original)
    asyncio.run(db.init_db())
    asyncio.run(db.init_db())  # idempotent

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM accounts").fetchone()
    assert row["name"] == "Courant"
    assert row["initial_balance"] == 12
    assert row["bank_name"] == ""
    assert row["overdraft_limit"] == 0
    assert row["max_balance"] is None
    assert row["excluded"] == 0
    assert row["archived"] == 0
    assert row["color"] == "#0f6b56"
    assert conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == len(original)
    conn.close()


def post_tx(client, **payload):
    response = client.post("/api/transactions", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def test_transaction_notes_round_trip(client, accounts):
    account = accounts("Courant", initial_balance=100)
    created = post_tx(
        client,
        type="expense",
        account_id=account["id"],
        amount=12.5,
        date="2026-03-05",
        description="Course",
        notes="Ticket Carrefour à classer",
    )
    assert created["notes"] == "Ticket Carrefour à classer"
    updated = client.put(
        f"/api/transactions/{created['id']}",
        json={
            "type": "expense",
            "account_id": account["id"],
            "amount": 12.5,
            "date": "2026-03-05",
            "description": "Course",
            "notes": "Classé",
        },
    ).json()
    assert updated["notes"] == "Classé"
    fetched = client.get(f"/api/transactions/{created['id']}").json()
    assert fetched["notes"] == "Classé"


def summary(client, account_id, **params):
    response = client.get(f"/api/accounts/{account_id}/summary", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_account_summary_counts_only_that_account_and_month(client, accounts):
    main = accounts("Courant", initial_balance=100)
    other = accounts("Livret")
    post_tx(client, type="expense", account_id=main["id"], amount=30, date="2026-03-05")
    post_tx(client, type="expense", account_id=main["id"], amount=20, date="2026-03-31")
    post_tx(client, type="income", account_id=main["id"], amount=500, date="2026-03-10")
    post_tx(client, type="expense", account_id=main["id"], amount=99, date="2026-04-01")
    post_tx(client, type="expense", account_id=other["id"], amount=70, date="2026-03-06")

    data = summary(client, main["id"], month="2026-03")
    assert data["month"] == "2026-03"
    assert data["income"] == 500
    assert data["expense"] == 50
    assert data["net"] == 450
    assert data["transfer_in"] == 0
    assert data["transfer_out"] == 0
    assert data["transfer_net"] == 0
    assert data["inflow"] == 500
    assert data["outflow"] == 50
    assert data["balance_delta"] == 450
    assert data["previous"] == {
        "month": "2026-02",
        "income": 0,
        "expense": 0,
        "net": 0,
        "transfer_in": 0,
        "transfer_out": 0,
        "transfer_net": 0,
        "inflow": 0,
        "outflow": 0,
        "balance_delta": 0,
    }
    april = summary(client, main["id"], month="2026-04")
    assert april["expense"] == 99
    assert april["previous"] == {
        "month": "2026-03",
        "income": 500,
        "expense": 50,
        "net": 450,
        "transfer_in": 0,
        "transfer_out": 0,
        "transfer_net": 0,
        "inflow": 500,
        "outflow": 50,
        "balance_delta": 450,
    }
    assert summary(client, main["id"], month="2026-02") == {
        "month": "2026-02",
        "income": 0,
        "expense": 0,
        "net": 0,
        "transfer_in": 0,
        "transfer_out": 0,
        "transfer_net": 0,
        "inflow": 0,
        "outflow": 0,
        "balance_delta": 0,
        "previous": {
            "month": "2026-01",
            "income": 0,
            "expense": 0,
            "net": 0,
            "transfer_in": 0,
            "transfer_out": 0,
            "transfer_net": 0,
            "inflow": 0,
            "outflow": 0,
            "balance_delta": 0,
        },
    }


def test_account_summary_excludes_transfers(client, accounts):
    source = accounts("Courant", initial_balance=100)
    target = accounts("Livret")
    post_tx(
        client,
        type="transfer",
        account_id=source["id"],
        to_account_id=target["id"],
        amount=40,
        date="2026-03-03",
    )
    post_tx(client, type="expense", account_id=source["id"], amount=10, date="2026-03-04")

    source_month = summary(client, source["id"], month="2026-03")
    assert source_month["expense"] == 10
    assert source_month["net"] == -10
    assert source_month["transfer_in"] == 0
    assert source_month["transfer_out"] == 40
    assert source_month["transfer_net"] == -40
    assert source_month["inflow"] == 0
    assert source_month["outflow"] == 50
    assert source_month["balance_delta"] == -50

    target_month = summary(client, target["id"], month="2026-03")
    assert target_month["income"] == 0
    assert target_month["transfer_in"] == 40
    assert target_month["transfer_out"] == 0
    assert target_month["transfer_net"] == 40
    assert target_month["inflow"] == 40
    assert target_month["outflow"] == 0
    assert target_month["balance_delta"] == 40


def test_account_summary_works_for_excluded_and_archived_accounts(client):
    hidden = create(client, name="Pro", excluded=True)
    post_tx(client, type="expense", account_id=hidden["id"], amount=12, date="2026-03-04")
    client.put(f"/api/accounts/{hidden['id']}", json={"archived": True})

    assert summary(client, hidden["id"], month="2026-03")["expense"] == 12


def test_account_summary_errors(client, accounts):
    account = accounts("Courant")
    assert client.get("/api/accounts/9999/summary", params={"month": "2026-03"}).status_code == 404
    response = client.get(f"/api/accounts/{account['id']}/summary", params={"month": "2026-13"})
    assert response.status_code == 422
    # Defaults to the current month.
    assert "month" in summary(client, account["id"])


def test_transactions_can_be_filtered_by_account_text_and_dates(client, accounts):
    main = accounts("Courant")
    other = accounts("Livret")
    post_tx(client, type="expense", account_id=main["id"], amount=5, date="2026-03-02", description="Cafe")
    post_tx(client, type="expense", account_id=main["id"], amount=8, date="2026-03-20", description="Cafe soir")
    post_tx(client, type="expense", account_id=main["id"], amount=9, date="2026-03-21", description="Pain")
    post_tx(client, type="expense", account_id=other["id"], amount=7, date="2026-03-21", description="Cafe")

    response = client.get(
        "/api/transactions",
        params={
            "account_id": main["id"],
            "q": "cafe",
            "date_from": "2026-03-10",
            "date_to": "2026-03-31",
        },
    )
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["description"] for item in items] == ["Cafe soir"]
