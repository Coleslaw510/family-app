"""Merchant rules that classify bank and file imports for one budget."""

from __future__ import annotations

from .db import many, one


DEFAULT_CATEGORIES = [
    (("kroger", "walmart", "costco", "trader joe", "grocery", "market"), "Groceries"),
    (("doordash", "uber eats", "restaurant", "cafe", "coffee"), "Dining"),
    (("shell", "chevron", "exxon", "fuel", "gas station"), "Fuel"),
    (("netflix", "electric", "water bill", "insurance", "utility", "internet"), "Bills / Utilities"),
]

DEFAULT_TRANSFER_PATTERNS = (
    "credit card payment",
    "credit card pmt",
    "credit card autopay",
    "card payment",
    "card pmt",
    "payment thank you",
    "autopay credit card",
)


def match_transaction_rule(conn, family_id: str, merchant: str, flow_direction: str):
    """Return the most-specific applicable rule, if one matches."""
    rules = many(
        conn,
        """
        SELECT id, pattern, kind, flow_direction, category_id
        FROM transaction_rules
        WHERE family_id = ?
        ORDER BY length(pattern) DESC,
                 CASE WHEN flow_direction = 'any' THEN 0 ELSE 1 END DESC,
                 created_at DESC, id DESC
        """,
        (family_id,),
    )
    lowered = merchant.casefold()
    for rule in rules:
        if rule["flow_direction"] not in {"any", flow_direction}:
            continue
        # An expense rule sorts money out; it must not turn a deposit into spending.
        if rule["kind"] == "expense" and flow_direction != "outflow":
            continue
        if rule["kind"] == "income" and flow_direction != "inflow":
            continue
        if rule["pattern"].casefold() in lowered:
            return rule
    return None


def classify_transaction(
    conn,
    family_id: str,
    merchant: str,
    kind: str,
    flow_direction: str,
    fallback_category_id: str | None = None,
) -> tuple[str, str | None, str | None]:
    """Return (kind, category_id, matched_rule_id)."""
    rule = match_transaction_rule(conn, family_id, merchant, flow_direction)
    if rule is not None:
        category_id = rule["category_id"] if rule["kind"] == "expense" else None
        return rule["kind"], category_id, rule["id"]

    lowered = merchant.casefold()
    if flow_direction == "outflow" and any(pattern in lowered for pattern in DEFAULT_TRANSFER_PATTERNS):
        return "transfer", None, "default:credit-card-payment"

    if kind == "expense":
        for needles, category_name in DEFAULT_CATEGORIES:
            if any(needle in lowered for needle in needles):
                category = one(
                    conn,
                    "SELECT id FROM categories WHERE family_id = ? AND lower(name) = lower(?) AND archived = 0",
                    (family_id, category_name),
                )
                if category:
                    return kind, category["id"], None

    return kind, fallback_category_id, None


def matching_transaction_count(
    conn,
    family_id: str,
    pattern: str,
    flow_direction: str,
    kind: str | None = None,
) -> int:
    """Count transactions a rule would touch, so the app can warn before saving."""
    rows = many(
        conn,
        "SELECT direction, merchant FROM transactions WHERE family_id = ?",
        (family_id,),
    )
    needle = pattern.casefold()
    count = 0
    for row in rows:
        if needle not in row["merchant"].casefold():
            continue
        if flow_direction != "any" and row["direction"] != flow_direction:
            continue
        if kind == "expense" and row["direction"] != "outflow":
            continue
        if kind == "income" and row["direction"] != "inflow":
            continue
        count += 1
    return count


def _reclassify_matching(conn, family_id: str, pattern: str, flow_direction: str) -> int:
    needle = pattern.casefold()
    rows = many(
        conn,
        "SELECT id, merchant, kind, category_id, direction FROM transactions WHERE family_id = ?",
        (family_id,),
    )
    changed = 0
    for row in rows:
        if needle not in row["merchant"].casefold():
            continue
        if flow_direction != "any" and row["direction"] != flow_direction:
            continue
        kind, category_id, _ = classify_transaction(
            conn, family_id, row["merchant"], row["kind"], row["direction"]
        )
        if row["kind"] == kind and row["category_id"] == category_id:
            continue
        conn.execute(
            "UPDATE transactions SET kind = ?, category_id = ? WHERE id = ? AND family_id = ?",
            (kind, category_id, row["id"], family_id),
        )
        changed += 1
    return changed


def apply_rule_to_existing(conn, family_id: str, rule_id: str) -> int:
    """Re-sort every transaction the rule matches, not only rows where it wins alone."""
    rule = one(
        conn,
        "SELECT * FROM transaction_rules WHERE id = ? AND family_id = ?",
        (rule_id, family_id),
    )
    if rule is None:
        return 0
    return _reclassify_matching(conn, family_id, rule["pattern"], rule["flow_direction"])


def apply_pattern_to_existing(conn, family_id: str, pattern: str, flow_direction: str) -> int:
    """Re-run classification for transactions under a pattern that just changed."""
    return _reclassify_matching(conn, family_id, pattern, flow_direction)
