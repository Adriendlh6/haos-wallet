from __future__ import annotations


def make_account(client, **overrides):
    body = {
        "name": "Compte",
        "currency": "EUR",
        "initial_balance": 0,
        "type": "courant",
    }
    body.update(overrides)
    response = client.post("/api/accounts", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def test_courant_unchanged(client):
    account = make_account(client, name="Courant", initial_balance=100)
    assert account["balance"] == 100
    assert account["owed"] == 0
    assert account["credit_limit"] is None
    assert account["display_owed"] == 0


def test_credit_card_encours_and_available(client):
    courant = make_account(client, name="Courant pay", initial_balance=3000)
    card = make_account(
        client,
        name="Visa",
        type="credit",
        credit_mode="renouvelable",
        initial_balance=0,
        max_balance=2000,
        card_payment_account_id=courant["id"],
        loan_monthly_payment=50,
        loan_start_date="2026-05-05",
    )
    assert card["owed"] == 0
    assert card["credit_limit"] == 2000
    assert card["available"] == 2000
    assert card["utilization_percent"] == 0
    assert card["credit_mode"] == "renouvelable"
    assert len(card["linked_debts"]) == 1
    assert card["linked_debts"][0]["original_amount"] == 2000
    assert card["linked_debts"][0]["monthly_payment"] == 50
    assert card["linked_debts"][0]["estimated_end_date"] is None

    client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "account_id": card["id"],
            "amount": 350,
            "description": "Achat",
            "date": "2026-05-01",
        },
    )
    updated = client.get(f"/api/accounts/{card['id']}").json()
    assert updated["balance"] == -350
    assert updated["owed"] == 350
    assert updated["available"] == 1650
    assert updated["utilization_percent"] == 17.5
    assert updated["display_owed"] == 350
    assert updated["linked_debts"][0]["remaining_amount"] == 350
    assert updated["linked_debts"][0]["next_payment"]["total"] == 50
    assert updated["linked_debts"][0]["estimated_months"] == 7
    assert updated["linked_debts"][0]["estimated_end_date"] is not None


def test_credit_renouvelable_repay_like_loan(client):
    courant = make_account(client, name="Courant", initial_balance=2000)
    card = make_account(
        client,
        name="Visa renouv",
        type="credit",
        max_balance=1500,
        card_payment_account_id=courant["id"],
        loan_monthly_payment=80,
        loan_insurance_monthly=5,
        loan_start_date="2026-06-01",
        initial_balance=-400,
    )
    debt = card["linked_debts"][0]
    assert debt["remaining_amount"] == 400
    paid = client.post(
        f"/api/debts/{debt['id']}/payments",
        json={
            "principal": 75,
            "interest": 0,
            "insurance": 5,
            "date": "2026-06-01",
        },
    )
    assert paid.status_code == 201, paid.text
    refreshed = client.get(f"/api/accounts/{card['id']}").json()
    assert refreshed["owed"] == 325
    assert refreshed["linked_debts"][0]["remaining_amount"] == 325
    card_txs = client.get(
        "/api/transactions", params={"account_id": card["id"]}
    ).json()
    assert any(item["type"] == "income" and item["amount"] == 75 for item in card_txs["items"])
    courant_txs = client.get(
        "/api/transactions", params={"account_id": courant["id"]}
    ).json()
    assert any(
        item["type"] == "expense" and abs(item["amount"]) == 80
        for item in courant_txs["items"]
    )


