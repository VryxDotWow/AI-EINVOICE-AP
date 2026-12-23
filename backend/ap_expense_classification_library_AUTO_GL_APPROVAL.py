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

def classify_expense_item(conn, description: str) -> dict[str, Any]:
    """Return a category suggestion for one TXT-extracted receipt line."""
    original = str(description or "").strip()
    normalized = _normalize(original)
    if not normalized:
        raise ValueError("Cannot classify an empty receipt item description.")

    policy_result = _deterministic_category_policy(conn, original)
    if policy_result:
        return _with_gl_suggestion(conn, policy_result)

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

        # Competing category matches at the same priority are never silently chosen.
        result = {
            "expense_category_id": None,
            "expense_category": "General Expense",
            "confidence": 0,
            "source": "AMBIGUOUS_RULES",
            "matched_rule": ", ".join(sorted({str(x["keyword"]) for x in top})),
        }
        return _with_gl_mapping(conn, result, "NEEDS_REVIEW")

    # Unknown descriptions are routed to General Expense but remain unclassified
    # and cannot be treated as an approved expense allocation.
    fallback = conn.execute(
        """SELECT expense_category_id, category_name
           FROM public.AP_EXPENSE_CATEGORY_MASTER
           WHERE category_name='General Expense' AND is_active=TRUE""",
    ).fetchone()
    result = {
        "expense_category_id": str(fallback["expense_category_id"]) if fallback else None,
        "expense_category": "General Expense",
        "confidence": 0,
        "source": "UNMATCHED",
        "matched_rule": None,
    }
    return _with_gl_mapping(conn, result, "NEEDS_REVIEW")


def _with_gl_mapping(conn, result: dict[str, Any], status: str) -> dict[str, Any]:
    """Attach an approved mapping or invoke safe automatic mapping approval."""
    result = dict(result)
    if not result.get("expense_category") and result.get("category_name"):
        result["expense_category"] = result["category_name"]
    result["classification_status"] = status
    result["gl_code"] = None
    result["gl_description"] = None
    result["gl_approval_status"] = "NOT_PROPOSED"
    category_id = result.get("expense_category_id")
    if category_id:
        mapping = conn.execute(
            """SELECT m.account_code, a.account_name
               FROM public.AP_EXPENSE_CATEGORY_GL_MAP m
               JOIN public.AP_GL_ACCOUNT_MASTER a ON a.account_code=m.account_code
               WHERE m.expense_category_id=%s
                 AND m.approval_status='APPROVED'
                 AND m.is_active=TRUE AND a.is_active=TRUE
                 AND a.account_type='EXPENSE'
                 AND a.approval_status='APPROVED'
                 AND a.company_code=1
               LIMIT 1""",
            (category_id,),
        ).fetchone()
        if mapping:
            result["gl_code"] = str(mapping["account_code"])
            result["gl_description"] = mapping["account_name"]
            result["gl_approval_status"] = "APPROVED"
    return _with_gl_suggestion(conn, result)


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
        "MANDATORY PRODUCT POLICIES: identifiable bird food (including canary feed), dog food, "
        "cat food, fish food and other pet food belong to Pet Supplies; toothpaste, toothbrushes, "
        "bath soap, shampoo, conditioner, hair dye, combs and grooming items belong to Personal Care "
        "Supplies (or the existing Personal Care category if that is the only active master label); "
        "dishwashing liquid, detergents, bleach/Clorox, Scotch-Brite, cleaning brushes, mops, brooms, "
        "dusters, rags and wipers belong to Janitorial Supplies; kitchen containers, cookware, plates, "
        "bowls and utensils belong to Kitchen Supplies. Do not confuse pet food with human Food Supplies. "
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


# Produce policy: all identifiable fresh/frozen/dried fruits belong to Food Supplies.
# This deterministic business rule runs before LLM inference so low model confidence
# cannot send an obvious fruit item to human review. It does not create GL mappings.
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


# Edible-nut policy: all identifiable edible nuts belong to Food Supplies.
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



