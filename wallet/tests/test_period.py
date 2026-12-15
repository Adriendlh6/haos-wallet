"""Custom reporting period (period_start_day)."""

from datetime import date

from app.main import (
    current_period,
    period_bounds,
    period_for_date,
    period_last_day,
)


def test_period_bounds_calendar_and_custom():
    assert period_bounds("2026-03", 1) == ("2026-03-01", "2026-04-01")
    assert period_last_day("2026-03", 1) == "2026-03-31"

    assert period_bounds("2026-03", 28) == ("2026-03-28", "2026-04-28")
    assert period_last_day("2026-03", 28) == "2026-04-27"

    assert period_bounds("2026-12", 28) == ("2026-12-28", "2027-01-28")
    assert period_last_day("2026-12", 28) == "2027-01-27"


def test_period_for_date_and_current():
    assert period_for_date(date(2026, 3, 15), 1) == "2026-03"
    assert period_for_date(date(2026, 3, 15), 28) == "2026-02"
    assert period_for_date(date(2026, 3, 28), 28) == "2026-03"
    assert period_for_date(date(2026, 1, 10), 28) == "2025-12"
    assert current_period(28, date(2026, 3, 15)) == "2026-02"


def test_preferences_persist(client):
    assert client.get("/api/preferences").json() == {"period_start_day": 1}
    updated = client.put("/api/preferences", json={"period_start_day": 28})
    assert updated.status_code == 200
    assert updated.json() == {"period_start_day": 28}
    assert client.get("/api/preferences").json() == {"period_start_day": 28}
    bad = client.put("/api/preferences", json={"period_start_day": 31})
    assert bad.status_code == 422


def test_dashboard_respects_period_window(client, accounts):
    account = accounts("Courant", initial_balance=0)
    food = client.get("/api/categories").json()
    food_id = next(c["id"] for c in food if c["name"] == "Alimentation")

    def tx(amount, day):
        assert (
            client.post(
                "/api/transactions",
                json={
                    "type": "expense" if amount < 0 else "income",
                    "account_id": account["id"],
                    "amount": abs(amount),
                    "date": day,
                    "category_id": food_id if amount < 0 else None,
                },
            ).status_code
            == 201
        )

    # Calendar March: one expense inside classic month, one only in 28→27 window.
    tx(-10, "2026-03-10")
    tx(-40, "2026-03-30")
    tx(100, "2026-03-05")

    classic = client.get("/api/dashboard", params={"month": "2026-03"}).json()
    assert classic["expense"] == 50
    assert classic["income"] == 100
    assert classic["period_start_day"] == 1

    assert client.put("/api/preferences", json={"period_start_day": 28}).status_code == 200
    # Period key 2026-03 = 28 Mar → 27 Apr: only the 30th expense.
    custom = client.get("/api/dashboard", params={"month": "2026-03"}).json()
    assert custom["period_start_day"] == 28
    assert custom["period_start"] == "2026-03-28"
    assert custom["period_end"] == "2026-04-27"
    assert custom["expense"] == 40
    assert custom["income"] == 0


def test_account_summary_and_budget_spent_use_period(client, accounts):
    account = accounts("Courant", initial_balance=0)
    food_id = next(
        c["id"] for c in client.get("/api/categories").json() if c["name"] == "Alimentation"
    )
    client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "account_id": account["id"],
            "amount": 25,
            "date": "2026-03-30",
            "category_id": food_id,
        },
    )
    client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "account_id": account["id"],
            "amount": 15,
            "date": "2026-03-10",
            "category_id": food_id,
        },
    )
    budget = client.post(
        "/api/budgets",
        json={
            "name": "Courses période",
            "amount": 200,
            "currency": "EUR",
            "period_type": "monthly",
            "account_id": account["id"],
            "category_ids": [food_id],
        },
        params={"month": "2026-03"},
    ).json()
    assert budget["spent"] == 40  # both in calendar March

    assert client.put("/api/preferences", json={"period_start_day": 28}).status_code == 200
    summary = client.get(
        f"/api/accounts/{account['id']}/summary", params={"month": "2026-03"}
    ).json()
    assert summary["expense"] == 25
    assert summary["period_start_day"] == 28

    refreshed = client.get(
        f"/api/budgets/{budget['id']}", params={"month": "2026-03"}
    ).json()
    assert refreshed["period_start"] == "2026-03-28"
    assert refreshed["period_end"] == "2026-04-27"
    assert refreshed["spent"] == 25
