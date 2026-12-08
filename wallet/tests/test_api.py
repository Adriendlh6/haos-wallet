from __future__ import annotations

import copy


def category_id(client, name: str, cat_type: str) -> int:
    for category in client.get("/api/categories", params={"type": cat_type}).json():
        if category["name"] == name:
            return category["id"]
    raise AssertionError(f"category {name} not found")


def add_tx(client, **overrides):
    payload = {
        "type": "expense",
        "account_id": 1,
        "amount": 10,
        "description": "",
        "date": "2026-03-10",
    }
    payload.update(overrides)
    response = client.post("/api/transactions", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def balance(client, account_id: int) -> float:
    return client.get(f"/api/accounts/{account_id}").json()["balance"]


# --- startup / deletes ------------------------------------------------------


def test_delete_routes_return_204_or_404(client, accounts):
    assert client.delete("/api/accounts/999").status_code == 404
    assert client.delete("/api/transactions/999").status_code == 404
    assert client.delete("/api/categories/999").status_code == 404
    assert client.delete("/api/labels/999").status_code == 404

    account = accounts("Courant")
    response = client.delete(f"/api/accounts/{account['id']}")
    assert response.status_code == 204
    assert response.content == b""


# --- categories --------------------------------------------------------------


def test_category_crud_and_rules(client):
    food = category_id(client, "Alimentation", "expense")

    created = client.post(
        "/api/categories",
        json={"name": "Restaurants", "type": "expense", "parent_id": food, "color": "#112233"},
    )
    assert created.status_code == 201
    sub = created.json()
    assert sub["parent_name"] == "Alimentation"

    # Duplicate name under the same parent.
    dup = client.post(
        "/api/categories",
        json={"name": "restaurants", "type": "expense", "parent_id": food},
    )
    assert dup.status_code == 409

    # Only two levels, parent must share the type.
    assert (
        client.post(
            "/api/categories",
            json={"name": "Sushi", "type": "expense", "parent_id": sub["id"]},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/categories",
            json={"name": "Bonus", "type": "income", "parent_id": food},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/categories", json={"name": "X", "type": "expense", "color": "red"}
        ).status_code
        == 422
    )

    renamed = client.put(
        f"/api/categories/{sub['id']}",
        json={"name": "Resto", "type": "expense", "parent_id": food, "color": "#445566"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Resto"

    # Deleting the parent promotes the child and nulls transaction categories.
    client.post("/api/accounts", json={"name": "Courant"})
    tx = add_tx(client, category_id=food)
    assert client.delete(f"/api/categories/{food}").status_code == 204
    assert client.get(f"/api/transactions/{tx['id']}").json()["category_id"] is None
    promoted = [c for c in client.get("/api/categories").json() if c["id"] == sub["id"]][0]
    assert promoted["parent_id"] is None


def test_category_type_cannot_change_when_used(client, accounts):
    accounts("Courant")
    food = category_id(client, "Alimentation", "expense")
    add_tx(client, category_id=food)
    response = client.put(
        f"/api/categories/{food}",
        json={"name": "Alimentation", "type": "income"},
    )
    assert response.status_code == 400


# --- labels ------------------------------------------------------------------


def test_labels_and_limit_of_five(client, accounts):
    accounts("Courant")
    ids = []
    for index in range(6):
        response = client.post("/api/labels", json={"name": f"L{index}", "color": "#aabbcc"})
        assert response.status_code == 201
        ids.append(response.json()["id"])

    assert client.post("/api/labels", json={"name": "l0"}).status_code == 409

    ok = add_tx(client, label_ids=ids[:5])
    assert len(ok["labels"]) == 5

    too_many = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "account_id": 1,
            "amount": 1,
            "date": "2026-03-10",
            "label_ids": ids,
        },
    )
    assert too_many.status_code == 400

    unknown = client.post(
        "/api/transactions",
        json={
            "type": "expense",
            "account_id": 1,
            "amount": 1,
            "date": "2026-03-10",
            "label_ids": [999],
        },
    )
    assert unknown.status_code == 400

    # Deleting a label detaches it.
    assert client.delete(f"/api/labels/{ids[0]}").status_code == 204
    assert len(client.get(f"/api/transactions/{ok['id']}").json()["labels"]) == 4

    # Usage count and rename.
    label = client.get("/api/labels").json()[0]
    assert label["usage_count"] == 1
    renamed = client.put(f"/api/labels/{label['id']}", json={"name": "Renommé"})
    assert renamed.json()["name"] == "Renommé"


# --- transactions ------------------------------------------------------------


def test_signs_and_category_type_validation(client, accounts):
    accounts("Courant", initial_balance=100)
    salary = category_id(client, "Salaire", "income")
    food = category_id(client, "Alimentation", "expense")

    expense = add_tx(client, amount=30, category_id=food)
    assert expense["amount"] == -30 and expense["type"] == "expense"
    income = add_tx(client, type="income", amount=500, category_id=salary)
    assert income["amount"] == 500 and income["type"] == "income"
    assert balance(client, 1) == 570

    wrong = client.post(
        "/api/transactions",
        json={"type": "expense", "account_id": 1, "amount": 1, "date": "2026-03-10", "category_id": salary},
    )
    assert wrong.status_code == 400

    assert (
        client.post(
            "/api/transactions",
            json={"type": "expense", "account_id": 1, "amount": 1, "date": "2026-13-45"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/transactions",
            json={"type": "expense", "account_id": 1, "amount": 0, "date": "2026-03-10"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/transactions",
            json={"type": "expense", "account_id": 99, "amount": 1, "date": "2026-03-10"},
        ).status_code
        == 400
    )

    updated = client.put(
        f"/api/transactions/{expense['id']}",
        json={
            "type": "income",
            "account_id": 1,
            "amount": 12,
            "date": "2026-03-11",
            "category_id": salary,
            "description": "Remboursement",
        },
    )
    assert updated.status_code == 200
    assert updated.json()["amount"] == 12
    assert balance(client, 1) == 100 + 12 + 500


# --- transfers ---------------------------------------------------------------


def test_transfers_move_money_but_not_income_or_expense(client, accounts):
    a = accounts("A", initial_balance=100)
    b = accounts("B", initial_balance=0)

    transfer = add_tx(
        client,
        type="transfer",
        account_id=a["id"],
        to_account_id=b["id"],
        amount=40,
        description="Épargne",
    )
    assert transfer["type"] == "transfer"
    assert transfer["amount"] == -40
    assert transfer["transfer_from_account_id"] == a["id"]
    assert transfer["transfer_to_account_id"] == b["id"]
    assert balance(client, a["id"]) == 60
    assert balance(client, b["id"]) == 40

    listing = client.get("/api/transactions", params={"type": "transfer"}).json()
    assert listing["total"] == 2
    leg_in = [tx for tx in listing["items"] if tx["amount"] > 0][0]
    assert leg_in["transfer_from_account_id"] == a["id"]
    assert leg_in["transfer_to_account_id"] == b["id"]
    assert leg_in["peer_account_name"] == "A"
    assert client.get("/api/transactions", params={"type": "income"}).json()["total"] == 0
    assert client.get("/api/transactions", params={"type": "expense"}).json()["total"] == 0

    dash = client.get("/api/dashboard", params={"month": "2026-03"}).json()
    assert dash["income"] == 0 and dash["expense"] == 0
    assert dash["balances"] == [{"currency": "EUR", "balance": 100.0}]

    # Editing through the destination leg updates both legs.
    updated = client.put(
        f"/api/transactions/{leg_in['id']}",
        json={
            "type": "transfer",
            "account_id": a["id"],
            "to_account_id": b["id"],
            "amount": 25,
            "date": "2026-03-12",
        },
    )
    assert updated.status_code == 200
    assert balance(client, a["id"]) == 75
    assert balance(client, b["id"]) == 25
    assert client.get("/api/transactions", params={"type": "transfer"}).json()["total"] == 2

    # Converting a transfer into an expense removes the other leg.
    converted = client.put(
        f"/api/transactions/{updated.json()['id']}",
        json={"type": "expense", "account_id": a["id"], "amount": 5, "date": "2026-03-12"},
    )
    assert converted.status_code == 200
    assert client.get("/api/transactions", params={"type": "transfer"}).json()["total"] == 0
    assert balance(client, b["id"]) == 0

    # Deleting one leg of a transfer deletes both.
    again = add_tx(client, type="transfer", account_id=a["id"], to_account_id=b["id"], amount=10)
    assert client.delete(f"/api/transactions/{again['id']}").status_code == 204
    assert client.get("/api/transactions", params={"type": "transfer"}).json()["total"] == 0


def test_transfer_validation(client, accounts):
    a = accounts("A")
    b = accounts("B")
    usd = accounts("USD", currency="USD")

    def post(**extra):
        payload = {"type": "transfer", "account_id": a["id"], "amount": 5, "date": "2026-03-10"}
        payload.update(extra)
        return client.post("/api/transactions", json=payload)

    assert post().status_code == 400
    assert post(to_account_id=a["id"]).status_code == 400
    assert post(to_account_id=999).status_code == 400
    assert post(to_account_id=usd["id"]).status_code == 400
    assert post(to_account_id=b["id"]).status_code == 201


def test_deleting_account_keeps_other_leg_balance(client, accounts):
    a = accounts("A", initial_balance=50)
    b = accounts("B")
    add_tx(client, type="transfer", account_id=a["id"], to_account_id=b["id"], amount=20)
    assert client.delete(f"/api/accounts/{a['id']}").status_code == 204

    remaining = client.get("/api/transactions").json()
    assert remaining["total"] == 1
    assert remaining["items"][0]["type"] == "income"
    assert balance(client, b["id"]) == 20


# --- filters -----------------------------------------------------------------


def test_filters_search_and_pagination(client, accounts):
    a = accounts("A")
    b = accounts("B")
    food = category_id(client, "Alimentation", "expense")
    transport = category_id(client, "Transport", "expense")
    sub = client.post(
        "/api/categories",
        json={"name": "Restaurants", "type": "expense", "parent_id": food},
    ).json()
    label = client.post("/api/labels", json={"name": "Vacances"}).json()

    add_tx(client, account_id=a["id"], description="Pain 100%", category_id=food, date="2026-01-10")
    add_tx(client, account_id=a["id"], description="Dîner", category_id=sub["id"], date="2026-02-10", label_ids=[label["id"]])
    add_tx(client, account_id=b["id"], description="Bus", category_id=transport, date="2026-03-10")
    add_tx(client, type="income", account_id=b["id"], amount=100, description="Paie", date="2026-03-11")

    def query(**params):
        response = client.get("/api/transactions", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    assert query()["total"] == 4
    assert query(account_id=b["id"])["total"] == 2
    assert query(type="income")["total"] == 1
    assert query(type="expense")["total"] == 3
    # A parent category also matches its subcategories.
    assert query(category_id=food)["total"] == 2
    assert query(category_id=sub["id"])["total"] == 1
    assert query(label_id=label["id"])["total"] == 1
    assert query(date_from="2026-02-01", date_to="2026-03-10")["total"] == 2
    assert query(q="dîner")["total"] == 1 or query(q="Dîner")["total"] == 1
    assert query(q="100%")["total"] == 1
    assert query(q="%")["total"] == 1  # literal percent sign, not a wildcard
    assert query(q="Transport")["total"] == 1  # matches category name
    assert query(q="zzz")["total"] == 0

    page1 = query(limit=3)
    assert len(page1["items"]) == 3 and page1["has_more"] is True
    page2 = query(limit=3, offset=3)
    assert len(page2["items"]) == 1 and page2["has_more"] is False
    ids = [tx["id"] for tx in page1["items"] + page2["items"]]
    assert len(set(ids)) == 4
    dates = [tx["date"] for tx in page1["items"] + page2["items"]]
    assert dates == sorted(dates, reverse=True)

    assert client.get("/api/transactions", params={"date_from": "nope"}).status_code == 422


# --- dashboard ---------------------------------------------------------------


def test_dashboard(client, accounts):
    a = accounts("A", initial_balance=1000)
    accounts("USD", currency="USD", initial_balance=5)
    food = category_id(client, "Alimentation", "expense")
    transport = category_id(client, "Transport", "expense")
    salary = category_id(client, "Salaire", "income")
    sub = client.post(
        "/api/categories",
        json={"name": "Resto", "type": "expense", "parent_id": food},
    ).json()

    add_tx(client, account_id=a["id"], amount=60, category_id=food, date="2026-03-02")
    add_tx(client, account_id=a["id"], amount=40, category_id=sub["id"], date="2026-03-03")
    add_tx(client, account_id=a["id"], amount=100, category_id=transport, date="2026-03-04")
    add_tx(client, account_id=a["id"], amount=10, date="2026-03-05")
    add_tx(client, type="income", account_id=a["id"], amount=2000, category_id=salary, date="2026-03-06")
    add_tx(client, account_id=a["id"], amount=999, date="2026-04-01")  # other month

    data = client.get("/api/dashboard", params={"month": "2026-03", "currency": "EUR"}).json()
    assert data["currency"] == "EUR"
    assert data["currencies"] == ["EUR", "USD"]
    assert data["income"] == 2000
    assert data["expense"] == 210
    assert data["net"] == 1790
    balances = {entry["currency"]: entry["balance"] for entry in data["balances"]}
    assert balances["EUR"] == 1000 - 210 - 999 + 2000
    assert balances["USD"] == 5

    breakdown = {entry["name"]: entry for entry in data["spending_by_category"]}
    # Subcategory spending is rolled up into its parent.
    assert breakdown["Alimentation"]["total"] == 100
    assert breakdown["Transport"]["total"] == 100
    assert breakdown["Sans catégorie"]["total"] == 10
    assert round(sum(entry["percent"] for entry in data["spending_by_category"])) in (99, 100)

    assert len(data["recent_transactions"]) == 6
    assert data["recent_transactions"][0]["date"] == "2026-04-01"

    usd = client.get("/api/dashboard", params={"month": "2026-03", "currency": "USD"}).json()
    assert usd["currency"] == "USD" and usd["income"] == 0 and usd["expense"] == 0

    assert client.get("/api/dashboard", params={"month": "2026-13"}).status_code == 422
    assert client.get("/api/dashboard").status_code == 200


def test_backup_export_structure(client, accounts):
    accounts("Courant", initial_balance=100)
    backup = client.get("/api/backup/export")
    assert backup.status_code == 200, backup.text
    body = backup.json()
    assert body["format"] == "ha-finances-backup"
    assert body["format_version"] == 1
    assert isinstance(body["data"], dict)
    assert "accounts" in body["data"]
    assert "transactions" in body["data"]


def test_backup_import_round_trip_replace_all(client, accounts):
    a = accounts("A", initial_balance=200)
    add_tx(client, account_id=a["id"], amount=50, description="Courses")
    backup = client.get("/api/backup/export").json()

    # mutate current space after export
    client.post("/api/accounts", json={"name": "Temp", "currency": "EUR"})
    assert len(client.get("/api/accounts").json()) == 2

    imported = client.post("/api/backup/import", json=backup)
    assert imported.status_code == 200, imported.text
    restored_accounts = client.get("/api/accounts").json()
    assert len(restored_accounts) == 1
    assert restored_accounts[0]["name"] == "A"
    restored_txs = client.get("/api/transactions").json()
    assert restored_txs["total"] == 1
    assert restored_txs["items"][0]["description"] == "Courses"


def test_backup_import_rejects_invalid_payload(client):
    invalid = {
        "format": "wrong",
        "format_version": 1,
        "data": {},
    }
    response = client.post("/api/backup/import", json=invalid)
    assert response.status_code == 400
    assert "Format de sauvegarde inconnu" in response.text

    bad_rows = {
        "format": "ha-finances-backup",
        "format_version": 1,
        "data": {"accounts": "oops"},
    }
    response = client.post("/api/backup/import", json=bad_rows)
    assert response.status_code == 422


def test_backup_import_rejects_unknown_version(client):
    payload = client.get("/api/backup/export").json()
    other = copy.deepcopy(payload)
    other["format_version"] = 99
    response = client.post("/api/backup/import", json=other)
    assert response.status_code == 400