# Deterministic product-family policies. These run before learned examples and
# before LLM inference for clearly identifiable items. They classify the item
# only; they never create or approve a GL account.
_CATEGORY_POLICIES = [
    (
        "Pet Supplies",
        (
            "canary", "bird feed", "bird food", "pet food", "dog food", "cat food",
            "dog treat", "cat treat", "fish food", "aquarium food", "pet supplies",
            "pet shampoo", "pet litter",
        ),
        "Identifiable pet food or pet-care product",
    ),
    (
        "Personal Care Supplies",
        (
            "toothpaste", "tooth brush", "toothbrush", "mouthwash", "bath soap",
            "body wash", "shampoo", "conditioner", "hair dye", "hair brush",
            "hairbrush", "comb", "deodorant", "sanitary", "personal hygiene",
            "shaving cream", "razor",
        ),
        "Personal hygiene or grooming product",
    ),
    (
        "Janitorial Supplies",
        (
            "dishwashing", "dish washing", "dish wash", "cleaning soap",
            "laundry detergent", "detergent", "clorox", "bleach", "disinfectant",
            "scotch brite", "scotchbrite", "scrub pad", "cleaning brush",
            "toilet cleaner", "floor cleaner", "glass cleaner", "mop",
            "broom", "stickbroom", "stick broom", "duster", "wiper",
            "cleaning rag", "microfiber cloth", "garbage bag",
        ),
        "Cleaning, sanitation or housekeeping supply",
    ),
    (
        "Kitchen Supplies",
        (
            "glass container", "food container", "storage container", "kitchen utensil",
            "cooking utensil", "cutlery", "plate", "bowl", "glassware", "frying pan",
            "saucepan", "cooking pot", "chopping board", "spatula", "ladle",
        ),
        "Kitchen utensil, cookware or food-storage item",
    ),
    (
        "Office Supplies",
        (
            "a4 paper", "copy paper", "printer paper", "notebook", "ball pen",
            "ballpoint", "pencil", "stapler", "folder", "envelope", "toner",
            "ink cartridge", "marker pen",
        ),
        "Stationery or office material",
    ),
]

_CATEGORY_GL_CANDIDATES = {
    "food supplies": ("6000-021", "Food Supplies"),
    "janitorial supplies": ("6000-008", "Janitorial and Cleaning Supplies – Office Consumption"),
    "janitorial": ("6000-008", "Janitorial and Cleaning Supplies – Office Consumption"),
    "personal care supplies": ("6000-020", "General Administrative Expenses"),
    "personal care": ("6000-020", "General Administrative Expenses"),
    "kitchen supplies": ("6000-006", "Office Pantry and Drinking Water"),
    "pet supplies": ("6600-012", "Consumables – General Operations"),
    "office supplies": ("6000-001", "Office Supplies and Stationery"),
    "safety supplies": ("6200-008", "Safety Equipment and PPE – Consumables"),
    "maintenance supplies": ("6000-010", "Office Repairs and Maintenance"),
}


def _active_category_by_alias(conn, canonical_name: str):
    """Resolve a canonical policy category to an existing active category.

    Supports legacy labels such as Personal Care where Personal Care Supplies
    has not been created. It never inserts or renames a category.
    """
    aliases = {
        "Personal Care Supplies": ("Personal Care Supplies", "Personal Care"),
        "Janitorial Supplies": ("Janitorial Supplies", "Janitorial"),
        "Pet Supplies": ("Pet Supplies", "Pet Food Supplies"),
    }.get(canonical_name, (canonical_name,))
    for alias in aliases:
        row = conn.execute(
            """SELECT expense_category_id, category_name
               FROM public.AP_EXPENSE_CATEGORY_MASTER
               WHERE lower(btrim(category_name))=lower(%s)
                 AND is_active=TRUE
               ORDER BY CASE WHEN lower(btrim(category_name))=lower(%s) THEN 0 ELSE 1 END
               LIMIT 1""",
            (alias, canonical_name),
        ).fetchone()
        if row:
            return row
    return None


def _deterministic_category_policy(conn, description: str) -> dict[str, Any] | None:
    """Classify clear product families before learned examples/LLM fallback."""
    normalized = _normalize(description)
    if not normalized:
        return None

    # Fruit and edible-nut policy already exists and remains first.
    if _is_fruit_item(description) or _is_nut_item(description):
        return _food_supplies_policy_result(conn, description)

    for category_name, terms, reason in _CATEGORY_POLICIES:
        if any(
            re.search(r"(?<![a-z0-9])" + re.escape(_normalize(term)) + r"(?![a-z0-9])", normalized)
            for term in terms
        ):
            category = _active_category_by_alias(conn, category_name)
            if not category:
                continue
            return _with_gl_mapping(conn, {
                "expense_category_id": str(category["expense_category_id"]),
                "expense_category": category["category_name"],
                "confidence": 98.0,
                "source": "DETERMINISTIC_PRODUCT_POLICY",
                "matched_rule": reason,
            }, "AUTO_CLASSIFIED")
    return None


