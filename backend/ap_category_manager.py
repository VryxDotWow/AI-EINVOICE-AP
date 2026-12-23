"""Autonomous AP expense-category management backed by the existing PostgreSQL master.

No schema migration is required for new category records. The manager only creates
category rows; it never creates COA accounts, GL mappings, or approves invoices.
"""
from __future__ import annotations
import re
from difflib import SequenceMatcher
from typing import Any


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold())).strip()


def _valid_name(value: str) -> str:
    name = re.sub(r"\s+", " ", str(value or "").strip())
    if not 3 <= len(name) <= 80:
        raise ValueError("AI category name must contain 3 to 80 characters.")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9 &()/\-]{2,79}", name):
        raise ValueError("AI proposed an invalid category label.")
    if _norm(name) in {"general expense", "other expenses", "miscellaneous", "unknown", "unclassified", "supplies", "expenses"}:
        raise ValueError("AI proposed a generic category that cannot be auto-created.")
    if len(_norm(name).split()) < 2:
        raise ValueError("A new category must have a meaningful multi-word name.")
    return name


def resolve_or_create_ai_category(conn, proposed_name: str, description: str = "", *,
                                  confidence: float = 0, needs_review: bool = True,
                                  evidence: str = "") -> dict[str, Any] | None:
    """Resolve a category or create a high-confidence, reusable new category.

    New category creation requires >=95% LLM confidence and no review flag.
    Near-duplicate labels are resolved to the existing category rather than inserted.
    """
    if needs_review or float(confidence or 0) < 95:
        return None
    name = _valid_name(proposed_name)
    desc = re.sub(r"\s+", " ", str(description or "").strip())[:500]
    if len(desc) < 12:
        return None

    rows = conn.execute(
        "SELECT expense_category_id, category_name FROM public.AP_EXPENSE_CATEGORY_MASTER WHERE is_active=TRUE ORDER BY category_name"
    ).fetchall()
    wanted = _norm(name)
    for row in rows:
        existing = str(row["category_name"] or "").strip()
        normalized = _norm(existing)
        if normalized == wanted:
            return {"expense_category_id": row["expense_category_id"], "category_name": existing, "created": False}
        # Avoid category duplication for small spelling/word-order variants.
        if SequenceMatcher(None, normalized, wanted).ratio() >= 0.92:
            return {"expense_category_id": row["expense_category_id"], "category_name": existing, "created": False}

    # The existing category master already supports category_name and description.
    # ON CONFLICT handles concurrent uploads creating the same category.
    inserted = conn.execute(
        """INSERT INTO public.AP_EXPENSE_CATEGORY_MASTER
             (category_name, category_description, is_active)
           VALUES (%s, %s, TRUE)
           ON CONFLICT (category_name) DO NOTHING
           RETURNING expense_category_id, category_name""",
        (name, desc),
    ).fetchone()
    if inserted:
        return {"expense_category_id": inserted["expense_category_id"], "category_name": inserted["category_name"], "created": True}

    # Case-sensitive unique constraints may still permit a differently-cased
    # duplicate from a concurrent writer; resolve it without creating another row.
    existing = conn.execute(
        """SELECT expense_category_id, category_name
           FROM public.AP_EXPENSE_CATEGORY_MASTER
           WHERE lower(btrim(category_name))=lower(btrim(%s)) AND is_active=TRUE
           ORDER BY category_name LIMIT 1""",
        (name,),
    ).fetchone()
    if existing:
        return {"expense_category_id": existing["expense_category_id"], "category_name": existing["category_name"], "created": False}
    return None
