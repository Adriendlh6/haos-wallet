from __future__ import annotations

import sqlite3


def category_id(client, name: str, cat_type: str = "expense") -> int:
    for category in client.get("/api/categories", params={"type": cat_type}).json():
        if category["name"] == name:
            return category["id"]
    raise AssertionError(f"category {name} not found")


def spend(client, account_id: int, amount: float, date: str, category: int | None = None):
    response = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "account_id": account_id,
            "amount": amount,
            "date": date,
            "category_id": category,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def make_budget(client, **overrides):
    payload = {
        "name": "Budget",
        "amount": 200,
        "currency": "EUR",
        "period_type": "monthly",
        "category_ids": [],
    }
    payload.update(overrides)
    response = client.post("/api/budgets", json=payload, params={"month": "2026-03"})
    assert response.status_code == 201, response.text
    return response.json()


def set_created_at(db_path, budget_id: int, created_at: str) -> None:
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE budgets SET created_at = ? WHERE id = ?", (created_at, budget_id))
    conn.commit()
    conn.close()


def get_budget(client, budget_id: int, month: str):
    response = client.get(f"/api/budgets/{budget_id}", params={"month": month})
    assert response.status_code == 200, response.text
    return response.json()


def test_spent_includes_subcategories_and_ignores_other_data(client, accounts):
    eur = accounts("Courant")
    usd = accounts("Dollar", currency="USD")
    other = accounts("Livret")
    food = category_id(client, "Alimentation")
    transport = category_id(client, "Transport")
    resto = client.post(
        "/api/categories",
        json={"name": "Restaurants", "type": "expense", "parent_id": food},
    ).json()["id"]

    spend(client, eur["id"], 60, "2026-03-02", food)
    spend(client, eur["id"], 40, "2026-03-03", resto)
    spend(client, eur["id"], 100, "2026-03-04", transport)  # other category
    spend(client, eur["id"], 500, "2026-04-02", food)  # other month
    spend(client, usd["id"], 75, "2026-03-05", food)  # other currency
    client.post(  # transfers never count
        "/api/transactions",
        json={
            "type": "transfer",
            "account_id": eur["id"],
            "to_account_id": other["id"],
            "amount": 300,
            "date": "2026-03-06",
        },
    )
    client.post(  # incomes never count
        "/api/transactions",
        json={"type": "income", "account_id": eur["id"], "amount": 900, "date": "2026-03-07"},
    )

    budget = make_budget(client, name="Courses", category_ids=[food])
    assert budget["spent"] == 100
    assert budget["available"] == 200
    assert budget["remaining"] == 100
    assert budget["percent"] == 50
    assert budget["status"] == "ok"
    assert [c["name"] for c in budget["categories"]] == ["Alimentation"]

    assert get_budget(client, budget["id"], "2026-04")["spent"] == 500
    assert get_budget(client, budget["id"], "2026-05")["spent"] == 0

    usd_budget = make_budget(client, name="USD", currency="usd", category_ids=[food])
    assert usd_budget["currency"] == "USD"
    assert usd_budget["spent"] == 75

    everything = make_budget(client, name="Tout", amount=1000)
    # Includes uncategorised expenses and every category, but no transfers.
    spend(client, eur["id"], 25, "2026-03-08")
    assert get_budget(client, everything["id"], "2026-03")["spent"] == 60 + 40 + 100 + 25


def test_status_thresholds(client, accounts):
    account = accounts("Courant")
    food = category_id(client, "Alimentation")
    budget = make_budget(client, category_ids=[food])

    spend(client, account["id"], 159, "2026-03-02", food)
    assert get_budget(client, budget["id"], "2026-03")["status"] == "ok"

    spend(client, account["id"], 1, "2026-03-03", food)  # exactly 80 %
    current = get_budget(client, budget["id"], "2026-03")
    assert current["status"] == "warning" and current["percent"] == 80

    spend(client, account["id"], 40, "2026-03-04", food)  # exactly 100 %
    current = get_budget(client, budget["id"], "2026-03")
    assert current["status"] == "warning" and current["overspent"] == 0

    spend(client, account["id"], 10, "2026-03-05", food)
    current = get_budget(client, budget["id"], "2026-03")
    assert current["status"] == "over"
    assert current["overspent"] == 10
    assert current["remaining"] == -10


