"""Slaw Budget extras: category order, merchant rules, and bank file imports."""

from __future__ import annotations

import csv
import io
import json
import logging
import math
import re
from datetime import date, datetime, timedelta

from fastapi import Depends, File, HTTPException, UploadFile
from openpyxl import load_workbook
from pydantic import BaseModel

from .db import db, many, new_id, now_iso, one, plus_hours
from .classifier import (
    apply_pattern_to_existing,
    apply_rule_to_existing,
    classify_transaction,
    matching_transaction_count,
)
from .main import clean_kind, own_category, require_user

log = logging.getLogger("slaw-budget.v11")

KEYWORD_RULES = [
    ("kroger", "Groceries"),
    ("walmart", "Groceries"),
    ("costco", "Groceries"),
    ("trader joe", "Groceries"),
    ("grocery", "Groceries"),
    ("market", "Groceries"),
    ("doordash", "Dining"),
    ("uber eats", "Dining"),
    ("restaurant", "Dining"),
    ("cafe", "Dining"),
    ("coffee", "Dining"),
    ("shell", "Fuel"),
    ("chevron", "Fuel"),
    ("exxon", "Fuel"),
    ("fuel", "Fuel"),
    ("netflix", "Bills / Utilities"),
    ("electric", "Bills / Utilities"),
    ("insurance", "Bills / Utilities"),
    ("utility", "Bills / Utilities"),
]