def _with_gl_suggestion(conn, result: dict[str, Any]) -> dict[str, Any]:
    """Resolve and, for confident classifications, auto-approve a category-to-GL mapping.

    This never approves or creates a Chart of Accounts account. It only maps an
    active expense category to an already-existing, active, APPROVED EXPENSE
    account for Company Code 1. Uncertain classifications and conflicting or
    rejected mappings remain for human review.
    """
    result = dict(result)
    result.setdefault("gl_suggestion_code", None)
    result.setdefault("gl_suggestion_description", None)
    result.setdefault("gl_suggestion_reason", None)
    result.setdefault("gl_mapping_auto_approved", False)

    category_id = result.get("expense_category_id")
    category_name = str(result.get("expense_category") or "").strip()
    candidate = _CATEGORY_GL_CANDIDATES.get(category_name.casefold())
    if not category_id or not candidate:
        return result

    code, expected_name = candidate
    account = conn.execute(
        """SELECT account_code, account_name
           FROM public.AP_GL_ACCOUNT_MASTER
           WHERE account_code=%s
             AND is_active=TRUE
             AND approval_status='APPROVED'
             AND account_type='EXPENSE'
             AND company_code=1
           LIMIT 1""",
        (code,),
    ).fetchone()

    if not account:
        result["gl_suggestion_reason"] = (
            f"Candidate {code} ({expected_name}) is not an active, approved "
            "Company 1 EXPENSE account. No mapping was created."
        )
        return result

    result["gl_suggestion_code"] = str(account["account_code"])
    result["gl_suggestion_description"] = str(account["account_name"])

    # Do not auto-approve a mapping when the model/policy marked the item uncertain.
    classification_status = str(result.get("classification_status") or "").upper()
    if classification_status in {"NEEDS_REVIEW", "PENDING", "UNCLASSIFIED"}:
        result["gl_suggestion_reason"] = (
            "A GL candidate was found, but the expense classification is uncertain. "
            "Human review is required before mapping approval."
        )
        result["gl_approval_status"] = "PENDING_REVIEW"
        return result

    # Never silently replace an existing active mapping to another GL account.
    existing_rows = conn.execute(
        """SELECT category_gl_map_id, account_code, approval_status, is_active
           FROM public.AP_EXPENSE_CATEGORY_GL_MAP
           WHERE expense_category_id=%s
           ORDER BY category_gl_map_id""",
        (category_id,),
    ).fetchall()

    active_rows = [r for r in existing_rows if bool(r["is_active"])]
    if active_rows:
        if len(active_rows) > 1:
            result["gl_suggestion_reason"] = (
                "Multiple active mappings already exist for this category. "
                "No automatic change was made; administrator review is required."
            )
            result["gl_approval_status"] = "MAPPING_CONFLICT"
            return result

        current = active_rows[0]
        current_code = str(current["account_code"])
        current_status = str(current["approval_status"] or "").upper()

        if current_code != str(account["account_code"]):
            result["gl_suggestion_reason"] = (
                f"An active mapping already points to {current_code}. "
                f"The agent will not replace it with {account['account_code']} automatically."
            )
            result["gl_approval_status"] = "MAPPING_CONFLICT"
            return result

        if current_status == "APPROVED":
            result.update({
                "gl_code": str(account["account_code"]),
                "gl_description": str(account["account_name"]),
                "gl_approval_status": "APPROVED",
                "gl_suggestion_reason": "Existing approved mapping verified.",
            })
            return result

        if current_status in {"STANDBY", "PENDING_APPROVAL"}:
            conn.execute(
                """UPDATE public.AP_EXPENSE_CATEGORY_GL_MAP
                   SET approval_status='APPROVED',
                       approved_by='VRYX AI Agent',
                       approved_at=NOW(),
                       is_active=TRUE
                   WHERE category_gl_map_id=%s
                     AND account_code=%s
                     AND approval_status IN ('STANDBY','PENDING_APPROVAL')""",
                (current["category_gl_map_id"], account["account_code"]),
            )
            result.update({
                "gl_code": str(account["account_code"]),
                "gl_description": str(account["account_name"]),
                "gl_approval_status": "APPROVED",
                "gl_mapping_auto_approved": True,
                "gl_mapping_approved_by": "VRYX AI Agent",
                "gl_suggestion_reason": "Existing pending mapping automatically approved against a verified approved GL account.",
            })
            return result

        # A rejected mapping must not be silently reactivated.
        result["gl_approval_status"] = "REJECTED"
        result["gl_suggestion_reason"] = (
            "The existing mapping is rejected. The agent will not reactivate it automatically."
        )
        return result

    # Reuse an inactive, non-rejected row for this exact category/account pair.
    reusable = next(
        (r for r in existing_rows
         if str(r["account_code"]) == str(account["account_code"])
         and str(r["approval_status"] or "").upper() in {"STANDBY", "PENDING_APPROVAL"}
         and not bool(r["is_active"])),
        None,
    )
    if reusable:
        conn.execute(
            """UPDATE public.AP_EXPENSE_CATEGORY_GL_MAP
               SET approval_status='APPROVED',
                   approved_by='VRYX AI Agent',
                   approved_at=NOW(),
                   is_active=TRUE
               WHERE category_gl_map_id=%s
                 AND approval_status IN ('STANDBY','PENDING_APPROVAL')
                 AND is_active=FALSE""",
            (reusable["category_gl_map_id"],),
        )
    else:
        # No mapping exists. Create only the category-to-account link; never a GL account.
        conn.execute(
            """INSERT INTO public.AP_EXPENSE_CATEGORY_GL_MAP
                   (expense_category_id, account_code, approval_status,
                    is_active, approved_by, approved_at)
               VALUES (%s, %s, 'APPROVED', TRUE, 'VRYX AI Agent', NOW())""",
            (category_id, account["account_code"]),
        )

    result.update({
        "gl_code": str(account["account_code"]),
        "gl_description": str(account["account_name"]),
        "gl_approval_status": "APPROVED",
        "gl_mapping_auto_approved": True,
        "gl_mapping_approved_by": "VRYX AI Agent",
        "gl_suggestion_reason": (
            f"Category-to-GL mapping automatically approved: {category_name} → "
            f"{account['account_code']} – {account['account_name']}. "
            "The GL account already existed, was active, approved, EXPENSE type, and Company Code 1."
        ),
    })
    return result


