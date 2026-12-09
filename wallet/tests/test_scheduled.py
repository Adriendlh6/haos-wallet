from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.main import add_months, occurrence_date


def iso(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def make_payment(client, account_id, **overrides):
    body = {
        "name": "Loyer",
        "type": "expense",
        "account_id": account_id,
        "amount": 100,
        "frequency": "monthly",
        "start_date": iso(0),
    }
    body.update(overrides)
    response = client.post("/api/scheduled", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def row(**kw):
    base = {
        "start_date": "2026-01-31",
        "frequency": "monthly",
        "interval_count": 1,
        "end_date": None,
        "max_occurrences": None,
    }
    base.update(kw)
    return base


def test_add_months_clamps_to_month_end():
    assert add_months(date(2026, 1, 31), 1) == date(2026, 2, 28)
    assert add_months(date(2026, 1, 31), 2) == date(2026, 3, 31)
    assert add_months(date(2026, 11, 15), 3) == date(2027, 2, 15)


def test_occurrence_dates_per_frequency():
    assert occurrence_date(row(), 1) == date(2026, 2, 28)
    assert occurrence_date(row(), 2) == date(2026, 3, 31)
    assert occurrence_date(row(frequency="weekly", start_date="2026-01-05"), 2) == date(2026, 1, 19)
    assert occurrence_date(row(frequency="daily", interval_count=3), 2) == date(2026, 2, 6)
    assert occurrence_date(row(frequency="quarterly"), 1) == date(2026, 4, 30)
    assert occurrence_date(row(frequency="yearly"), 1) == date(2027, 1, 31)
    assert occurrence_date(row(frequency="once"), 0) == date(2026, 1, 31)
    assert occurrence_date(row(frequency="once"), 1) is None


def test_occurrence_end_conditions():
    assert occurrence_date(row(max_occurrences=2), 1) is not None
    assert occurrence_date(row(max_occurrences=2), 2) is None
    assert occurrence_date(row(end_date="2026-03-01"), 1) is not None
    assert occurrence_date(row(end_date="2026-03-01"), 2) is None


def test_create_and_list(client, accounts):
    account = accounts("Courant")
    payment = make_payment(client, account["id"], start_date=iso(3))
    assert payment["next_date"] == iso(3)
    assert payment["overdue"] is False
    assert payment["account_name"] == "Courant"
    assert client.get("/api/scheduled").json()[0]["id"] == payment["id"]
    assert client.get(f"/api/scheduled/{payment['id']}").json()["name"] == "Loyer"


def test_validation_errors(client, accounts):
    account = accounts("Courant")
    base = {
        "name": "X",
        "type": "expense",
        "account_id": account["id"],
        "amount": 10,
        "frequency": "monthly",
        "start_date": iso(0),
    }
    assert client.post("/api/scheduled", json={**base, "start_date": "2026-02-30"}).status_code == 422
    assert client.post("/api/scheduled", json={**base, "amount": 0}).status_code == 422
    assert client.post("/api/scheduled", json={**base, "end_date": iso(-5)}).status_code == 400
    assert client.post("/api/scheduled", json={**base, "type": "transfer"}).status_code == 400
    assert client.post("/api/scheduled", json={**base, "account_id": 999}).status_code == 400


def test_once_ignores_end_conditions(client, accounts):
    account = accounts("Courant")
    payment = make_payment(
        client, account["id"], frequency="once", interval_count=4, max_occurrences=9
    )
    assert payment["max_occurrences"] == 1
    assert payment["interval_count"] == 1


def test_confirm_creates_transaction_and_advances(client, accounts):
    account = accounts("Courant", initial_balance=500)
    payment = make_payment(client, account["id"], start_date=iso(-2), max_occurrences=2)
    assert payment["overdue"] is True

    response = client.post(f"/api/scheduled/{payment['id']}/confirm")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["transaction"]["amount"] == -100
    assert body["transaction"]["date"] == iso(-2)
    assert body["transaction"]["description"] == "Loyer"
    assert body["scheduled"]["occurrences_done"] == 1
    assert body["scheduled"]["next_date"] == add_months(date.today() - timedelta(days=2), 1).isoformat()

    # Override date and amount on the last occurrence, then it is finished.
    response = client.post(
        f"/api/scheduled/{payment['id']}/confirm",
        json={"date": iso(0), "amount": 80.5},
    )
    assert response.status_code == 200
    assert response.json()["transaction"]["amount"] == -80.5
    assert response.json()["scheduled"]["finished"] is True
    assert client.post(f"/api/scheduled/{payment['id']}/confirm").status_code == 400
    assert client.get(f"/api/accounts/{account['id']}").json()["balance"] == pytest.approx(319.5)


def test_confirm_keeps_category_and_labels(client, accounts):
    account = accounts("Courant")
    category = client.post(
        "/api/categories", json={"name": "Abonnements test", "type": "expense"}
    )
    assert category.status_code == 201, category.text
    category = category.json()
    label = client.post("/api/labels", json={"name": "Fixe"}).json()
    payment = make_payment(
        client, account["id"], category_id=category["id"], label_ids=[label["id"]]
    )
    assert payment["category"] == "Abonnements test"
    assert [item["name"] for item in payment["labels"]] == ["Fixe"]

    tx = client.post(f"/api/scheduled/{payment['id']}/confirm").json()["transaction"]
    assert tx["category_id"] == category["id"]
    assert [item["id"] for item in tx["labels"]] == [label["id"]]


def test_confirm_transfer_creates_two_legs(client, accounts):
    source = accounts("Courant", initial_balance=300)
    target = accounts("Épargne")
    payment = make_payment(
        client,
        source["id"],
        type="transfer",
        to_account_id=target["id"],
        name="Épargne mensuelle",
        amount=50,
    )
    assert client.post(f"/api/scheduled/{payment['id']}/confirm").status_code == 200
    assert client.get(f"/api/accounts/{source['id']}").json()["balance"] == pytest.approx(250)
    assert client.get(f"/api/accounts/{target['id']}").json()["balance"] == pytest.approx(50)


def test_skip_moves_on_without_transaction(client, accounts):
    account = accounts("Courant", initial_balance=100)
    payment = make_payment(client, account["id"], start_date=iso(-1), max_occurrences=3)
    response = client.post(f"/api/scheduled/{payment['id']}/skip")
    assert response.status_code == 200
    assert response.json()["occurrences_done"] == 1
    assert client.get(f"/api/accounts/{account['id']}").json()["balance"] == 100


def test_paused_payment_cannot_be_confirmed_nor_listed(client, accounts):
    account = accounts("Courant")
    payment = make_payment(client, account["id"], active=False)
    assert payment["paused"] is True
    assert client.post(f"/api/scheduled/{payment['id']}/confirm").status_code == 400
    assert client.post(f"/api/scheduled/{payment['id']}/skip").status_code == 400
    occ = client.get(
        "/api/scheduled/occurrences",
        params={"date_from": iso(0), "date_to": iso(60)},
    ).json()
    assert occ["items"] == []


def test_update_restarts_count_when_rhythm_changes(client, accounts):
    account = accounts("Courant")
    payment = make_payment(client, account["id"], start_date=iso(-1))
    client.post(f"/api/scheduled/{payment['id']}/skip")

    body = {
        "name": "Loyer 2",
        "type": "expense",
        "account_id": account["id"],
        "amount": 120,
        "frequency": "monthly",
        "start_date": iso(-1),
    }
    kept = client.put(f"/api/scheduled/{payment['id']}", json=body).json()
    assert kept["occurrences_done"] == 1 and kept["amount"] == 120

    restarted = client.put(
        f"/api/scheduled/{payment['id']}", json={**body, "start_date": iso(5)}
    ).json()
    assert restarted["occurrences_done"] == 0
    assert restarted["next_date"] == iso(5)
    assert client.put("/api/scheduled/999", json=body).status_code == 404


def test_occurrences_range_and_late(client, accounts):
    account = accounts("Courant")
    make_payment(client, account["id"], name="Hebdo", frequency="weekly", start_date=iso(-10))

    upcoming = client.get(
        "/api/scheduled/occurrences", params={"date_from": iso(0), "date_to": iso(14)}
    ).json()
    assert all(not item["late"] for item in upcoming["items"])
    assert [item["date"] for item in upcoming["items"]] == [iso(4), iso(11)]
    assert upcoming["items"][0]["is_next"] is False

    with_late = client.get(
        "/api/scheduled/occurrences",
        params={"date_from": iso(0), "date_to": iso(14), "include_late": "true"},
    ).json()
    assert [item["date"] for item in with_late["items"]] == [iso(-10), iso(-3), iso(4), iso(11)]
    assert with_late["items"][0]["late"] is True
    assert with_late["items"][0]["is_next"] is True

    assert client.get(
        "/api/scheduled/occurrences", params={"date_from": iso(5), "date_to": iso(0)}
    ).status_code == 400
    assert client.get(
        "/api/scheduled/occurrences", params={"date_from": iso(0), "date_to": iso(900)}
    ).status_code == 400


def test_forecast_all_accounts(client, accounts):
    account = accounts("Courant", initial_balance=1000)
    make_payment(client, account["id"], name="Loyer", amount=400, start_date=iso(5))
    make_payment(
        client,
        account["id"],
        name="Salaire",
        type="income",
        amount=2000,
        start_date=iso(10),
        frequency="once",
    )
    make_payment(client, account["id"], name="Retard", amount=50, start_date=iso(-3), frequency="once")

    data = client.get("/api/scheduled/forecast", params={"days": 30}).json()
    assert data["start_balance"] == 1000
    assert data["end_balance"] == pytest.approx(1000 - 400 - 50 + 2000 - 0)
    assert data["min_balance"] == pytest.approx(950 - 400)
    assert data["incoming"] == 2000
    assert data["outgoing"] == 450
    assert data["count"] == 3
    assert data["series"][0]["date"] == iso(0)
    assert data["series"][0]["balance"] == 950  # overdue payment counted today
    assert data["series"][-1]["balance"] == data["end_balance"]
    assert len(data["series"]) <= 60


def test_forecast_transfers_net_to_zero_across_accounts(client, accounts):
    source = accounts("Courant", initial_balance=500)
    target = accounts("Épargne", initial_balance=100)
    make_payment(
        client,
        source["id"],
        type="transfer",
        to_account_id=target["id"],
        name="Virement",
        amount=200,
        start_date=iso(2),
        frequency="once",
    )
    total = client.get("/api/scheduled/forecast", params={"days": 30}).json()
    assert total["end_balance"] == 600 and total["count"] == 0

    single = client.get(
        "/api/scheduled/forecast", params={"days": 30, "account_id": source["id"]}
    ).json()
    assert single["end_balance"] == 300 and single["outgoing"] == 200
    assert client.get("/api/scheduled/forecast", params={"account_id": 999}).status_code == 404
    assert client.get("/api/scheduled/forecast", params={"days": 3}).status_code == 422


def test_forecast_date_to(client, accounts):
    account = accounts("Courant", initial_balance=1000)
    make_payment(client, account["id"], name="Loyer", amount=100, start_date=iso(5), frequency="once")
    make_payment(client, account["id"], name="Loin", amount=300, start_date=iso(20), frequency="once")

    data = client.get(
        "/api/scheduled/forecast", params={"date_to": iso(10), "days": 90}
    ).json()
    assert data["date_to"] == iso(10)
    assert data["days"] == 10
    assert data["end_balance"] == 900 and data["count"] == 1
    assert data["series"][-1]["date"] == iso(10)

    today_only = client.get("/api/scheduled/forecast", params={"date_to": iso(0)}).json()
    assert today_only["end_balance"] == 1000 and len(today_only["series"]) == 1

    assert client.get("/api/scheduled/forecast", params={"date_to": iso(-1)}).status_code == 400
    assert client.get("/api/scheduled/forecast", params={"date_to": iso(400)}).status_code == 400
    assert client.get("/api/scheduled/forecast", params={"date_to": "2026-02-30"}).status_code == 400


def test_forecast_without_account(client):
    data = client.get("/api/scheduled/forecast").json()
    assert data["start_balance"] == 0 and data["end_balance"] == 0 and data["count"] == 0


def test_delete_and_account_cascade(client, accounts):
    account = accounts("Courant")
    other = accounts("Autre")
    first = make_payment(client, account["id"])
    make_payment(client, other["id"], name="Autre paiement")
    assert client.delete(f"/api/scheduled/{first['id']}").status_code == 204
    assert client.delete(f"/api/scheduled/{first['id']}").status_code == 404

    assert client.delete(f"/api/accounts/{other['id']}").status_code == 204
    assert client.get("/api/scheduled").json() == []


def test_match_links_existing_transaction_without_duplicate(client, accounts):
    account = accounts("Courant", initial_balance=500)
    payment = make_payment(
        client, account["id"], name="Loyer", amount=100, start_date=iso(-2)
    )
    tx = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "account_id": account["id"],
            "amount": 100,
            "description": "Loyer banque",
            "date": iso(-1),
        },
    ).json()
    before = client.get("/api/transactions", params={"account_id": account["id"]}).json()
    assert before["total"] == 1

    matched = client.post(
        f"/api/scheduled/{payment['id']}/match",
        json={"transaction_id": tx["id"]},
    )
    assert matched.status_code == 200, matched.text
    body = matched.json()
    assert body["scheduled"]["occurrences_done"] == 1
    assert body["transaction"]["scheduled_payment_id"] == payment["id"]
    assert body["transaction"]["scheduled_name"] == "Loyer"
    assert client.get(f"/api/accounts/{account['id']}").json()["balance"] == pytest.approx(
        400
    )

    after = client.get("/api/transactions", params={"account_id": account["id"]}).json()
    assert after["total"] == 1

    again = client.post(
        f"/api/scheduled/{payment['id']}/match",
        json={"transaction_id": tx["id"]},
    )
    assert again.status_code == 400


def test_match_rejects_type_mismatch(client, accounts):
    account = accounts("Courant", initial_balance=500)
    payment = make_payment(client, account["id"], type="expense", amount=50)
    income = client.post(
        "/api/transactions",
        json={
            "type": "income",
            "account_id": account["id"],
            "amount": 50,
            "description": "Salaire",
            "date": iso(0),
        },
    ).json()
    response = client.post(
        f"/api/scheduled/{payment['id']}/match",
        json={"transaction_id": income["id"]},
    )
    assert response.status_code == 400