def register_v11(app) -> None:
    @app.put("/v1/categories/order")
    def reorder(body: OrderIn, auth=Depends(require_user)):
        with db() as conn:
            rows = many(
                conn,
                "SELECT id FROM categories WHERE family_id = ? AND archived = 0",
                (auth["family_id"],),
            )
            known = {row["id"] for row in rows}
            if set(body.ids) != known:
                raise HTTPException(400, "Include every category, once.")
            for index, cid in enumerate(body.ids):
                conn.execute(
                    "UPDATE categories SET sort_order = ? WHERE id = ? AND family_id = ?",
                    (index, cid, auth["family_id"]),
                )
        return {"ok": True}

    @app.get("/v1/transaction-rules")
    def list_transaction_rules(auth=Depends(require_user)):
        with db() as conn:
            rows = many(
                conn,
                """
                SELECT r.*, c.name AS category_name
                FROM transaction_rules r
                LEFT JOIN categories c ON c.id = r.category_id AND c.family_id = r.family_id
                WHERE r.family_id = ?
                ORDER BY length(r.pattern) DESC, r.pattern
                """,
                (auth["family_id"],),
            )
        return {"rules": [_transaction_rule(row) for row in rows]}

    @app.get("/v1/transaction-rules/preview")
    def preview_transaction_rule(
        pattern: str,
        flow_direction: str = "any",
        kind: str | None = None,
        auth=Depends(require_user),
    ):
        clean = _rule_pattern(pattern)
        direction = flow_direction.strip().lower()
        if direction not in {"any", "inflow", "outflow"}:
            raise HTTPException(400, "Rule flow must be any, inflow, or outflow.")
        clean_kind_value = kind.strip().lower() if kind else None
        if clean_kind_value is not None and clean_kind_value not in {"expense", "income", "transfer"}:
            raise HTTPException(400, "Rule kind must be expense, income, or transfer.")
        with db() as conn:
            count = matching_transaction_count(
                conn, auth["family_id"], clean, direction, clean_kind_value
            )
        return {
            "pattern": clean,
            "flow_direction": direction,
            "kind": clean_kind_value,
            "matching_transactions": count,
        }

    @app.post("/v1/transaction-rules")
    def create_transaction_rule(body: TransactionRuleIn, auth=Depends(require_user)):
        pattern = _rule_pattern(body.pattern)
        rule_id = new_id()
        with db() as conn:
            kind, flow_direction, category_id = _validate_transaction_rule(conn, body, auth["family_id"])
            conn.execute(
                "INSERT INTO transaction_rules (id, family_id, pattern, kind, flow_direction, category_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (rule_id, auth["family_id"], pattern, kind, flow_direction, category_id, now_iso()),
            )
            updated = apply_rule_to_existing(conn, auth["family_id"], rule_id)
        return {"ok": True, "id": rule_id, "updated_transactions": updated}

    @app.patch("/v1/transaction-rules/{rule_id}")
    def patch_transaction_rule(rule_id: str, body: TransactionRulePatch, auth=Depends(require_user)):
        with db() as conn:
            row = one(conn, "SELECT * FROM transaction_rules WHERE id = ? AND family_id = ?", (rule_id, auth["family_id"]))
            if row is None:
                raise HTTPException(404, "Not found")
            merged = TransactionRuleIn(
                pattern=body.pattern if body.pattern is not None else row["pattern"],
                kind=body.kind if body.kind is not None else row["kind"],
                flow_direction=body.flow_direction if body.flow_direction is not None else row["flow_direction"],
                category_id=body.category_id if "category_id" in body.model_fields_set else row["category_id"],
            )
            pattern = _rule_pattern(merged.pattern)
            kind, flow_direction, category_id = _validate_transaction_rule(conn, merged, auth["family_id"])
            conn.execute(
                "UPDATE transaction_rules SET pattern = ?, kind = ?, flow_direction = ?, category_id = ? WHERE id = ? AND family_id = ?",
                (pattern, kind, flow_direction, category_id, rule_id, auth["family_id"]),
            )
            if row["pattern"] != pattern or row["flow_direction"] != flow_direction:
                apply_pattern_to_existing(
                    conn, auth["family_id"], row["pattern"], row["flow_direction"]
                )
            updated = apply_rule_to_existing(conn, auth["family_id"], rule_id)
            result = one(
                conn,
                "SELECT r.*, c.name AS category_name FROM transaction_rules r LEFT JOIN categories c ON c.id = r.category_id AND c.family_id = r.family_id WHERE r.id = ? AND r.family_id = ?",
                (rule_id, auth["family_id"]),
            )
        return {**_transaction_rule(result), "updated_transactions": updated}

    @app.delete("/v1/transaction-rules/{rule_id}")
    def delete_transaction_rule(rule_id: str, auth=Depends(require_user)):
        with db() as conn:
            removed = conn.execute(
                "DELETE FROM transaction_rules WHERE id = ? AND family_id = ?",
                (rule_id, auth["family_id"]),
            ).rowcount
            conn.execute("DELETE FROM category_rules WHERE id = ? AND family_id = ?", (rule_id, auth["family_id"]))
        if not removed:
            raise HTTPException(404, "Not found")
        return {"ok": True}

    @app.post("/v1/imports/parse")
    async def parse_import(file: UploadFile = File(...), auth=Depends(require_user)):
        raw = await file.read()
        if len(raw) > 8_000_000:
            raise HTTPException(400, "That file is larger than 8 MB.")
        name = file.filename or "export"
        headers, rows = _parse_table(name, raw)
        if not rows:
            raise HTTPException(400, "That file doesn't have any data rows.")
        suggested = _guess_columns(headers)
        session_id = new_id()
        with db() as conn:
            conn.execute(
                """
                INSERT INTO import_sessions (
                    id, family_id, member_id, filename, headers_json, rows_json, created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    auth["family_id"],
                    auth["member_id"],
                    name[:180],
                    json.dumps(headers),
                    json.dumps(rows[:8000]),
                    now_iso(),
                    plus_hours(2),
                ),
            )
        return {
            "import_id": session_id,
            "filename": name,
            "columns": headers,
            "sample": rows[:8],
            "row_count": min(len(rows), 8000),
            "suggested": suggested,
        }

    @app.post("/v1/imports/{import_id}/commit")
    def commit_import(import_id: str, body: ImportCommit, auth=Depends(require_user)):
        with db() as conn:
            session = one(
                conn,
                "SELECT * FROM import_sessions WHERE id = ? AND family_id = ?",
                (import_id, auth["family_id"]),
            )
            if session is None or session["expires_at"] < now_iso():
                raise HTTPException(404, "That import expired. Upload the file again.")
            headers = json.loads(session["headers_json"])
            table = json.loads(session["rows_json"])
            imported, skipped, categorized = _apply_rows(conn, auth, headers, table, body)
            conn.execute("DELETE FROM import_sessions WHERE id = ?", (import_id,))
        return {"imported": imported, "skipped": skipped, "categorized": categorized}

def Depends_user():
    return require_user


class OrderIn(BaseModel):
    ids: list[str]


class TransactionRuleIn(BaseModel):
    pattern: str
    kind: str
    flow_direction: str = "any"
    category_id: str | None = None


class TransactionRulePatch(BaseModel):
    pattern: str | None = None
    kind: str | None = None
    flow_direction: str | None = None
    category_id: str | None = None


class ImportCommit(BaseModel):
    date_column: int
    description_column: int
    amount_column: int | None = None
    debit_column: int | None = None
    credit_column: int | None = None
    flip_signs: bool = False
    has_header: bool = True


def _blank(value: str | None) -> str | None:
    if value is None:
        return None
    text = value.strip()
    return text or None


def _transaction_rule(row) -> dict:
    return {
        "id": row["id"],
        "pattern": row["pattern"],
        "kind": row["kind"],
        "flow_direction": row["flow_direction"],
        "category_id": row["category_id"],
        "category_name": row["category_name"],
    }


def _rule_pattern(value: str) -> str:
    pattern = " ".join(value.strip().split()).lower()
    if len(pattern) < 2 or len(pattern) > 80:
        raise HTTPException(400, "Rule text must be between 2 and 80 characters.")
    return pattern


def _validate_transaction_rule(conn, body: TransactionRuleIn, family_id: str) -> tuple[str, str, str | None]:
    kind = clean_kind(body.kind)
    direction = body.flow_direction.strip().lower()
    if direction not in {"any", "inflow", "outflow"}:
        raise HTTPException(400, "Rule flow must be any, inflow, or outflow.")
    category_id = body.category_id or None
    if kind == "expense":
        if not category_id:
            raise HTTPException(400, "Expense rules need a category.")
        own_category(conn, family_id, category_id)
    else:
        category_id = None
    return kind, direction, category_id


def _parse_table(filename: str, raw: bytes) -> tuple[list[str], list[list[str]]]:
    lower = filename.lower()
    if lower.endswith(".xlsx") or raw[:2] == b"PK":
        return _parse_xlsx(raw)
    text = raw.decode("utf-8-sig", errors="replace")
    return _parse_csv(text)


def _parse_csv(text: str) -> tuple[list[str], list[list[str]]]:
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(text), dialect)
    table = [[cell.strip() for cell in row] for row in reader if any(cell.strip() for cell in row)]
    if not table:
        return [], []
    width = max(len(row) for row in table)
    table = [row + [""] * (width - len(row)) for row in table]
    headers = _headers(table[0])
    return headers, table[1:] if _looks_like_header(table[0]) else table


def _parse_xlsx(raw: bytes) -> tuple[list[str], list[list[str]]]:
    try:
        book = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    except Exception as exc:
        raise HTTPException(400, "That Excel file couldn't be read.") from exc
    sheet = book.active
    table = []
    for row in sheet.iter_rows(values_only=True):
        cells = ["" if value is None else str(value).strip() for value in row]
        if any(cells):
            table.append(cells)
    book.close()
    if not table:
        return [], []
    width = max(len(row) for row in table)
    table = [row + [""] * (width - len(row)) for row in table]
    headers = _headers(table[0])
    return headers, table[1:] if _looks_like_header(table[0]) else table


def _headers(row: list[str]) -> list[str]:
    headers = []
    for index, cell in enumerate(row):
        headers.append(cell.strip() or f"Column {index + 1}")
    return headers


def _looks_like_header(row: list[str]) -> bool:
    blob = " ".join(row).lower()
    return any(word in blob for word in ("date", "amount", "description", "debit", "credit", "merchant"))


def _guess_columns(headers: list[str]) -> dict:
    labels = [header.lower() for header in headers]

    def find(*needles: str) -> int | None:
        for index, label in enumerate(labels):
            if any(needle in label for needle in needles):
                return index
        return None

    return {
        "date_column": find("date", "posted") if find("date", "posted") is not None else 0,
        "description_column": find("description", "merchant", "name", "payee", "memo")
        if find("description", "merchant", "name", "payee", "memo") is not None
        else min(1, len(headers) - 1),
        "amount_column": find("amount"),
        "debit_column": find("debit", "withdrawal"),
        "credit_column": find("credit", "deposit"),
    }


def _apply_rows(conn, auth, headers, table, body: ImportCommit) -> tuple[int, int, int]:
    imported = skipped = categorized = 0
    rules = many(conn, "SELECT pattern, category_id FROM category_rules WHERE family_id = ?", (auth["family_id"],))
    categories = many(
        conn,
        "SELECT id, name FROM categories WHERE family_id = ? AND archived = 0",
        (auth["family_id"],),
    )
    by_name = {row["name"].lower(): row["id"] for row in categories}
    for row in table:
        parsed = _row_to_txn(row, body)
        if parsed is None:
            continue
        day_on, merchant, amount, initial_kind = parsed
        direction = "inflow" if initial_kind == "income" else "outflow"
        kind, category_id, matched_rule = classify_transaction(
            conn, auth["family_id"], merchant, initial_kind, direction
        )
        existing = one(
            conn,
            """
            SELECT id FROM transactions
            WHERE family_id = ? AND occurred_on = ? AND lower(merchant) = lower(?)
              AND amount_cents = ? AND kind = ? AND direction = ?
            """,
            (auth["family_id"], day_on, merchant, amount, kind, direction),
        )
        if existing:
            skipped += 1
            continue
        if kind == "expense" and category_id is None and matched_rule is None:
            category_id = _categorize(merchant, rules, by_name)
        if category_id:
            categorized += 1
        conn.execute(
            """
            INSERT INTO transactions (
                id, family_id, category_id, member_id, merchant, amount_cents, kind, direction,
                occurred_on, note, source, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 'import', ?)
            """,
            (new_id(), auth["family_id"], category_id, auth["member_id"], merchant, amount, kind, direction, day_on, now_iso()),
        )
        imported += 1
    return imported, skipped, categorized


def _row_to_txn(row: list[str], body: ImportCommit):
    if body.date_column >= len(row) or body.description_column >= len(row):
        return None
    day_on = _flex_date(row[body.date_column])
    merchant = " ".join(row[body.description_column].split())[:80]
    if not day_on or not merchant:
        return None
    if body.debit_column is not None or body.credit_column is not None:
        debit = _amount(row[body.debit_column]) if body.debit_column is not None and body.debit_column < len(row) else 0
        credit = _amount(row[body.credit_column]) if body.credit_column is not None and body.credit_column < len(row) else 0
        if debit and not credit:
            return day_on, merchant, abs(debit), "expense"
        if credit and not debit:
            return day_on, merchant, abs(credit), "income"
        return None
    if body.amount_column is None or body.amount_column >= len(row):
        return None
    amount = _amount(row[body.amount_column])
    if amount is None or amount == 0:
        return None
    if body.flip_signs:
        amount = -amount
    kind = "income" if amount < 0 else "expense"
    return day_on, merchant, abs(amount), kind


def _amount(raw: str) -> int | None:
    text = (raw or "").strip()
    if not text:
        return 0
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1]
    text = text.replace("$", "").replace(",", "").replace(" ", "")
    if text.startswith("+"):
        text = text[1:]
    if text.startswith("-"):
        negative = True
        text = text[1:]
    try:
        value = float(text)
    except ValueError:
        return None
    cents = int(math.floor(value * 100 + 0.5))
    return -cents if negative else cents


def _flex_date(raw: str) -> str | None:
    text = (raw or "").strip()
    if not text:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}", text):
        return text[:10]
    for fmt in ("%m/%d/%Y", "%m/%d/%y", "%Y/%m/%d", "%m-%d-%Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(text[:20], fmt).date().isoformat()
        except ValueError:
            continue
    if re.match(r"^\d{5}(\.\d+)?$", text):
        # Excel serial day, 1899-12-30 origin.
        serial = int(float(text))
        return (date(1899, 12, 30) + timedelta(days=serial)).isoformat()
    return None


def _categorize(merchant: str, rules, by_name: dict[str, str]) -> str | None:
    hay = merchant.lower()
    for rule in rules:
        if rule["pattern"] in hay:
            return rule["category_id"]
    for needle, name in KEYWORD_RULES:
        if needle in hay and name.lower() in by_name:
            return by_name[name.lower()]
    return None