def test_custom_period_budget(client, accounts):
    account = accounts("Courant")
    budget = make_budget(
        client,
        name="Vacances",
        amount=500,
        period_type="custom",
        start_date="2026-03-10",
        end_date="2026-04-10",
        rollover=True,  # ignored for custom budgets
    )
    assert budget["rollover"] is False

    spend(client, account["id"], 100, "2026-03-09")  # before
    spend(client, account["id"], 120, "2026-03-10")
    spend(client, account["id"], 80, "2026-04-10")
    spend(client, account["id"], 50, "2026-04-11")  # after

    for month in ("2026-03", "2026-04"):
        view = get_budget(client, budget["id"], month)
        assert view["spent"] == 200
        assert view["period_start"] == "2026-03-10"
        assert view["period_end"] == "2026-04-10"

    ids = lambda month: [  # noqa: E731
        b["id"] for b in client.get("/api/budgets", params={"month": month}).json()
    ]
    assert budget["id"] in ids("2026-03")
    assert budget["id"] in ids("2026-04")
    assert budget["id"] not in ids("2026-05")
    assert budget["id"] not in ids("2026-02")


def test_rollover_across_months(client, accounts, db_path):
    account = accounts("Courant")
    rolling = make_budget(client, name="Reporté", amount=100, rollover=True)
    plain = make_budget(client, name="Simple", amount=100)
    set_created_at(db_path, rolling["id"], "2026-01-15 10:00:00")
    set_created_at(db_path, plain["id"], "2026-01-15 10:00:00")

    spend(client, account["id"], 30, "2026-01-20")
    spend(client, account["id"], 120, "2026-02-10")
    spend(client, account["id"], 200, "2026-04-05")

    jan = get_budget(client, rolling["id"], "2026-01")
    assert jan["carry_in"] == 0 and jan["available"] == 100

    feb = get_budget(client, rolling["id"], "2026-02")
    assert feb["carry_in"] == 70
    assert feb["available"] == 170
    assert feb["spent"] == 120
    assert feb["remaining"] == 50

    mar = get_budget(client, rolling["id"], "2026-03")
    assert mar["carry_in"] == 50 and mar["available"] == 150 and mar["spent"] == 0

    apr = get_budget(client, rolling["id"], "2026-04")
    assert apr["carry_in"] == 150 and apr["available"] == 250
    assert apr["remaining"] == 50

    may = get_budget(client, rolling["id"], "2026-05")
    assert may["carry_in"] == 50  # 250 - 200

    # Overspending never produces a negative carry.
    spend(client, account["id"], 900, "2026-05-02")
    jun = get_budget(client, rolling["id"], "2026-06")
    assert jun["carry_in"] == 0 and jun["available"] == 100

    # Without rollover every month starts from the base amount.
    assert get_budget(client, plain["id"], "2026-03")["available"] == 100
    assert get_budget(client, plain["id"], "2026-03")["carry_in"] == 0


def test_validation_and_crud(client, accounts):
    accounts("Courant")
    food = category_id(client, "Alimentation")
    salary = category_id(client, "Salaire", "income")

    def post(**overrides):
        payload = {
            "name": "B",
            "amount": 10,
            "currency": "EUR",
            "period_type": "monthly",
        }
        payload.update(overrides)
        return client.post("/api/budgets", json=payload)

    assert post(amount=0).status_code == 422
    assert post(name="  ").status_code == 422
    assert post(period_type="custom").status_code == 422
    assert post(period_type="custom", start_date="2026-05-01", end_date="2026-04-01").status_code == 422
    assert post(period_type="custom", start_date="2026-13-01", end_date="2026-14-01").status_code == 422
    assert post(category_ids=[salary]).status_code == 400
    assert post(category_ids=[9999]).status_code == 400

    created = post(name="Courses", category_ids=[food, food])
    assert created.status_code == 201
    budget = created.json()
    assert budget["category_ids"] == [food]
    assert post(name="courses").status_code == 409

    updated = client.put(
        f"/api/budgets/{budget['id']}",
        json={
            "name": "Courses du mois",
            "amount": 350,
            "currency": "EUR",
            "period_type": "monthly",
            "rollover": True,
            "category_ids": [],
        },
    )
    assert updated.status_code == 200
    assert updated.json()["amount"] == 350
    assert updated.json()["rollover"] is True
    assert updated.json()["categories"] == []

    other = post(name="Autre").json()
    clash = client.put(
        f"/api/budgets/{other['id']}",
        json={"name": "COURSES DU MOIS", "amount": 5, "currency": "EUR", "period_type": "monthly"},
    )
    assert clash.status_code == 409

    assert client.put(
        "/api/budgets/999",
        json={"name": "X", "amount": 5, "currency": "EUR", "period_type": "monthly"},
    ).status_code == 404
    assert client.get("/api/budgets/999").status_code == 404
    assert client.delete("/api/budgets/999").status_code == 404
    assert client.get("/api/budgets", params={"month": "2026-13"}).status_code == 422

    assert client.delete(f"/api/budgets/{budget['id']}").status_code == 204
    assert [b["name"] for b in client.get("/api/budgets", params={"month": "2026-03"}).json()] == ["Autre"]