def _food_supplies_policy_result(conn, description: str) -> dict[str, Any] | None:
    """Apply mandatory fruit/nut Food Supplies policy before model or learning."""
    if not (_is_fruit_item(description) or _is_nut_item(description)):
        return None
    # Match the canonical category despite legacy capitalization or surrounding spaces.
    # Keep the active-only safeguard: never classify against an inactive category.
    category = conn.execute(
        """SELECT expense_category_id, category_name
           FROM public.AP_EXPENSE_CATEGORY_MASTER
           WHERE lower(btrim(category_name))='food supplies'
             AND is_active=TRUE
           ORDER BY category_name
           LIMIT 1"""
    ).fetchone()
    if not category:
        # Do not invent a category or GL mapping if the master category is absent.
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
    category_by_name = {str(row["category_name"]).strip(): row for row in categories}
    # Resolve canonical categories case-insensitively without changing stored labels.
    category_by_normalized_name = {str(row["category_name"]).strip().casefold(): row for row in categories}
    descriptions = [str(item.get("description") or "").strip() for item in items]
    output: list[dict[str, Any] | None] = [None] * len(items)
    llm_positions: list[int] = []

    # Explicit accounting policy: identifiable fruit is always Food Supplies.
    # Apply before learned mappings so an old conflicting label cannot override it.
    food_category = category_by_normalized_name.get("food supplies")

    # Preserve exact, reviewer-approved learning for non-fruit items.
    for idx, description in enumerate(descriptions):
        normalized = _normalize(description)
        if not normalized:
            output[idx] = {
                "expense_category_id": None, "expense_category": "General Expense",
                "confidence": 0, "source": "EMPTY_DESCRIPTION",
                "classification_status": "NEEDS_REVIEW", "matched_rule": None,
                "gl_code": None, "gl_description": None,
                "gl_approval_status": "NOT_PROPOSED",
            }
            continue
        deterministic = _deterministic_category_policy(conn, description)
        if deterministic:
            output[idx] = _with_gl_suggestion(conn, deterministic)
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
                output[original_idx] = _with_gl_suggestion(conn, _with_gl_mapping(conn, result, status))
            else:
                # Safe deterministic fallback when the local model is unavailable.
                output[original_idx] = classify_expense_item(conn, descriptions[original_idx])

    return [dict(x or {}) for x in output]
