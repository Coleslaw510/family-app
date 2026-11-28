"""Budget-only coverage: schema, categories, file imports, and merchant rules."""

import io

from openpyxl import Workbook


def client_family(client):
    response = client.post("/v1/families", json={"name": "Cole", "family_name": "Slaw Budget"})
    assert response.status_code == 200, response.text
    data = response.json()
    return data, {"Authorization": f"Bearer {data['token']}"}


def categories_by_name(client, headers):
    rows = client.get("/v1/categories", headers=headers).json()["categories"]
    return {row["name"]: row for row in rows}


def test_schema_seeds_budget_categories(client):
    _created, headers = client_family(client)
    first = client.get("/v1/categories", headers=headers).json()["categories"]
    again = client.get("/v1/categories", headers=headers).json()["categories"]
    assert [item["id"] for item in again] == [item["id"] for item in first]
    assert len(first) == 8


def test_category_reorder_and_reassign_delete(client):
    _created, headers = client_family(client)
    by_name = categories_by_name(client, headers)
    groceries, dining = by_name["Groceries"], by_name["Dining"]
    order = [item["id"] for item in client.get("/v1/categories", headers=headers).json()["categories"]]
    order.remove(dining["id"])
    order.insert(0, dining["id"])
    assert client.put("/v1/categories/order", headers=headers, json={"ids": order}).status_code == 200
    renamed = client.patch(
        f"/v1/categories/{dining['id']}", headers=headers,
        json={"name": "Eating out", "color": "#e11d48", "icon": "fork.knife"},
    )
    assert renamed.json()["name"] == "Eating out"
    client.post(
        "/v1/transactions", headers=headers,
        json={"merchant": "Cafe", "amount_cents": 1200, "occurred_on": "2026-11-02", "category_id": dining["id"]},
    )
    blocked = client.delete(f"/v1/categories/{dining['id']}", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["transaction_count"] == 1
    gone = client.delete(f"/v1/categories/{dining['id']}?reassign_to={groceries['id']}", headers=headers)
    assert gone.status_code == 200, gone.text
    txns = client.get("/v1/transactions?month=2026-11", headers=headers).json()["transactions"]
    assert txns[0]["category_id"] == groceries["id"]


def test_csv_and_excel_import_dedupes_and_categorizes(client):
    _created, headers = client_family(client)
    csv_body = "Date,Description,Amount\n2026-03-02,Kroger Market,42.10\n2026-03-02,Kroger Market,42.10\n"
    first = client.post("/v1/imports/parse", headers=headers, files={"file": ("bank.csv", csv_body, "text/csv")})
    assert first.status_code == 200, first.text
    payload = first.json()
    assert payload["suggested"]["date_column"] == 0
    commit = client.post(
        f"/v1/imports/{payload['import_id']}/commit", headers=headers,
        json={"date_column": 0, "description_column": 1, "amount_column": 2, "flip_signs": False, "has_header": True},
    )
    assert commit.status_code == 200, commit.text
    assert (commit.json()["imported"], commit.json()["skipped"], commit.json()["categorized"]) == (1, 1, 1)

    book = Workbook()
    sheet = book.active
    sheet.append(["Posted", "Memo", "Debit", "Credit"])
    sheet.append(["03/04/2026", "Shell Fuel", 40, None])
    sheet.append(["03/05/2026", "Paycheck", None, 1500])
    buffer = io.BytesIO()
    book.save(buffer)
    excel = client.post(
        "/v1/imports/parse", headers=headers,
        files={"file": ("card.xlsx", buffer.getvalue(), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert excel.status_code == 200, excel.text
    done = client.post(
        f"/v1/imports/{excel.json()['import_id']}/commit", headers=headers,
        json={"date_column": 0, "description_column": 1, "debit_column": 2, "credit_column": 3},
    )
    assert done.json()["imported"] == 2
    march = client.get("/v1/transactions?month=2026-03", headers=headers).json()["transactions"]
    kinds = {item["merchant"]: item["kind"] for item in march}
    assert kinds["Shell Fuel"] == "expense"
    assert kinds["Paycheck"] == "income"


def test_rule_sorts_every_transaction_from_one_merchant(client):
    _created, headers = client_family(client)
    by_name = categories_by_name(client, headers)
    for index in range(50):
        client.post(
            "/v1/transactions", headers=headers,
            json={
                "merchant": f"ACME HARDWARE #{index % 4}",
                "amount_cents": 1000 + index,
                "occurred_on": "2026-11-05",
                "category_id": by_name["Groceries"]["id"],
            },
        )
    preview = client.get(
        "/v1/transaction-rules/preview",
        headers=headers,
        params={"pattern": "acme hardware", "flow_direction": "any"},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["matching_transactions"] == 50

    created = client.post(
        "/v1/transaction-rules", headers=headers,
        json={"pattern": "acme hardware", "kind": "expense", "flow_direction": "any",
              "category_id": by_name["Shopping"]["id"]},
    )
    assert created.status_code == 200, created.text
    assert created.json()["updated_transactions"] == 50
    rows = client.get("/v1/transactions?month=2026-11", headers=headers).json()["transactions"]
    assert len(rows) == 50
    assert {row["category_id"] for row in rows} == {by_name["Shopping"]["id"]}


def test_editing_a_rule_resorts_all_matches(client):
    _created, headers = client_family(client)
    by_name = categories_by_name(client, headers)
    for day in range(1, 21):
        client.post(
            "/v1/transactions", headers=headers,
            json={"merchant": "Shell", "amount_cents": 4000, "occurred_on": f"2026-11-{day:02d}"},
        )
    rule = client.post(
        "/v1/transaction-rules", headers=headers,
        json={"pattern": "shell", "kind": "expense", "flow_direction": "outflow",
              "category_id": by_name["Fuel"]["id"]},
    ).json()
    changed = client.patch(
        f"/v1/transaction-rules/{rule['id']}", headers=headers,
        json={"category_id": by_name["Shopping"]["id"]},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["updated_transactions"] == 20
    rows = client.get("/v1/transactions?month=2026-11", headers=headers).json()["transactions"]
    assert {row["category_id"] for row in rows} == {by_name["Shopping"]["id"]}


def test_rule_flow_and_specificity(client):
    _created, headers = client_family(client)
    by_name = categories_by_name(client, headers)
    for merchant, kind in (("Acme Hardware", "expense"), ("Acme Garden", "expense"), ("Acme Rebate", "income")):
        client.post(
            "/v1/transactions", headers=headers,
            json={"merchant": merchant, "amount_cents": 2500, "occurred_on": "2026-11-10", "kind": kind},
        )
    client.post(
        "/v1/transaction-rules", headers=headers,
        json={"pattern": "acme", "kind": "expense", "flow_direction": "any", "category_id": by_name["Groceries"]["id"]},
    )
    client.post(
        "/v1/transaction-rules", headers=headers,
        json={"pattern": "acme hardware", "kind": "expense", "flow_direction": "any", "category_id": by_name["Shopping"]["id"]},
    )
    rows = {row["merchant"]: row for row in client.get("/v1/transactions", headers=headers).json()["transactions"]}
    assert rows["Acme Hardware"]["category_id"] == by_name["Shopping"]["id"]
    assert rows["Acme Garden"]["category_id"] == by_name["Groceries"]["id"]
    assert rows["Acme Rebate"]["kind"] == "income"

    transfer = client.post(
        "/v1/transaction-rules", headers=headers,
        json={"pattern": "acme hardware", "kind": "transfer", "flow_direction": "inflow"},
    )
    assert transfer.status_code == 200, transfer.text
    again = {row["merchant"]: row for row in client.get("/v1/transactions", headers=headers).json()["transactions"]}
    assert again["Acme Hardware"]["category_id"] == by_name["Shopping"]["id"]


def test_rule_is_scoped_to_one_budget(client):
    _created, headers = client_family(client)
    by_name = categories_by_name(client, headers)
    client.post(
        "/v1/transactions", headers=headers,
        json={"merchant": "Costco", "amount_cents": 9000, "occurred_on": "2026-11-03"},
    )
    client.post(
        "/v1/transaction-rules", headers=headers,
        json={"pattern": "costco", "kind": "expense", "flow_direction": "any", "category_id": by_name["Groceries"]["id"]},
    )
    _other, other_headers = client_family(client)
    assert client.get("/v1/transaction-rules", headers=other_headers).json()["rules"] == []
    other_rows = client.get("/v1/transactions", headers=other_headers).json()["transactions"]
    assert other_rows == []


def test_new_manual_transaction_uses_matching_rule(client):
    _created, headers = client_family(client)
    by_name = categories_by_name(client, headers)
    created = client.post(
        "/v1/transaction-rules", headers=headers,
        json={"pattern": "acme hardware", "kind": "expense", "flow_direction": "outflow", "category_id": by_name["Shopping"]["id"]},
    )
    assert created.status_code == 200, created.text
    txn = client.post(
        "/v1/transactions", headers=headers,
        json={"merchant": "ACME Hardware #22", "amount_cents": 1899, "occurred_on": "2026-11-04"},
    )
    assert txn.status_code == 200, txn.text
    assert txn.json()["category_id"] == by_name["Shopping"]["id"]

    chosen = client.post(
        "/v1/transactions", headers=headers,
        json={
            "merchant": "ACME Hardware #22",
            "amount_cents": 500,
            "occurred_on": "2026-11-05",
            "category_id": by_name["Dining"]["id"],
        },
    )
    assert chosen.json()["category_id"] == by_name["Dining"]["id"]

