from __future__ import annotations


def account(client, name="Livret", initial=0, **extra):
    body = {"name": name, "currency": "EUR", "initial_balance": initial, **extra}
    response = client.post("/api/accounts", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_goal_progress_follows_account_balance(client):
    saving = account(client, "Epargne", initial=200)
    goal = client.post(
        "/api/goals",
        json={
            "name": "Vacances",
            "account_id": saving["id"],
            "target_amount": 1000,
            "deadline": "2027-06-01",
        },
    ).json()
    assert goal["current"] == 200
    assert goal["percent"] == 20.0
    assert goal["reached"] is False
    assert goal["account_name"] == "Epargne"

    client.post(
        "/api/transactions",
        json={
            "type": "income",
            "account_id": saving["id"],
            "amount": 900,
            "description": "Prime",
            "date": "2026-03-01",
        },
    )
    updated = client.get(f"/api/goals/{goal['id']}").json()
    assert updated["current"] == 1100
    assert updated["reached"] is True
    assert updated["percent"] == 100.0


def test_goal_crud_and_account_cascade(client):
    saving = account(client, "Cible")
    created = client.post(
        "/api/goals",
        json={"name": "Ordi", "account_id": saving["id"], "target_amount": 500},
    ).json()
    assert len(client.get("/api/goals").json()) == 1

    patched = client.put(
        f"/api/goals/{created['id']}",
        json={"name": "PC portable", "account_id": saving["id"], "target_amount": 800},
    ).json()
    assert patched["name"] == "PC portable"
    assert patched["target_amount"] == 800

    assert client.delete(f"/api/accounts/{saving['id']}").status_code == 204
    assert client.get("/api/goals").json() == []
    assert client.get(f"/api/goals/{created['id']}").status_code == 404


def test_debt_payment_updates_remaining_and_creates_transaction(client):
    # Ordinary account: credit-card accounts auto-create a linked debt and
    # change repayment semantics (principal split / settled card debt).
    courant = account(client, "Compte courant", initial=3000)
    debt = client.post(
        "/api/debts",
        json={
            "name": "Pret voiture",
            "direction": "i_owe",
            "counterparty": "Banque",
            "original_amount": 1000,
            "account_id": courant["id"],
        },
    ).json()
    assert debt["remaining_amount"] == 1000
    assert debt["settled"] is False

    paid = client.post(
        f"/api/debts/{debt['id']}/payments",
        json={"amount": 250, "date": "2026-04-01", "note": "Mensualite"},
    ).json()
    assert paid["remaining_amount"] == 750
    assert paid["paid_amount"] == 250
    assert paid["payment"]["transaction_id"] is not None

    txs = client.get("/api/transactions", params={"account_id": courant["id"]}).json()
    assert txs["total"] == 1
    assert txs["items"][0]["type"] == "expense"
    assert txs["items"][0]["amount"] == -250


def test_debt_owed_to_me_and_manual_remaining(client):
    debt = client.post(
        "/api/debts",
        json={
            "name": "Ami",
            "direction": "owed_to_me",
            "counterparty": "Paul",
            "original_amount": 80,
            "remaining_amount": 50,
        },
    ).json()
    assert debt["remaining_amount"] == 50
    assert debt["account_id"] is None

    paid = client.post(
        f"/api/debts/{debt['id']}/payments",
        json={"amount": 50, "date": "2026-04-02"},
    ).json()
    assert paid["settled"] is True
    assert paid["payment"]["transaction_id"] is None
    assert client.post(
        f"/api/debts/{debt['id']}/payments",
        json={"amount": 1, "date": "2026-04-03"},
    ).status_code == 400


def test_debt_validation_and_delete(client):
    assert (
        client.post(
            "/api/debts",
            json={
                "name": "X",
                "direction": "i_owe",
                "original_amount": 10,
                "remaining_amount": 20,
            },
        ).status_code
        == 400
    )
    debt = client.post(
        "/api/debts",
        json={"name": "X", "direction": "i_owe", "original_amount": 10},
    ).json()
    assert client.delete(f"/api/debts/{debt['id']}").status_code == 204
    assert client.delete(f"/api/debts/{debt['id']}").status_code == 404


def test_dashboard_includes_goals_and_debts(client):
    saving = account(client, "Livret", initial=400)
    client.post(
        "/api/goals",
        json={"name": "Vacances", "account_id": saving["id"], "target_amount": 1000},
    )
    client.post(
        "/api/debts",
        json={
            "name": "Pret",
            "direction": "i_owe",
            "counterparty": "Banque",
            "original_amount": 300,
        },
    )
    client.post(
        "/api/debts",
        json={
            "name": "Rembourse-moi",
            "direction": "owed_to_me",
            "counterparty": "Lea",
            "original_amount": 40,
        },
    )
    dash = client.get("/api/dashboard").json()
    assert dash["goals"]["total"] == 1
    assert dash["goals"]["items"][0]["name"] == "Vacances"
    assert dash["debts"]["i_owe"] == 300
    assert dash["debts"]["owed_to_me"] == 40