def test_credit_renouvelable_optional_taeg_split(client):
    courant = make_account(client, name="Courant TAEG", initial_balance=3000)
    card = make_account(
        client,
        name="Visa TAEG",
        type="credit",
        max_balance=2000,
        card_payment_account_id=courant["id"],
        loan_monthly_payment=100,
        loan_insurance_monthly=10,
        loan_annual_rate=12,
        loan_start_date="2026-07-01",
        initial_balance=-1200,
    )
    debt = card["linked_debts"][0]
    assert debt["annual_rate"] == 12
    nxt = debt["next_payment"]
    assert nxt is not None
    # interest ≈ 1200 × 12%/12 = 12
    assert nxt["insurance"] == 10
    assert nxt["interest"] == 12
    assert nxt["principal"] == 78
    assert nxt["total"] == 100
    assert debt["estimated_months"] is not None
    assert debt["estimated_end_date"] is not None
    assert nxt["months_left"] == debt["estimated_months"]

    paid = client.post(
        f"/api/debts/{debt['id']}/payments",
        json={
            "principal": nxt["principal"],
            "interest": nxt["interest"],
            "insurance": nxt["insurance"],
            "date": "2026-07-01",
        },
    )
    assert paid.status_code == 201, paid.text
    refreshed = client.get(f"/api/accounts/{card['id']}").json()
    assert refreshed["owed"] == 1122
    assert refreshed["linked_debts"][0]["remaining_amount"] == 1122


def test_pret_creates_linked_debt_automatically(client):
    loan = make_account(
        client,
        name="Pret auto",
        type="pret",
        loan_principal=5000,
        loan_counterparty="Banque X",
        loan_due_date="2028-01-01",
    )
    assert loan["balance"] == -5000
    assert loan["owed"] == 5000
    assert len(loan["linked_debts"]) == 1
    debt = loan["linked_debts"][0]
    assert debt["counterparty"] == "Banque X"
    assert debt["remaining_amount"] == 5000
    assert debt["original_amount"] == 5000
    assert debt["due_date"] == "2028-01-01"
    assert loan["display_owed"] == 5000

    # Débit différé: no linked debt (unlike renouvelable).
    courant = make_account(client, name="Courant D", initial_balance=1000)
    card = make_account(
        client,
        name="Visa differe",
        type="credit",
        credit_mode="differe",
        max_balance=1000,
        card_payment_account_id=courant["id"],
        card_settle_day=5,
    )
    assert card["linked_debts"] == []
    assert card["credit_mode"] == "differe"


def test_pret_update_syncs_single_linked_debt(client):
    loan = make_account(
        client,
        name="Pret auto",
        type="pret",
        loan_principal=5000,
        loan_counterparty="Banque",
    )
    debt_id = loan["linked_debts"][0]["id"]
    client.post(
        f"/api/debts/{debt_id}/payments",
        json={"amount": 500, "date": "2026-06-01"},
    )
    updated = client.put(
        f"/api/accounts/{loan['id']}",
        json={
            "name": "Pret voiture",
            "loan_counterparty": "Autre banque",
            "loan_principal": 5000,
            "loan_due_date": "2029-01-01",
        },
    ).json()
    assert updated["linked_debts"][0]["name"] == "Pret voiture"
    assert updated["linked_debts"][0]["counterparty"] == "Autre banque"
    assert updated["linked_debts"][0]["remaining_amount"] == 4500
    assert updated["linked_debts"][0]["due_date"] == "2029-01-01"


def test_pret_payment_reduces_linked_debt(client):
    loan = make_account(
        client,
        name="Pret maison",
        type="pret",
        loan_principal=10000,
        loan_counterparty="Crédit logement",
    )
    debt_id = loan["linked_debts"][0]["id"]
    payment = client.post(
        f"/api/debts/{debt_id}/payments",
        json={"amount": 1200, "date": "2026-07-01", "note": "Mensualité"},
    )
    assert payment.status_code == 201, payment.text
    refreshed = client.get(f"/api/accounts/{loan['id']}").json()
    assert refreshed["linked_remaining"] == 8800
    assert refreshed["display_owed"] == 8800
    assert refreshed["linked_debts"][0]["remaining_amount"] == 8800


