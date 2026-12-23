from __future__ import annotations

"""Local-Ollama AP JV/JE draft creation. Drafts remain editable and PENDING REVIEW."""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
import os
import re
import urllib.request
import urllib.error
from typing import Any

from backend.ap_db import get_connection

CENT = Decimal("0.01")


class JVDraftError(ValueError):
    pass


def _money(value: Any) -> Decimal:
    try:
        return Decimal(str(value if value not in (None, "") else "0")).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise JVDraftError(f"Invalid invoice amount: {value!r}") from exc


def _json_from_model(content: str) -> dict:
    content = re.sub(r"<think>.*?</think>", "", str(content or ""), flags=re.I | re.S).strip()
    # Qwen may wrap the JSON in a Markdown fence or explanatory text.
    content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.I).strip()
    start, end = content.find("{"), content.rfind("}")
    if start < 0 or end <= start:
        raise JVDraftError("Ollama did not return a JSON account classification. No journal was created.")
    try:
        result = json.loads(content[start:end + 1])
    except json.JSONDecodeError as exc:
        raise JVDraftError(f"Ollama returned invalid JSON ({exc.msg}). No journal was created.") from exc
    if not isinstance(result, dict):
        raise JVDraftError("Ollama returned an invalid classification object.")
    return result


def _ollama_classify(invoice: dict, source_text: str, items: list[dict], expense_accounts: list[dict]) -> dict:
    base = (os.getenv("VRYX_LLM_BASE_URL") or "http://localhost:11434").strip().rstrip("/")
    model = (os.getenv("VRYX_LLM_MODEL") or "qwen3-vl:2b").strip()
    if not base.lower().startswith(("http://localhost", "http://127.0.0.1")):
        raise JVDraftError("POST TO JV is configured for local Ollama only. Set VRYX_LLM_BASE_URL to http://localhost:11434.")
    if not model:
        raise JVDraftError("VRYX_LLM_MODEL is empty. Set it to your installed Ollama model, qwen3-vl:2b.")

    evidence = {
        "invoice": {k: invoice.get(k) for k in (
            "invoice_number", "supplier_name", "supplier_trn", "invoice_date", "transaction_date",
            "currency", "subtotal", "vat_amount", "total_amount", "payment_method_text",
            "payment_category", "payment_status", "payment_evidence_text", "payment_provider",
            "card_network", "card_type", "report", "cashflow", "gl_description", "accounting_classification"
        )},
        "ocr_item_descriptions": [{k: x.get(k) for k in ("item_description", "description", "quantity", "unit_price", "vat_amount", "line_total")} for x in items],
        "ocr_text": (source_text or "")[:12000],
        "allowed_debit_expense_accounts": [{"account_code": a["account_code"], "account_name": a["account_name"]} for a in expense_accounts],
    }
    system = (
        "Classify ONLY the expense account for the debit side of an approved supplier invoice. "
        "Return ONLY JSON with keys debit_account_code, debit_description, needs_review, reason. "
        "Select debit_account_code ONLY from allowed_debit_expense_accounts. Never invent account codes. "
        "Use invoice OCR text and line descriptions to choose the closest valid expense account. "
        "Do not choose or return a credit account: the credit is determined by the application and will "
        "always be Cash on Hand for cash payments, or Cash in Bank for non-cash payments. "
        "Do not calculate or split amounts. The same invoice total is used for debit and credit. "
        "This creates a balanced JV/JE draft for review only; it does not post to the General Ledger."
    )
    payload = {
        "model": model,
        "stream": False,
        "format": "json",
        "think": False,
        "options": {"temperature": 0.1},
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": json.dumps(evidence, ensure_ascii=False, default=str)},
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
        return _json_from_model(content)
    except urllib.error.URLError as exc:
        raise JVDraftError(f"Cannot reach local Ollama at {base}. Start Ollama and confirm 'ollama list' works. Detail: {exc}") from exc
    except TimeoutError as exc:
        raise JVDraftError("Local Ollama timed out while classifying the invoice. No JV/JE was created.") from exc
    except JVDraftError:
        raise
    except Exception as exc:
        raise JVDraftError(f"Local Ollama classification failed: {type(exc).__name__}: {exc}") from exc


def _load_ocr_source(conn, invoice_id: str) -> tuple[list[dict], str, str | None]:
    """Load the original TXT-first OCR evidence linked to an approved invoice.

    The worker stores the authoritative Stage-1 text in
    AP_UPLOAD_INTAKE_QUEUE.extracted_text. It is NOT stored inside
    extraction_result. Older SEQ352 code only selected extraction_result,
    which caused a false "no OCR text" block even when TXT existed.
    """
    link = conn.execute(
        """SELECT event_details->>'intake_id' AS intake_id
           FROM public.AP_INVOICE_AUDIT_LOG
           WHERE invoice_id=%s AND event_type='INVOICE_APPROVED_AND_SAVED'
             AND COALESCE(event_details->>'intake_id','')<>''
           ORDER BY created_at DESC LIMIT 1""", (invoice_id,)
    ).fetchone()
    intake_id = (link or {}).get("intake_id")

    # Fallback for invoices approved before the audit-link field was written:
    # match the preserved source file's SHA-256 / storage path.
    if not intake_id:
        source = conn.execute(
            "SELECT file_sha256,local_storage_path FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s",
            (invoice_id,),
        ).fetchone() or {}
        if source.get("file_sha256"):
            fallback = conn.execute(
                """SELECT intake_id FROM public.AP_UPLOAD_INTAKE_QUEUE
                   WHERE file_sha256=%s ORDER BY updated_at DESC LIMIT 1""",
                (source["file_sha256"],),
            ).fetchone()
            intake_id = (fallback or {}).get("intake_id")
        if not intake_id and source.get("local_storage_path"):
            fallback = conn.execute(
                """SELECT intake_id FROM public.AP_UPLOAD_INTAKE_QUEUE
                   WHERE local_storage_path=%s ORDER BY updated_at DESC LIMIT 1""",
                (source["local_storage_path"],),
            ).fetchone()
            intake_id = (fallback or {}).get("intake_id")

    if not intake_id:
        # Legacy approved invoices may have had their audit rows cleaned.
        # Recover the preserved intake by immutable file hash first, then exact
        # storage path, then original filename. CLEARED queue rows are retained
        # by the application and remain valid OCR sources.
        source = conn.execute(
            "SELECT file_sha256,local_storage_path,original_filename FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s",
            (invoice_id,),
        ).fetchone() or {}
        if source.get("file_sha256"):
            match = conn.execute(
                "SELECT intake_id FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE file_sha256=%s ORDER BY updated_at DESC LIMIT 1",
                (source["file_sha256"],),
            ).fetchone()
            intake_id = (match or {}).get("intake_id")
        if not intake_id and source.get("local_storage_path"):
            match = conn.execute(
                "SELECT intake_id FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE local_storage_path=%s ORDER BY updated_at DESC LIMIT 1",
                (source["local_storage_path"],),
            ).fetchone()
            intake_id = (match or {}).get("intake_id")
        if not intake_id and source.get("original_filename"):
            match = conn.execute(
                "SELECT intake_id FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE original_filename=%s ORDER BY updated_at DESC LIMIT 1",
                (source["original_filename"],),
            ).fetchone()
            intake_id = (match or {}).get("intake_id")
    if not intake_id:
        return [], "", None

    intake = conn.execute(
        """SELECT extraction_result, extracted_text
           FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s""", (intake_id,)
    ).fetchone() or {}
    extraction = intake.get("extraction_result") or {}
    if not isinstance(extraction, dict):
        extraction = {}

    # This is the actual field populated by ap_worker.py during TXT Stage 1.
    text_parts = []
    saved_txt = intake.get("extracted_text")
    if isinstance(saved_txt, str) and saved_txt.strip():
        text_parts.append(saved_txt.strip())
    # Retain compatibility with any older extraction_result text layouts.
    for key in ("text", "raw_text", "full_text", "ocr_text", "extracted_text", "document_text"):
        value = extraction.get(key)
        if isinstance(value, str) and value.strip() and value.strip() not in text_parts:
            text_parts.append(value.strip())

    raw_items = extraction.get("items") or extraction.get("line_items") or extraction.get("invoice_items") or extraction.get("rows") or []
    items = []
    for row in raw_items if isinstance(raw_items, list) else []:
        if not isinstance(row, dict):
            continue
        desc = str(row.get("description") or row.get("item_description") or row.get("name") or "").strip()
        if desc:
            items.append({
                "invoice_item_id": None,
                "item_description": desc,
                "description": desc,
                "quantity": row.get("quantity"),
                "unit_price": row.get("unit_price_excl_vat") or row.get("unit_price"),
                "vat_amount": row.get("vat_amount"),
                "line_total": row.get("line_total_incl_vat") or row.get("line_total"),
            })
    return items, "\n".join(text_parts)[:12000], str(intake_id)


def create_jv_je_draft(invoice_id: str, actor: str) -> dict:
    actor = str(actor or "").strip() or "Local Administrator"
    with get_connection() as conn:
        invoice = conn.execute(
            """SELECT invoice_id,supplier_name,supplier_trn,invoice_number,invoice_date,transaction_date,
                      currency,exchange_rate,forex_rate,forex_rate_date,aed_equivalent,subtotal,vat_amount,total_amount,
                      payment_method_text,payment_category,payment_status,payment_evidence_text,payment_provider,
                      card_network,card_type,masked_card_number,report,cashflow,gl_description,accounting_classification,
                      approval_status,processing_status,is_posted,is_duplicate,company_code
               FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s FOR UPDATE""", (invoice_id,)
        ).fetchone()
        if not invoice:
            raise JVDraftError("Approved invoice was not found.")
        if str(invoice.get("approval_status") or "").upper() != "APPROVED" or str(invoice.get("processing_status") or "").upper() != "PROCESSED":
            raise JVDraftError("Only approved and processed invoices can create a JV draft.")
        if invoice.get("is_posted"):
            raise JVDraftError("This invoice is already finalized. Duplicate JV creation is prohibited.")
        if invoice.get("is_duplicate"):
            raise JVDraftError("Duplicate invoices cannot create a JV draft.")
        if int(invoice.get("company_code") or 0) != 1:
            raise JVDraftError(f"Invoice Company Code is {invoice.get('company_code')}; this first workflow requires Company Code 1.")

        existing = conn.execute(
            "SELECT journal_id,journal_number,journal_status FROM public.AP_JOURNAL_HEADERS WHERE invoice_id=%s", (invoice_id,)
        ).fetchone()
        if existing:
            raise JVDraftError(f"JV {existing['journal_number']} already exists with status {existing['journal_status']}; it was not duplicated.")

        items = conn.execute(
            """SELECT invoice_item_id,item_description,quantity,unit_price,vat_amount,line_total
               FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s ORDER BY created_at,invoice_item_id""", (invoice_id,)
        ).fetchall()
        ocr_items, ocr_text, intake_id = _load_ocr_source(conn, invoice_id)
        if not items:
            items = ocr_items
        if not items and not ocr_text and not (invoice.get("gl_description") or invoice.get("report") or invoice.get("cashflow")):
            raise JVDraftError("No invoice line descriptions or saved OCR text were found for this approved invoice. The original uploaded invoice must be available in the intake record before AI classification.")

        accounts = conn.execute(
            """SELECT account_code,account_name,account_type FROM public.AP_GL_ACCOUNT_MASTER
               WHERE is_active=TRUE AND approval_status='APPROVED' ORDER BY account_code"""
        ).fetchall()
        expense_accounts = [dict(a) for a in accounts if str(a.get("account_type") or "").upper() == "EXPENSE"]
        if not expense_accounts:
            raise JVDraftError("The approved Chart of Accounts has no active EXPENSE account for the debit entry.")

        # Payment-side rule:
        # CASH -> Cash on Hand.
        # Credit Card -> Cash in Bank.
        # Debit Card / Check / Bank Transfer -> Cash in Bank (bank-settled).
        payment_category = str(invoice.get("payment_category") or "").strip().upper().replace("_", " ")
        payment_method = str(invoice.get("payment_method_text") or "").strip().upper()
        payment_descriptor = " ".join(
            x for x in (payment_category, payment_method,
                        str(invoice.get("card_network") or "").upper(),
                        str(invoice.get("card_type") or "").upper()) if x
        )
        is_cash = payment_category == "CASH" or payment_method == "CASH" or payment_descriptor.strip() == "CASH"
        if is_cash:
            credit_candidates = [
                a for a in accounts
                if str(a.get("account_type") or "").upper() == "ASSET"
                and "CASH" in str(a.get("account_name") or "").upper()
                and ("ON HAND" in str(a.get("account_name") or "").upper()
                     or "PETTY CASH" in str(a.get("account_name") or "").upper())
            ]
            credit_label = "Cash on Hand"
        else:
            credit_candidates = [
                a for a in accounts
                if str(a.get("account_type") or "").upper() == "ASSET"
                and (
                    "CASH IN BANK" in str(a.get("account_name") or "").upper()
                    or ("BANK" in str(a.get("account_name") or "").upper()
                        and "CASH" in str(a.get("account_name") or "").upper())
                )
            ]
            credit_candidates.sort(key=lambda a: (
                0 if "CURRENT" in str(a.get("account_name") or "").upper() else 1,
                str(a.get("account_code") or "")
            ))
            credit_label = "Cash in Bank"
        if not credit_candidates:
            raise JVDraftError(
                f"No active, approved {credit_label} account exists in the Chart of Accounts. "
                f"Activate and approve the correct {credit_label} account; no JV was created."
            )
        credit_account = credit_candidates[0]

        gross = _money(invoice.get("aed_equivalent") if str(invoice.get("currency") or "AED").upper() != "AED" and invoice.get("aed_equivalent") not in (None, "") else invoice.get("total_amount"))
        if gross <= 0:
            raise JVDraftError("Invoice total must be greater than zero.")
        classification = _ollama_classify(dict(invoice), ocr_text, [dict(x) for x in items], expense_accounts)
        debit_code = str(classification.get("debit_account_code") or "").strip()
        debit_map = {str(a["account_code"]): a for a in expense_accounts}
        if debit_code not in debit_map:
            raise JVDraftError(f"Ollama selected debit account {debit_code!r}, which is not an approved active EXPENSE account. No journal was created.")

        credit_code = str(credit_account["account_code"])
        debit_desc = str(classification.get("debit_description") or (items[0].get("item_description") if items else None) or invoice.get("gl_description") or "Invoice expense").strip()
        credit_desc = credit_label
        debit_total = gross
        credit_total = gross
        journal_number = conn.execute(
            "SELECT 'JV' || TO_CHAR(CURRENT_DATE,'YYYY') || '-' || LPAD(nextval('public.ap_journal_number_seq')::text,6,'0') AS n"
        ).fetchone()["n"]
        source_currency = str(invoice.get("currency") or "AED").upper()[:3]
        exchange_rate = _money(invoice.get("forex_rate") or invoice.get("exchange_rate") or 1)
        if exchange_rate <= 0:
            exchange_rate = Decimal("1.00")
        snapshot = {
            "invoice_id": str(invoice_id), "invoice_number": invoice.get("invoice_number"),
            "supplier_name": invoice.get("supplier_name"), "company_code": 1,
            "llm_provider": "ollama", "llm_model": os.getenv("VRYX_LLM_MODEL", "qwen3-vl:2b"),
            "llm_classification": classification,
            "credit_account_rule": {
                "account_code": credit_code, "account_name": credit_account["account_name"],
                "payment_descriptor": payment_descriptor,
                "rule": "Cash -> Cash on Hand; Credit Card / Debit Card / Check / Bank Transfer -> Cash in Bank"
            },
            "ocr_items": items, "ocr_intake_id": intake_id,
            "source_text_excerpt": ocr_text[:4000], "review_only": True,
        }
        header = conn.execute(
            """INSERT INTO public.AP_JOURNAL_HEADERS
               (journal_number,invoice_id,journal_type,journal_status,posting_date,currency,payment_method_text,
                payment_category,payment_status,source_invoice_number,supplier_name,narration,total_debit,total_credit,
                source_snapshot,payment_provider,card_network,masked_card_number,source_currency,exchange_rate,
                exchange_rate_date,source_total_amount,company_code)
               VALUES (%s,%s,'AP_INVOICE','DRAFT',%s,'AED',%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s)
               RETURNING journal_id""",
            (journal_number, invoice_id, date.today(), invoice.get("payment_method_text"), invoice.get("payment_category"),
             invoice.get("payment_status"), invoice.get("invoice_number"), invoice.get("supplier_name"),
             f"AP invoice {invoice.get('invoice_number') or ''} – {invoice.get('supplier_name') or ''}",
             debit_total, credit_total, json.dumps(snapshot, ensure_ascii=False, default=str),
             invoice.get("payment_provider"), invoice.get("card_network"), invoice.get("masked_card_number"),
             source_currency, exchange_rate, invoice.get("forex_rate_date"), gross, 1),
        ).fetchone()
        journal_id = header["journal_id"]
        journal_lines = [
            (1, debit_code, debit_map[debit_code]["account_name"], debit_desc, debit_total, Decimal("0.00")),
            (2, credit_code, credit_account["account_name"], credit_desc, Decimal("0.00"), credit_total),
        ]
        for line_no, code, name, description, debit, credit in journal_lines:
            conn.execute(
                """INSERT INTO public.AP_JOURNAL_LINES
                   (journal_id,line_number,account_code,account_name_snapshot,line_description,debit,credit,vat_code,vat_amount,source_invoice_item_id)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,NULL,0,NULL)""",
                (journal_id, line_no, code, name, description, debit, credit),
            )
        audit_details = {
            "journal_id": str(journal_id), "journal_number": journal_number, "actor": actor,
            "status": "PENDING_REVIEW", "debit": str(debit_total), "credit": str(credit_total),
            "llm_provider": "ollama", "llm_needs_review": bool(classification.get("needs_review", True)),
            "llm_reason": classification.get("reason"),
        }
        conn.execute(
            """INSERT INTO public.AP_JOURNAL_AUDIT(journal_id,event_type,actor,event_details)
               VALUES (%s,'JV_DRAFT_CREATED',%s,%s::jsonb)""",
            (journal_id, actor, json.dumps(audit_details, ensure_ascii=False, default=str)),
        )
        conn.execute(
            """INSERT INTO public.AP_INVOICE_AUDIT_LOG(invoice_id,event_type,event_status,event_details)
               VALUES (%s,'AP_JV_DRAFT_CREATED','PENDING_REVIEW',%s::jsonb)""",
            (invoice_id, json.dumps(audit_details, ensure_ascii=False, default=str)),
        )
        # Deliberately do not change invoice approval/posting flags or post to GL.
        return {
            "journal_id": str(journal_id), "journal_number": journal_number,
            "journal_status": "DRAFT", "status": "PENDING_REVIEW",
            "total_debit": str(debit_total), "total_credit": str(credit_total),
            "debit": str(debit_total), "credit": str(credit_total), "currency": "AED",
            "needs_review": bool(classification.get("needs_review", True)),
            "message": "JV/JE draft created for review. No General Ledger posting occurred.",
        }