def test_deleting_a_category_unlinks_it_from_budgets(client, accounts):
    accounts("Courant")
    food = category_id(client, "Alimentation")
    transport = category_id(client, "Transport")
    budget = make_budget(client, category_ids=[food, transport])
    assert client.delete(f"/api/categories/{food}").status_code == 204
    view = get_budget(client, budget["id"], "2026-03")
    assert view["category_ids"] == [transport]


def test_dashboard_budget_summary(client, accounts):
    account = accounts("Courant")
    food = category_id(client, "Alimentation")
    # 90 spent on food: 9 %, 90 %, 150 %, 45 % and 100 % of the budgets below.
    for index, amount in enumerate([1000, 100, 60, 200, 90]):
        make_budget(client, name=f"B{index}", amount=amount, category_ids=[food])
    spend(client, account["id"], 90, "2026-03-02", food)

    summary = client.get("/api/dashboard", params={"month": "2026-03"}).json()["budgets"]
    assert summary["total"] == 5
    assert summary["alert_count"] == 3  # 90 % (warning), 100 % (warning), 150 % (over)
    assert len(summary["items"]) == 4
    percents = [item["percent"] for item in summary["items"]]
    assert percents == [150, 100, 90, 45]
    assert summary["items"][0]["status"] == "over"

    other_month = client.get("/api/dashboard", params={"month": "2026-04"}).json()["budgets"]
    assert other_month["total"] == 5 and other_month["alert_count"] == 0


def test_budget_scoped_to_account(client, accounts):
    courant = accounts("Courant")
    livret_resp = client.post(
        "/api/accounts",
        json={
            "name": "Livret",
            "currency": "EUR",
            "initial_balance": 0,
            "type": "epargne",
        },
    )
    assert livret_resp.status_code == 201, livret_resp.text
    livret = livret_resp.json()
    food = category_id(client, "Alimentation")

    spend(client, courant["id"], 40, "2026-03-02", food)
    spend(client, livret["id"], 70, "2026-03-03", food)

    linked = make_budget(
        client,
        name="Courses courant",
        category_ids=[food],
        account_id=courant["id"],
    )
    assert linked["account_id"] == courant["id"]
    assert linked["account_name"] == "Courant"
    assert linked["spent"] == 40

    global_budget = make_budget(client, name="Courses global", category_ids=[food])
    assert global_budget["account_id"] is None
    assert global_budget["spent"] == 110

    bad = client.post(
        "/api/budgets",
        json={
            "name": "Compte fantôme",
            "amount": 50,
            "currency": "EUR",
            "period_type": "monthly",
            "account_id": 9999,
            "category_ids": [food],
        },
        params={"month": "2026-03"},
    )
    assert bad.status_code == 400

    not_courant = client.put(
        f"/api/budgets/{linked['id']}",
        json={
            "name": "Courses courant",
            "amount": 200,
            "currency": "EUR",
            "period_type": "monthly",
            "account_id": livret["id"],
            "category_ids": [food],
        },
        params={"month": "2026-03"},
    )
    assert not_courant.status_code == 400

    create_livret = client.post(
        "/api/budgets",
        json={
            "name": "Sur livret",
            "amount": 50,
            "currency": "EUR",
            "period_type": "monthly",
            "account_id": livret["id"],
            "category_ids": [food],
        },
        params={"month": "2026-03"},
    )
    assert create_livret.status_code == 400