def test_pret_schedule_and_split_payment(client):
    courant = make_account(client, name="Courant", initial_balance=5000)
    loan = make_account(
        client,
        name="Pret auto",
        type="pret",
        loan_principal=6000,
        loan_counterparty="Younited",
        loan_monthly_payment=128.73,
        loan_first_payment=160.32,
        loan_duration_months=84,
        loan_insurance_monthly=14.36,
        loan_start_date="2026-10-04",
        loan_payment_account_id=courant["id"],
    )
    debt = loan["linked_debts"][0]
    assert debt["monthly_payment"] == 128.73
    assert debt["first_payment"] == 160.32
    assert debt["duration_months"] == 84
    assert debt["next_payment"] is not None
    assert debt["next_payment"]["total"] == 160.32
    assert debt["next_payment"]["principal"] == 41.47
    assert debt["next_payment"]["interest"] == 104.49
    assert debt["next_payment"]["insurance"] == 14.36
    assert len(debt["schedule"]) == 84
    assert debt["payment_account_id"] == courant["id"]
    assert debt["annual_rate"] is not None

    nxt = debt["next_payment"]
    paid = client.post(
        f"/api/debts/{debt['id']}/payments",
        json={
            "principal": nxt["principal"],
            "interest": nxt["interest"],
            "insurance": nxt["insurance"],
            "date": "2026-10-04",
        },
    )
    assert paid.status_code == 201, paid.text
    body = paid.json()
    assert body["remaining_amount"] == 5958.53
    assert body["payment"]["interest"] == 104.49
    assert body["payment"]["insurance"] == 14.36
    assert body["next_payment"]["total"] == 128.73

    # Capital income on loan account + total expense on funding account.
    loan_txs = client.get(
        "/api/transactions", params={"account_id": loan["id"]}
    ).json()
    assert loan_txs["total"] == 1
    assert loan_txs["items"][0]["type"] == "income"
    assert loan_txs["items"][0]["amount"] == nxt["principal"]

    courant_txs = client.get(
        "/api/transactions", params={"account_id": courant["id"]}
    ).json()
    assert courant_txs["total"] == 1
    assert courant_txs["items"][0]["type"] == "expense"
    assert courant_txs["items"][0]["amount"] == -nxt["total"]


def test_pret_scheduled_link_and_rapprochement(client):
    courant = make_account(client, name="Courant", initial_balance=2000)
    orphan = client.post(
        "/api/scheduled",
        json={
            "name": "Mensualite Younited",
            "type": "expense",
            "account_id": courant["id"],
            "amount": 128.73,
            "frequency": "monthly",
            "start_date": "2026-10-04",
            "max_occurrences": 84,
        },
    ).json()
    assert orphan["debt_id"] in (None, 0) or orphan.get("debt_id") is None

    loan = make_account(
        client,
        name="Pret Younited",
        type="pret",
        loan_principal=6000,
        loan_monthly_payment=128.73,
        loan_duration_months=84,
        loan_insurance_monthly=14.36,
        loan_start_date="2026-10-04",
        loan_payment_account_id=courant["id"],
    )
    debt = loan["linked_debts"][0]
    assert debt["scheduled_payment_id"] is None

    linked = client.put(
        f"/api/scheduled/{orphan['id']}",
        json={
            "name": orphan["name"],
            "type": "expense",
            "account_id": courant["id"],
            "amount": 128.73,
            "frequency": "monthly",
            "start_date": "2026-10-04",
            "max_occurrences": 84,
            "active": True,
            "debt_id": debt["id"],
        },
    ).json()
    assert linked["debt_id"] == debt["id"]

    refreshed = client.get(f"/api/accounts/{loan['id']}").json()
    assert refreshed["linked_debts"][0]["scheduled_payment_id"] == orphan["id"]

    created = client.post(
        "/api/scheduled",
        json={
            "name": "Mensualite liee",
            "type": "expense",
            "account_id": courant["id"],
            "amount": 128.73,
            "frequency": "monthly",
            "start_date": "2026-11-04",
            "debt_id": debt["id"],
        },
    ).json()
    assert created["debt_id"] == debt["id"]


