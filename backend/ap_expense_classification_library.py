"""TXT-derived AP receipt expense classification library.

This module classifies item descriptions using approved PostgreSQL learning
records first, then deterministic keyword rules. It does not assign or approve
GL accounts unless an approved category-to-GL mapping exists.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any


def _normalize(value: str) -> str:
    value = str(value or "").casefold()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def extract_simple_retail_receipt_items(text: str) -> list[dict[str, Any]]:
    """Fallback item-row parser for supermarket TXT layouts: description / qty / amount.

    This is deliberately isolated in the new classification library. It does
    not modify or replace the existing OCR or document extraction pipeline.
    Per-line VAT is left blank when the TXT only contains invoice-level VAT.
    """
    rows: list[dict[str, Any]] = []
    excluded = re.compile(
        r"\b(invoice|tax invoice|trn|tel\.?|fax|date|time|items?\s*[-:]|"
        r"bill amount|subtotal|sub total|total|vat|cash|visa|mastercard|"
        r"master card|credit|debit|change|amount to return|thank|refund|"
        r"cashier|inv#|t#)\b",
        re.IGNORECASE,
    )
    pattern = re.compile(
        r"^\s*(?P<description>.+?)\s+(?P<quantity>\d+(?:\.\d{1,4})?)"
        r"\s+(?P<amount>\d[\d,]*\.\d{2})\s*$"
    )
    for line in str(text or "").splitlines():
        raw = line.strip()
        if not raw or "%" in raw or excluded.search(raw):
            continue
        match = pattern.match(raw)
        if not match:
            continue
        description = re.sub(r"\s+", " ", match.group("description")).strip(" -:")
        if len(description) < 2:
            continue
        try:
            quantity = float(match.group("quantity"))
            amount = float(match.group("amount").replace(",", ""))
        except ValueError:
            continue
        if quantity <= 0 or amount < 0:
            continue
        rows.append({
            "line_number": len(rows) + 1,
            "description": description,
            "quantity": quantity,
            "unit_price_incl_vat": round(amount / quantity, 4),
            "unit_price_excl_vat": None,
            "line_net_amount": None,
            "vat_rate_percent": None,
            "vat_amount": None,
            "line_total_incl_vat": amount,
            "raw_line": raw,
            "vat_detail_status": "INVOICE_LEVEL_ONLY_REVIEW_REQUIRED",
        })
    return rows


def apply_single_rate_vat_summary(text: str, items: list[dict[str, Any]]) -> bool:
    """Allocate invoice-level VAT to item rows only when the TXT proves one rate.

    Requires exactly one VAT summary row, item gross totals matching the summary
    gross, and calculated line net/VAT totals reconciling to the printed summary.
    No VAT rate is guessed when those checks fail.
    """
    if not items:
        return False
    if any(item.get("vat_rate_percent") not in (None, "") or
           item.get("vat_amount") not in (None, "") or
           item.get("line_net_amount") not in (None, "") for item in items):
        return False

    summary_rows = []
    pattern = re.compile(
        r"^\s*(\d+(?:\.\d+)?)\s*%\s+([\d,]+\.\d{2})\s+"
        r"([\d,]+\.\d{2})\s+([\d,]+\.\d{2})\s*$"
    )
    for line in str(text or "").splitlines():
        match = pattern.match(line.strip())
        if match:
            try:
                summary_rows.append(tuple(
                    Decimal(value.replace(",", "")) for value in match.groups()
                ))
            except InvalidOperation:
                return False
    if len(summary_rows) != 1:
        return False

    rate, summary_net, summary_vat, summary_gross = summary_rows[0]
    cent = Decimal("0.01")
    if rate < 0 or summary_net + summary_vat != summary_gross:
        return False

    gross_values = []
    for item in items:
        try:
            gross_values.append(Decimal(str(item.get("line_total_incl_vat"))).quantize(cent))
        except (InvalidOperation, TypeError, ValueError):
            return False
    if sum(gross_values, Decimal("0.00")) != summary_gross:
        return False

    divisor = Decimal("1") + (rate / Decimal("100"))
    calculated = []
    for gross in gross_values:
        net = (gross / divisor).quantize(cent, rounding=ROUND_HALF_UP)
        vat = gross - net
        calculated.append((net, vat))
    total_net = sum((x[0] for x in calculated), Decimal("0.00"))
    total_vat = sum((x[1] for x in calculated), Decimal("0.00"))
    if abs(total_net - summary_net) > cent or abs(total_vat - summary_vat) > cent:
        return False

    for item, (net, vat) in zip(items, calculated):
        item["line_net_amount"] = float(net)
        item["vat_rate_percent"] = float(rate)
        item["vat_amount"] = float(vat)
        quantity = Decimal(str(item.get("quantity") or "1"))
        if quantity > 0:
            item["unit_price_excl_vat"] = float(
                (net / quantity).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            )
        item["vat_detail_status"] = "ALLOCATED_FROM_SINGLE_RATE_TXT_SUMMARY"
    return True


def resolve_category_gl_mapping(
    conn,
    expense_category_id: str,
    expense_category: str,
    classification_status: str = "AUTO_CLASSIFIED",
) -> dict[str, Any]:
    """Return only an already-approved active EXPENSE mapping for a category.

    This compatibility entry point is imported by ap_review.py. It does not
    create or approve GL accounts or category mappings.
    """
    result = {
        "gl_code": None,
        "gl_description": None,
        "gl_approval_status": "NOT_PROPOSED",
        "gl_mapping_auto_approved": False,
    }
    if not expense_category_id:
        return result
    mapped = _with_gl_mapping(conn, {
        "expense_category_id": str(expense_category_id),
        "expense_category": str(expense_category or ""),
    }, classification_status)
    result["gl_code"] = mapped.get("gl_code")
    result["gl_description"] = mapped.get("gl_description")
    result["gl_approval_status"] = mapped.get("gl_approval_status", "NOT_PROPOSED")
    return result


def classify_expense_item(conn, description: str) -> dict[str, Any]:
    """Return a category suggestion for one TXT-extracted receipt line."""
    original = str(description or "").strip()
    normalized = _normalize(original)
    if not normalized:
        raise ValueError("Cannot classify an empty receipt item description.")

    policy_result = _food_supplies_policy_result(conn, original)
    if policy_result:
        return policy_result

    # Approved reviewer corrections take precedence for all other items.
    learned = conn.execute(
        """SELECT c.expense_category_id, c.category_name,
                  100.00::numeric AS confidence,
                  'APPROVED_LEARNING'::text AS source,
                  l.normalized_description AS matched_rule
           FROM public.AP_EXPENSE_CLASSIFICATION_LEARNING l
           JOIN public.AP_EXPENSE_CATEGORY_MASTER c
             ON c.expense_category_id=l.expense_category_id
           WHERE l.normalized_description=%s AND l.is_active=TRUE
             AND c.is_active=TRUE
           LIMIT 1""",
        (normalized,),
    ).fetchone()
    if learned:
        learned_result = dict(learned)
        learned_result["expense_category_id"] = str(learned_result["expense_category_id"])
        learned_result["confidence"] = float(learned_result["confidence"])
        return _with_gl_mapping(conn, learned_result, "AUTO_CLASSIFIED")

    rules = conn.execute(
        """SELECT r.rule_id, r.keyword, r.confidence, r.priority,
                  c.expense_category_id, c.category_name
           FROM public.AP_EXPENSE_CLASSIFICATION_RULES r
           JOIN public.AP_EXPENSE_CATEGORY_MASTER c
             ON c.expense_category_id=r.expense_category_id
           WHERE r.is_active=TRUE AND c.is_active=TRUE
           ORDER BY r.priority DESC, r.confidence DESC, length(r.keyword) DESC""",
    ).fetchall()

    matches = []
    for rule in rules:
        keyword = _normalize(rule["keyword"])
        if not keyword:
            continue
        if re.search(r"(?<![a-z0-9])" + re.escape(keyword) + r"(?![a-z0-9])", normalized):
            matches.append(dict(rule))

    if matches:
        top_priority = max(int(x["priority"]) for x in matches)
        top = [x for x in matches if int(x["priority"]) == top_priority]
        categories = {str(x["expense_category_id"]) for x in top}
        if len(categories) == 1:
            selected = max(top, key=lambda x: (float(x["confidence"]), len(str(x["keyword"]))))
            result = {
                "expense_category_id": str(selected["expense_category_id"]),
                "expense_category": selected["category_name"],
                "confidence": float(selected["confidence"]),
                "source": "KEYWORD_RULE",
                "matched_rule": selected["keyword"],
            }
            return _with_gl_mapping(conn, result, "AUTO_CLASSIFIED")

        return _general_expense_result(
            conn,
            "AMBIGUOUS_RULES",
            ", ".join(sorted({str(x["keyword"]) for x in top})),
        )

    return _general_expense_result(conn, "UNMATCHED")


def _with_gl_mapping(conn, result: dict[str, Any], status: str) -> dict[str, Any]:
    """Attach an existing approved category-to-GL mapping, if one exists.

    This function only reads mappings. It never creates or approves a GL account
    or mapping, and never changes invoice approval or posting state.
    """
    result = dict(result)
    result["classification_status"] = status
    result["gl_code"] = None
    result["gl_description"] = None
    result["gl_approval_status"] = "NOT_PROPOSED"
    category_id = result.get("expense_category_id")
    if not category_id:
        return result
    # A failed optional mapping lookup must not poison the caller's
    # PostgreSQL transaction. Use a savepoint so the original transaction can
    # continue and the approval layer can return its explicit missing-mapping
    # validation instead of the misleading "current transaction is aborted".
    conn.execute("SAVEPOINT ap_gl_mapping_lookup")
    try:
        mapped = conn.execute(
            """SELECT m.account_code, a.account_name
               FROM public.AP_EXPENSE_CATEGORY_GL_MAP m
               JOIN public.AP_GL_ACCOUNT_MASTER a
                 ON a.account_code=m.account_code
               WHERE m.expense_category_id=%s
                 AND m.is_active=TRUE
                 AND m.approval_status='APPROVED'
                 AND a.is_active=TRUE
                 AND a.approval_status='APPROVED'
                 AND a.account_type='EXPENSE'
                 AND a.company_code=1
               ORDER BY m.category_gl_map_id
               LIMIT 1""",
            (str(category_id),),
        ).fetchone()
        conn.execute("RELEASE SAVEPOINT ap_gl_mapping_lookup")
    except Exception:
        conn.execute("ROLLBACK TO SAVEPOINT ap_gl_mapping_lookup")
        conn.execute("RELEASE SAVEPOINT ap_gl_mapping_lookup")
        mapped = None
    if mapped:
        result["gl_code"] = mapped["account_code"]
        result["gl_description"] = mapped["account_name"]
        result["gl_approval_status"] = "APPROVED"
    return result


def _general_expense_category(conn):
    """Return an active General Expense category, creating/reactivating it if needed.

    This is a category-master fallback only. It does not create, select, or
    approve a GL account or category-to-GL mapping.
    """
    category = conn.execute(
        """SELECT expense_category_id, category_name
           FROM public.AP_EXPENSE_CATEGORY_MASTER
           WHERE lower(trim(category_name))='general expense' AND is_active=TRUE
           ORDER BY expense_category_id
           LIMIT 1"""
    ).fetchone()
    if category:
        return category

    # General Expense is the explicitly configured fallback for generic or
    # unclassifiable invoice descriptions. Restore the master category if it
    # was previously deactivated, or create it if it is absent.
    return conn.execute(
        """INSERT INTO public.AP_EXPENSE_CATEGORY_MASTER
             (category_name, category_description, is_active)
           VALUES ('General Expense',
                   'Fallback category for generic, unmatched, or ambiguous AP invoice items; requires review',
                   TRUE)
           ON CONFLICT (category_name) DO UPDATE
             SET is_active=TRUE
           RETURNING expense_category_id, category_name"""
    ).fetchone()


def _general_expense_result(conn, source: str, matched_rule: str | None = None) -> dict[str, Any]:
    """Build a review-required General Expense fallback with a real category ID."""
    category = _general_expense_category(conn)
    return _with_gl_mapping(conn, {
        "expense_category_id": str(category["expense_category_id"]) if category else None,
        "expense_category": str(category["category_name"]) if category else "General Expense",
        "confidence": 0.0,
        "source": source,
        "matched_rule": matched_rule,
    }, "NEEDS_REVIEW")


def _ollama_batch_classify(descriptions: list[str], allowed_categories: list[str]) -> dict[int, dict[str, Any]]:
    """Classify unknown invoice lines in one local Ollama request.

    Returns only validated category suggestions. This function never assigns a
    GL account and never changes approval/posting state.
    """
    import json
    import os
    import urllib.error
    import urllib.request

    base = (os.getenv("VRYX_LLM_BASE_URL") or "http://localhost:11434").strip().rstrip("/")
    model = (os.getenv("VRYX_LLM_MODEL") or "qwen3-vl:2b").strip()
    if not base.lower().startswith(("http://localhost", "http://127.0.0.1")):
        raise RuntimeError("Expense classification requires the configured local Ollama endpoint.")
    if not model:
        raise RuntimeError("VRYX_LLM_MODEL is empty.")

    system = (
        "You are an accounts-payable product and supplies classifier. Classify EVERY invoice line "
        "by the item's actual nature and normal business use, not by a guessed vendor identity. "
        "MANDATORY RULE: every identifiable fruit, fresh fruit, frozen fruit, or dried fruit is "
        "Food Supplies. This includes strawberries, berries, apples, bananas, citrus, grapes, "
        "mangoes, melons, tropical fruits and all other fruits. Never send an identifiable fruit "
        "to human review merely because its brand or package abbreviation is unfamiliar. "
        "MANDATORY RULE: all edible nuts, including walnuts, peanuts, cashews, almonds, "
        "pistachios, hazelnuts, pecans, macadamia nuts, Brazil nuts and mixed nuts, are "
        "Food Supplies. Never send an identifiable edible nut to human review merely "
        "because its brand or package abbreviation is unfamiliar. "
        "Distinguish Food Supplies (food, groceries, produce, spices, beverages), Kitchen Supplies "
        "(utensils, cookware, tableware, food containers), Janitorial Supplies (cleaning chemicals, "
        "detergents, mops, sanitation), Hardware Supplies (tools, fasteners, electrical/plumbing "
        "hardware), Office Supplies, Personal Care, Pet Supplies, Maintenance Supplies, Packaging "
        "Supplies, Safety Supplies, and other available categories. Use ONLY an exact category from "
        "the allowed list. If the description is genuinely ambiguous or insufficient, set needs_review "
        "true; do not invent product facts. Return ONLY JSON: {\"items\":[{\"line_number\":1,"
        "\"category\":\"exact allowed category\",\"confidence\":0-100,\"needs_review\":false,"
        "\"reason\":\"short evidence-based reason\"}]}. Return exactly one result for each input line."
    )
    payload = {
        "model": model, "stream": False, "format": "json", "think": False,
        "options": {"temperature": 0.0},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps({
                "allowed_categories": allowed_categories,
                "invoice_items": [{"line_number": i + 1, "description": d}
                                   for i, d in enumerate(descriptions)],
            }, ensure_ascii=False)},
        ],
    }
    request = urllib.request.Request(
        base + "/api/chat", data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            body = json.loads(response.read().decode("utf-8"))
        content = (body.get("message") or {}).get("content", "")
        content = re.sub(r"<think>.*?</think>", "", str(content), flags=re.I | re.S).strip()
        content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.I).strip()
        start, end = content.find("{"), content.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("Local LLM did not return JSON.")
        parsed = json.loads(content[start:end + 1])
        raw_items = parsed.get("items") if isinstance(parsed, dict) else None
        if not isinstance(raw_items, list):
            raise ValueError("Local LLM response has no items array.")
    except (urllib.error.URLError, TimeoutError, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"Local LLM batch classification unavailable: {type(exc).__name__}: {exc}") from exc

    allowed = set(allowed_categories)
    results: dict[int, dict[str, Any]] = {}
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        try:
            line_no = int(entry.get("line_number"))
            confidence = float(entry.get("confidence", 0))
        except (TypeError, ValueError):
            continue
        category = str(entry.get("category") or "").strip()
        if line_no < 1 or line_no > len(descriptions) or category not in allowed:
            continue
        if not 0 <= confidence <= 100:
            continue
        needs_review = bool(entry.get("needs_review", False)) or confidence < 85
        results[line_no] = {
            "category": category,
            "confidence": confidence,
            "needs_review": needs_review,
            "reason": str(entry.get("reason") or "")[:500],
        }
    return results


_FRUIT_TERMS = (
    "apple", "apples", "apricot", "apricots", "avocado", "avocados",
    "banana", "bananas", "berry", "berries", "blackberry", "blackberries",
    "blueberry", "blueberries", "cherry", "cherries", "coconut", "coconuts",
    "cranberry", "cranberries", "date fruit", "dates", "dragon fruit",
    "fig", "figs", "grape", "grapes", "grapefruit", "guava", "guavas",
    "jackfruit", "kiwi", "kiwis", "lemon", "lemons", "lime", "limes",
    "lychee", "lychees", "mango", "mangoes", "mangos", "melon", "melons",
    "cantaloupe", "honeydew", "watermelon", "watermelons", "nectarine",
    "nectarines", "orange", "oranges", "papaya", "papayas", "passion fruit",
    "peach", "peaches", "pear", "pears", "pineapple", "pineapples",
    "plum", "plums", "pomegranate", "pomegranates", "raspberry",
    "raspberries", "strawberry", "strawberries", "tangerine", "tangerines",
    "mandarin", "mandarins", "persimmon", "persimmons", "durian",
    "rambutan", "mangosteen", "soursop", "custard apple", "longan",
    "pomelo", "pomelos", "star fruit", "fruit", "fruits",
)


def _is_fruit_item(description: str) -> bool:
    normalized = _normalize(description)
    if not normalized:
        return False
    return any(
        re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", normalized)
        for term in _FRUIT_TERMS
    )


_NUT_TERMS = (
    "nut", "nuts", "walnut", "walnuts", "peanut", "peanuts",
    "groundnut", "groundnuts", "cashew", "cashews", "cashew nut",
    "cashew nuts", "almond", "almonds", "pistachio", "pistachios",
    "hazelnut", "hazelnuts", "pecan", "pecans", "macadamia",
    "macadamias", "brazil nut", "brazil nuts", "mixed nuts",
    "pine nut", "pine nuts", "chestnut", "chestnuts",
)


def _is_nut_item(description: str) -> bool:
    normalized = _normalize(description)
    if not normalized:
        return False
    return any(
        re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", normalized)
        for term in _NUT_TERMS
    )


def _food_supplies_policy_result(conn, description: str) -> dict[str, Any] | None:
    """Apply mandatory fruit/nut Food Supplies policy before model or learning."""
    if not (_is_fruit_item(description) or _is_nut_item(description)):
        return None
    category = conn.execute(
        "SELECT expense_category_id, category_name FROM public.AP_EXPENSE_CATEGORY_MASTER "
        "WHERE category_name='Food Supplies' AND is_active=TRUE LIMIT 1"
    ).fetchone()
    if not category:
        return None
    reason = "Fruit items are classified as Food Supplies" if _is_fruit_item(description) else "Edible nuts are classified as Food Supplies"
    return _with_gl_mapping(conn, {
        "expense_category_id": str(category["expense_category_id"]),
        "expense_category": "Food Supplies", "confidence": 100.0,
        "source": "FOOD_SUPPLIES_PRODUCE_POLICY", "matched_rule": reason,
    }, "AUTO_CLASSIFIED")


def classify_expense_items_batch(conn, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Classify all invoice lines together, preserving exact approved learning.

    Exact approved learning has priority. Remaining lines are sent to one local
    LLM request. If the LLM is unavailable or returns an invalid result, the
    pre-existing deterministic classifier remains the safe fallback.
    """
    if not items:
        return []
    categories = conn.execute(
        "SELECT expense_category_id, category_name FROM public.AP_EXPENSE_CATEGORY_MASTER "
        "WHERE is_active=TRUE ORDER BY category_name"
    ).fetchall()
    category_by_name = {str(row["category_name"]): row for row in categories}
    descriptions = [str(item.get("description") or "").strip() for item in items]
    output: list[dict[str, Any] | None] = [None] * len(items)
    llm_positions: list[int] = []
    food_category = category_by_name.get("Food Supplies")

    for idx, description in enumerate(descriptions):
        normalized = _normalize(description)
        if not normalized:
            output[idx] = _general_expense_result(conn, "EMPTY_DESCRIPTION")
            continue

        # Generic invoice labels such as "Products / Services" do not identify
        # a product. Route them directly to the active General Expense category.
        if normalized in {"products services", "product services", "products service", "product service"}:
            output[idx] = _general_expense_result(
                conn, "GENERIC_INVOICE_DESCRIPTION", description
            )
            continue
        if food_category and (_is_fruit_item(description) or _is_nut_item(description)):
            reason = ("Fruit items are classified as Food Supplies" if _is_fruit_item(description)
                      else "Edible nuts are classified as Food Supplies")
            output[idx] = _with_gl_mapping(conn, {
                "expense_category_id": str(food_category["expense_category_id"]),
                "expense_category": "Food Supplies", "confidence": 100.0,
                "source": "FOOD_SUPPLIES_PRODUCE_POLICY", "matched_rule": reason,
            }, "AUTO_CLASSIFIED")
            continue

        learned = conn.execute(
            """SELECT c.expense_category_id,c.category_name
               FROM public.AP_EXPENSE_CLASSIFICATION_LEARNING l
               JOIN public.AP_EXPENSE_CATEGORY_MASTER c
                 ON c.expense_category_id=l.expense_category_id
               WHERE l.normalized_description=%s AND l.is_active=TRUE AND c.is_active=TRUE
               LIMIT 1""", (normalized,)
        ).fetchone()
        if learned:
            output[idx] = _with_gl_mapping(conn, {
                "expense_category_id": str(learned["expense_category_id"]),
                "expense_category": learned["category_name"], "confidence": 100.0,
                "source": "APPROVED_LEARNING", "matched_rule": normalized,
            }, "AUTO_CLASSIFIED")
        else:
            llm_positions.append(idx)

    if llm_positions:
        allowed_names = list(category_by_name)
        try:
            llm_results = _ollama_batch_classify(
                [descriptions[i] for i in llm_positions], allowed_names
            )
        except Exception:
            llm_results = {}
        for batch_line, original_idx in enumerate(llm_positions, 1):
            suggestion = llm_results.get(batch_line)
            if suggestion:
                category = category_by_name[suggestion["category"]]
                result = {
                    "expense_category_id": str(category["expense_category_id"]),
                    "expense_category": suggestion["category"],
                    "confidence": suggestion["confidence"],
                    "source": "LOCAL_OLLAMA_LLM_BATCH",
                    "matched_rule": suggestion["reason"] or "Semantic product classification",
                }
                status = "NEEDS_REVIEW" if suggestion["needs_review"] else "AUTO_CLASSIFIED"
                output[original_idx] = _with_gl_mapping(conn, result, status)
            else:
                output[original_idx] = classify_expense_item(conn, descriptions[original_idx])

    finalized = []
    for idx, item in enumerate(output):
        result = dict(item or {})
        if not result.get("expense_category_id"):
            result = _general_expense_result(
                conn, "GENERAL_EXPENSE_FINAL_FALLBACK", descriptions[idx] or None
            )
        finalized.append(result)
    return finalized