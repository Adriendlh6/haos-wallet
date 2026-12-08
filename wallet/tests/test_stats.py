from __future__ import annotations

from test_budgets import category_id


def tx(client, kind: str, account: int, amount: float, date: str, category: int | None = None, **extra):
    payload = {
        "type": kind,
        "account_id": account,
        "amount": amount,
        "date": date,
        "category_id": category,
        **extra,
    }
    response = client.post("/api/transactions", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def stats(client, **params):
    response = client.get("/api/stats", params=params)
    assert response.status_code == 200, response.text
    return response.json()


RANGE = {"date_from": "2026-01-01", "date_to": "2026-03-31"}


def test_totals_monthly_and_empty_months(client, accounts):
    account = accounts("Courant")
    salary = category_id(client, "Salaire", "income")
    food = category_id(client, "Alimentation")
    tx(client, "income", account["id"], 2000, "2026-01-05", salary)
    tx(client, "expense", account["id"], 500, "2026-01-10", food)
    tx(client, "expense", account["id"], 100, "2026-03-02", food)

    data = stats(client, **RANGE)
    assert data["currency"] == "EUR"
    assert data["totals"]["income"] == 2000
    assert data["totals"]["expense"] == 600
    assert data["totals"]["net"] == 1400
    assert data["totals"]["savings_rate"] == 70.0

    assert [m["month"] for m in data["monthly"]] == ["2026-01", "2026-02", "2026-03"]
    jan, feb, mar = data["monthly"]
    assert jan["income"] == 2000 and jan["expense"] == 500 and jan["net"] == 1500
    assert feb["income"] == 0 and feb["expense"] == 0 and feb["net"] == 0
    assert mar["expense"] == 100 and mar["net"] == -100


def test_savings_rate_is_none_without_income(client, accounts):
    account = accounts("Courant")
    tx(client, "expense", account["id"], 10, "2026-01-05")
    assert stats(client, **RANGE)["totals"]["savings_rate"] is None


def test_transfers_are_excluded_from_income_and_expense(client, accounts):
    source = accounts("Courant")
    target = accounts("Livret")
    tx(client, "transfer", source["id"], 300, "2026-02-01", to_account_id=target["id"])

    data = stats(client, **RANGE)
    assert data["totals"]["income"] == 0 and data["totals"]["expense"] == 0
    assert data["expense_by_category"] == [] and data["income_by_category"] == []


def test_category_breakdown_groups_subcategories(client, accounts):
    account = accounts("Courant")
    food = category_id(client, "Alimentation")
    transport = category_id(client, "Transport")
    resto = client.post(
        "/api/categories",
        json={"name": "Restaurants", "type": "expense", "parent_id": food},
    ).json()["id"]
    tx(client, "expense", account["id"], 60, "2026-01-05", food)
    tx(client, "expense", account["id"], 40, "2026-01-06", resto)
    tx(client, "expense", account["id"], 100, "2026-01-07", transport)
    tx(client, "expense", account["id"], 100, "2026-01-08")  # sans catégorie

    data = stats(client, **RANGE)
    names = [entry["name"] for entry in data["expense_by_category"]]
    assert sorted(names) == ["Alimentation", "Sans catégorie", "Transport"]

    group = next(e for e in data["expense_by_category"] if e["name"] == "Alimentation")
    assert group["total"] == 100
    assert group["percent"] == round(100 / 300 * 100, 1)
    children = {child["name"]: child for child in group["children"]}
    assert children["Restaurants"]["total"] == 40
    assert children["Sans sous-catégorie"]["total"] == 60
    assert children["Restaurants"]["percent"] == 40.0

    uncategorised = next(e for e in data["expense_by_category"] if e["name"] == "Sans catégorie")
    assert uncategorised["category_id"] is None and uncategorised["children"] == []
    assert abs(sum(e["percent"] for e in data["expense_by_category"]) - 100.0) < 0.5


def test_income_breakdown(client, accounts):
    account = accounts("Courant")
    salary = category_id(client, "Salaire", "income")
    tx(client, "income", account["id"], 1500, "2026-02-01", salary)
    data = stats(client, **RANGE)
    assert [e["name"] for e in data["income_by_category"]] == ["Salaire"]
    assert data["income_by_category"][0]["percent"] == 100.0


def test_excluded_and_archived_accounts_are_ignored_unless_requested(client, accounts):
    visible = accounts("Courant")
    hidden = client.post("/api/accounts", json={"name": "Pro", "excluded": True}).json()
    closed = client.post("/api/accounts", json={"name": "Ancien"}).json()
    tx(client, "expense", visible["id"], 10, "2026-01-05")
    tx(client, "expense", hidden["id"], 20, "2026-01-05")
    tx(client, "expense", closed["id"], 40, "2026-01-05")
    client.put(f"/api/accounts/{closed['id']}", json={"archived": True})

    assert stats(client, **RANGE)["totals"]["expense"] == 10
    assert stats(client, account_id=hidden["id"], **RANGE)["totals"]["expense"] == 20
    assert stats(client, account_id=closed["id"], **RANGE)["totals"]["expense"] == 40
    assert client.get("/api/stats", params={"account_id": 999, **RANGE}).status_code == 404


def test_currency_selection(client, accounts):
    euro = accounts("Courant")
    dollar = accounts("Compte USD", currency="USD")
    tx(client, "expense", euro["id"], 10, "2026-01-05")
    tx(client, "expense", dollar["id"], 99, "2026-01-05")

    default = stats(client, **RANGE)
    assert default["currencies"] == ["EUR", "USD"]
    assert default["currency"] in ("EUR", "USD")
    usd = stats(client, currency="usd", **RANGE)
    assert usd["currency"] == "USD" and usd["totals"]["expense"] == 99
    eur = stats(client, currency="EUR", **RANGE)
    assert eur["totals"]["expense"] == 10
    # A chosen account decides the currency.
    assert stats(client, account_id=dollar["id"], currency="EUR", **RANGE)["currency"] == "USD"


def test_balance_series(client, accounts):
    source = accounts("Courant", initial_balance=1000)
    target = accounts("Livret", initial_balance=500)
    tx(client, "expense", source["id"], 100, "2025-12-20")  # avant la période
    tx(client, "income", source["id"], 300, "2026-01-10")
    tx(client, "transfer", source["id"], 200, "2026-02-01", to_account_id=target["id"])

    data = stats(client, **RANGE)
    series = data["balance_series"]
    assert series[0]["date"] == "2026-01-01"
    assert series[-1]["date"] == "2026-03-31"
    assert len(series) <= 60
    by_date = {point["date"]: point["balance"] for point in series}
    # Tous comptes : 1500 - 100 + 300, le virement s'annule.
    assert series[0]["balance"] == 1400
    assert series[-1]["balance"] == 1700

    single = stats(client, account_id=source["id"], date_from="2026-01-01", date_to="2026-01-31")
    assert single["balance_series"][-1]["balance"] == 1200  # 1000 - 100 + 300
    after_transfer = stats(client, account_id=source["id"], **RANGE)["balance_series"][-1]
    assert after_transfer["balance"] == 1000  # 1200 - 200
    assert by_date  # points exposés avec leur date


def test_balance_series_is_downsampled(client, accounts):
    account = accounts("Courant", initial_balance=10)
    tx(client, "income", account["id"], 5, "2026-01-02")
    data = stats(client, date_from="2025-01-01", date_to="2026-12-31")
    series = data["balance_series"]
    assert len(series) <= 60
    assert series[0]["date"] == "2025-01-01" and series[-1]["date"] == "2026-12-31"
    assert series[-1]["balance"] == 15
    assert len(data["monthly"]) == 24


def test_validation(client):
    bad = client.get("/api/stats", params={"date_from": "2026-02-30", "date_to": "2026-03-01"})
    assert bad.status_code == 400
    assert client.get("/api/stats", params={"date_from": "nope"}).status_code == 422
    reversed_range = client.get(
        "/api/stats", params={"date_from": "2026-03-01", "date_to": "2026-01-01"}
    )
    assert reversed_range.status_code == 400
    too_long = client.get(
        "/api/stats", params={"date_from": "2000-01-01", "date_to": "2026-01-01"}
    )
    assert too_long.status_code == 400


def test_default_period_and_no_accounts(client):
    data = stats(client)
    assert len(data["monthly"]) == 6
    assert data["balance_series"] == []
    assert data["totals"]["income"] == 0