def test_pret_confirm_scheduled_is_real_repayment(client):
    courant = make_account(client, name="Courant", initial_balance=5000)
    loan = make_account(
        client,
        name="Pret auto",
        type="pret",
        loan_principal=6000,
        loan_counterparty="Younited",
        loan_monthly_payment=128.73,
        loan_first_payment=160.32,
        loan_duration_months=84,
        loan_insurance_monthly=14.36,
        loan_start_date="2026-10-04",
        loan_payment_account_id=courant["id"],
    )
    debt = loan["linked_debts"][0]
    nxt = debt["next_payment"]
    scheduled = client.post(
        "/api/scheduled",
        json={
            "name": "Mensualite pret",
            "type": "expense",
            "account_id": courant["id"],
            "amount": nxt["total"],
            "frequency": "monthly",
            "start_date": "2026-10-04",
            "max_occurrences": 84,
            "debt_id": debt["id"],
        },
    ).json()

    confirmed = client.post(
        f"/api/scheduled/{scheduled['id']}/confirm",
        json={"date": "2026-10-04", "amount": nxt["total"]},
    )
    assert confirmed.status_code == 200, confirmed.text
    body = confirmed.json()
    assert body["debt_repayment"] is True
    assert body["scheduled"]["occurrences_done"] == 1
    assert body["debt"]["remaining_amount"] == 5958.53
    assert body["payment"]["principal"] == nxt["principal"]
    assert body["payment"]["interest"] == nxt["interest"]
    assert body["payment"]["insurance"] == nxt["insurance"]

    loan_txs = client.get(
        "/api/transactions", params={"account_id": loan["id"]}
    ).json()
    assert loan_txs["total"] == 1
    assert loan_txs["items"][0]["type"] == "income"
    assert loan_txs["items"][0]["amount"] == nxt["principal"]

    courant_txs = client.get(
        "/api/transactions", params={"account_id": courant["id"]}
    ).json()
    assert courant_txs["total"] == 1
    assert courant_txs["items"][0]["type"] == "expense"
    assert courant_txs["items"][0]["amount"] == -nxt["total"]
    assert courant_txs["items"][0]["scheduled_payment_id"] == scheduled["id"]
    assert client.get(f"/api/accounts/{courant['id']}").json()["balance"] == 5000 - nxt[
        "total"
    ]


def test_pret_match_scheduled_is_real_repayment_without_duplicate_expense(client):
    courant = make_account(client, name="Courant", initial_balance=5000)
    loan = make_account(
        client,
        name="Pret auto",
        type="pret",
        loan_principal=6000,
        loan_monthly_payment=128.73,
        loan_first_payment=160.32,
        loan_duration_months=84,
        loan_insurance_monthly=14.36,
        loan_start_date="2026-10-04",
        loan_payment_account_id=courant["id"],
    )
    debt = loan["linked_debts"][0]
    nxt = debt["next_payment"]
    scheduled = client.post(
        "/api/scheduled",
        json={
            "name": "Mensualite pret",
            "type": "expense",
            "account_id": courant["id"],
            "amount": nxt["total"],
            "frequency": "monthly",
            "start_date": "2026-10-04",
            "debt_id": debt["id"],
        },
    ).json()

    bank_tx = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "account_id": courant["id"],
            "amount": nxt["total"],
            "description": "Prelevement banque",
            "date": "2026-10-04",
        },
    ).json()

    matched = client.post(
        f"/api/scheduled/{scheduled['id']}/match",
        json={"transaction_id": bank_tx["id"]},
    )
    assert matched.status_code == 200, matched.text
    body = matched.json()
    assert body["debt_repayment"] is True
    assert body["scheduled"]["occurrences_done"] == 1
    assert body["debt"]["remaining_amount"] == 5958.53
    assert body["transaction"]["scheduled_payment_id"] == scheduled["id"]

    courant_txs = client.get(
        "/api/transactions", params={"account_id": courant["id"]}
    ).json()
    assert courant_txs["total"] == 1

    loan_txs = client.get(
        "/api/transactions", params={"account_id": loan["id"]}
    ).json()
    assert loan_txs["total"] == 1
    assert loan_txs["items"][0]["type"] == "income"
    assert loan_txs["items"][0]["amount"] == nxt["principal"]
