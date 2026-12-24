from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any
import json


CENT = Decimal("0.01")


class AccountingPostingError(ValueError):
    pass


def money(value: Any) -> Decimal:
    try:
        return Decimal(str(value if value not in (None, "") else "0")).quantize(CENT, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        raise AccountingPostingError(f"Invalid accounting amount: {value!r}")


def _approved_config(conn, key: str) -> dict:
    row = conn.execute(
        "SELECT config_value,approval_status FROM public.AP_ACCOUNTING_RULE_CONFIG WHERE config_key=%s",
        (key,),
    ).fetchone()
    if not row or row["approval_status"] != "APPROVED":
        raise AccountingPostingError(f"Accounting configuration '{key}' is not approved. Posting is blocked.")
    value = row.get("config_value") or {}
    if not isinstance(value, dict) or not value:
        raise AccountingPostingError(f"Approved accounting configuration '{key}' is empty.")
    return value


def _account(conn, account_code: str) -> dict:
    row = conn.execute(
        """SELECT account_code,account_name,account_type,is_active,approval_status,
                  normal_balance,financial_statement,statement_section
           FROM public.AP_GL_ACCOUNT_MASTER WHERE account_code=%s""",
        (account_code,),
    ).fetchone()
    if not row or not row["is_active"] or row["approval_status"] != "APPROVED":
        raise AccountingPostingError(f"GL account '{account_code}' is not active and approved.")
    return dict(row)


def accounting_readiness(conn, invoice_id: str) -> dict:
    invoice = conn.execute(
        """SELECT invoice_id,supplier_name,supplier_trn,invoice_number,invoice_date,
                  transaction_date,currency,foreign_currency,foreign_amount,forex_rate,
                  forex_rate_date,aed_equivalent,subtotal,vat_amount,total_amount,
                  processing_status,approval_status,is_posted,is_duplicate,
                  payment_method_text,payment_category,payment_status,payment_provider,
                  card_network,card_type,masked_card_number,
                  payment_evidence_text,payment_review_required,posted_at,company_code
           FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s""",
        (invoice_id,),
    ).fetchone()
    if not invoice:
        raise AccountingPostingError("Invoice was not found.")
    if invoice["approval_status"] != "APPROVED" or invoice["processing_status"] != "PROCESSED":
        raise AccountingPostingError("Only approved, processed invoices can be posted.")
    if invoice["is_posted"]:
        raise AccountingPostingError("This invoice is already posted. Duplicate posting is prohibited.")
    if invoice["is_duplicate"]:
        raise AccountingPostingError("Duplicate invoices cannot be posted.")

    # Enforce the one-active-company dashboard scope at posting time.
    active_company = conn.execute(
        "SELECT company_code FROM public.AP_ACTIVE_COMPANY WHERE singleton_id=1"
    ).fetchone()
    if not active_company:
        raise AccountingPostingError("No active accounting company is configured.")
    invoice_company_code = int(invoice.get("company_code") or 0)
    active_company_code = int(active_company["company_code"])
    if invoice_company_code != active_company_code:
        raise AccountingPostingError(
            f"Invoice belongs to Company Code {invoice_company_code}, but Company Code {active_company_code} is active. Switch to the invoice company before posting."
        )

    coa_cfg = _approved_config(conn, "COMPANY_COA")
    vat_cfg = _approved_config(conn, "VAT_RECOVERY_POLICY")
    posting_cfg = _approved_config(conn, "POSTING_POLICY")

    items = conn.execute(
        """SELECT invoice_item_id,item_description,quantity,unit_price,discount_amount,
                  vat_rate,vat_amount,line_total,gl_code,gl_description,gl_approval_status,
                  expense_category_id
           FROM public.AP_INVOICE_ITEMS WHERE invoice_id=%s
           ORDER BY created_at,invoice_item_id""",
        (invoice_id,),
    ).fetchall()
    if not items:
        raise AccountingPostingError("No invoice line items exist. Line-level GL allocation is required.")

    normalized = []
    for item in items:
        if not item["gl_code"] or item["gl_approval_status"] != "APPROVED":
            raise AccountingPostingError(
                f"Line '{item['item_description']}' has no approved GL allocation."
            )
        expense = _account(conn, str(item["gl_code"]))
        if expense["account_type"] != "EXPENSE":
            raise AccountingPostingError(
                f"Line GL {item['gl_code']} is not an approved expense account. Asset/capitalization and other non-expense treatments require their own approved posting policy."
            )
        net = money(money(item["line_total"]) - money(item["vat_amount"]))
        vat = money(item["vat_amount"])
        if net < 0 or vat < 0:
            raise AccountingPostingError("Negative invoice line values require credit-note handling and review.")
        rate = item["vat_rate"]
        if rate is None:
            raise AccountingPostingError(f"VAT rate is missing for line '{item['item_description']}'.")
        vat_map = conn.execute(
            """SELECT vat_code,description,recoverability,recovery_percentage,
                      input_vat_account_code,is_active,approval_status,vat_rate
               FROM public.AP_VAT_TREATMENT_MAP
               WHERE vat_rate=%s AND is_active=TRUE AND approval_status='APPROVED'""",
            (rate,),
        ).fetchone()
        if not vat_map:
            raise AccountingPostingError(f"No approved VAT treatment exists for rate {rate}.")
        if vat_map["recoverability"] == "REVIEW":
            raise AccountingPostingError(f"VAT rate {rate} requires manual recoverability review.")
        if vat_map["recoverability"] == "PARTIAL" and vat_map["recovery_percentage"] is None:
            raise AccountingPostingError(f"Partial VAT recovery percentage is missing for rate {rate}.")
        normalized.append({"item":dict(item),"expense":expense,"net":net,"vat":vat,
                           "vat_map":dict(vat_map)})

    # Header totals must reconcile to line totals before any journal is written.
    line_net = sum((x["net"] for x in normalized), Decimal("0.00"))
    line_vat = sum((x["vat"] for x in normalized), Decimal("0.00"))
    header_net = money(invoice["subtotal"])
    header_vat = money(invoice["vat_amount"])
    header_total = money(invoice["total_amount"])
    if abs(line_net-header_net) > CENT or abs(line_vat-header_vat) > CENT or abs(line_net+line_vat-header_total) > CENT:
        raise AccountingPostingError("Invoice header and approved line allocations do not reconcile. Posting is blocked.")

    source_currency = str(invoice.get("currency") or "AED").upper()
    if source_currency == "AED":
        exchange_rate = Decimal("1")
        exchange_rate_date = invoice.get("forex_rate_date") or invoice.get("transaction_date") or invoice.get("invoice_date")
        header_total_aed = header_total
    else:
        if invoice.get("forex_rate") in (None, "") or invoice.get("forex_rate_date") is None or invoice.get("aed_equivalent") in (None, ""):
            raise AccountingPostingError("Foreign-currency invoice requires a verified historical Forex Rate, Rate Date and AED Equivalent.")
        exchange_rate = Decimal(str(invoice["forex_rate"]))
        if exchange_rate <= 0:
            raise AccountingPostingError("Foreign-currency exchange rate must be greater than zero.")
        if invoice.get("foreign_amount") not in (None, "") and abs(money(invoice["foreign_amount"])-header_total) > CENT:
            raise AccountingPostingError("Foreign Amount does not reconcile to the invoice total; verify the FX source values.")
        header_total_aed = money(invoice["aed_equivalent"])
        calculated_aed = money(header_total * exchange_rate)
        if abs(calculated_aed-header_total_aed) > CENT:
            raise AccountingPostingError("AED Equivalent does not match invoice total multiplied by the recorded Forex Rate.")
    for entry in normalized:
        entry["net_aed"] = money(entry["net"] * exchange_rate)
        entry["vat_aed"] = money(entry["vat"] * exchange_rate)
    if abs(sum((x["net_aed"]+x["vat_aed"] for x in normalized),Decimal("0.00"))-header_total_aed) > CENT:
        raise AccountingPostingError("Converted AED line allocations do not reconcile to the recorded AED Equivalent.")

    payment_status = str(invoice["payment_status"] or "NOT_VERIFIED").upper()
    payment_category = str(invoice["payment_category"] or "UNKNOWN").upper()
    evidence = str(invoice["payment_evidence_text"] or "").strip()
    if invoice["payment_review_required"]:
        raise AccountingPostingError("Payment evidence is flagged for manual review.")
    unpaid = payment_status in {"UNPAID","NOT_PAID","OUTSTANDING"}
    if not unpaid and not evidence:
        raise AccountingPostingError("Payment evidence is missing; settlement account cannot be inferred.")
    if unpaid:
        settlement = conn.execute(
            """SELECT m.account_code,a.account_name,a.account_type,a.is_active,a.approval_status
               FROM public.AP_PAYMENT_ACCOUNT_MAP m
               JOIN public.AP_GL_ACCOUNT_MASTER a ON a.account_code=m.account_code
               WHERE UPPER(m.payment_category)='AP_UNPAID' AND m.is_active=TRUE"""
        ).fetchone()
        settlement_key = "AP_UNPAID"
    elif payment_category in {"CREDIT CARD","CREDIT_CARD"}:
        bank_name = str(invoice.get("payment_provider") or "").strip()
        network = str(invoice.get("card_network") or "").strip().upper()
        masked = str(invoice.get("masked_card_number") or "").strip()
        if invoice.get("card_type") and str(invoice.get("card_type")).upper() != "CREDIT":
            raise AccountingPostingError("Payment Category is Credit Card but Card Type is not CREDIT.")
        if not bank_name or network not in {"VISA","MASTERCARD","AMEX","OTHER"}:
            raise AccountingPostingError("Credit-card payment requires a verified issuing bank and card network (Visa/Mastercard/Amex/Other).")
        settlement = conn.execute(
            """SELECT m.account_code,a.account_name,a.account_type,a.is_active,a.approval_status
               FROM public.AP_CARD_PAYMENT_ACCOUNT_MAP m
               JOIN public.AP_GL_ACCOUNT_MASTER a ON a.account_code=m.account_code
               WHERE LOWER(m.bank_name)=LOWER(%s) AND UPPER(m.card_network)=UPPER(%s)
                 AND m.is_active=TRUE AND m.approval_status='APPROVED'
                 AND (m.masked_card_number IS NULL OR m.masked_card_number=%s)
               ORDER BY CASE WHEN m.masked_card_number=%s THEN 0 ELSE 1 END
               LIMIT 1""",
            (bank_name,network,masked or None,masked or None),
        ).fetchone()
        settlement_key = f"{bank_name} {network} Credit"
    elif payment_category == "PREPAID CARD":
        issuer = str(invoice.get("payment_provider") or "").strip()
        network = str(invoice.get("card_network") or "NOT_APPLICABLE").strip().upper()
        masked = str(invoice.get("masked_card_number") or "").strip()
        if invoice.get("card_type") and str(invoice.get("card_type")).upper() != "PREPAID":
            raise AccountingPostingError("Payment Category is Prepaid Card but Card Type is not PREPAID.")
        if not issuer or network not in {"VISA","MASTERCARD","AMEX","OTHER","NOL","NOT_APPLICABLE"}:
            raise AccountingPostingError("Prepaid-card payment requires a verified issuer and card product/network.")
        settlement = conn.execute(
            """SELECT m.account_code,a.account_name,a.account_type,a.is_active,a.approval_status
               FROM public.AP_PREPAID_CARD_ACCOUNT_MAP m
               JOIN public.AP_GL_ACCOUNT_MASTER a ON a.account_code=m.account_code
               WHERE LOWER(m.issuer_name)=LOWER(%s) AND UPPER(m.card_network)=UPPER(%s)
                 AND m.is_active=TRUE AND m.approval_status='APPROVED'
                 AND (m.masked_card_number IS NULL OR m.masked_card_number=%s)
               ORDER BY CASE WHEN m.masked_card_number=%s THEN 0 ELSE 1 END
               LIMIT 1""",
            (issuer,network,masked or None,masked or None),
        ).fetchone()
        settlement_key = f"{issuer} {network} Prepaid"
    elif payment_category == "CASH IN BANK" and str(invoice.get("card_type") or "").upper() == "DEBIT":
        bank_name = str(invoice.get("payment_provider") or "").strip()
        network = str(invoice.get("card_network") or "").strip().upper()
        masked = str(invoice.get("masked_card_number") or "").strip()
        if not bank_name or network not in {"VISA","MASTERCARD","AMEX","OTHER"}:
            raise AccountingPostingError("Debit-card payment requires a verified issuing bank and card network.")
        settlement = conn.execute(
            """SELECT m.account_code,a.account_name,a.account_type,a.is_active,a.approval_status
               FROM public.AP_DEBIT_CARD_ACCOUNT_MAP m
               JOIN public.AP_GL_ACCOUNT_MASTER a ON a.account_code=m.account_code
               WHERE LOWER(m.bank_name)=LOWER(%s) AND UPPER(m.card_network)=UPPER(%s)
                 AND m.is_active=TRUE AND m.approval_status='APPROVED'
                 AND (m.masked_card_number IS NULL OR m.masked_card_number=%s)
               ORDER BY CASE WHEN m.masked_card_number=%s THEN 0 ELSE 1 END
               LIMIT 1""",
            (bank_name,network,masked or None,masked or None),
        ).fetchone()
        settlement_key = f"{bank_name} {network} Debit"
    else:
        if str(invoice.get("card_type") or "").upper() in {"DEBIT","PREPAID"}:
            raise AccountingPostingError("Card Type conflicts with Payment Category. Correct the payment classification before posting.")
        settlement_key = {"CASH":"CASH","CASH IN BANK":"CASH_IN_BANK","BANK TRANSFER":"CASH_IN_BANK"}.get(payment_category,payment_category.replace(" ","_"))
        settlement = conn.execute(
            """SELECT m.account_code,a.account_name,a.account_type,a.is_active,a.approval_status
               FROM public.AP_PAYMENT_ACCOUNT_MAP m
               JOIN public.AP_GL_ACCOUNT_MASTER a ON a.account_code=m.account_code
               WHERE UPPER(m.payment_category)=%s AND m.is_active=TRUE""",
            (settlement_key,),
        ).fetchone()
    if not settlement or not settlement["is_active"] or settlement["approval_status"] != "APPROVED":
        raise AccountingPostingError(f"No approved settlement GL mapping exists for '{settlement_key}'.")
    settlement = dict(settlement)
    if unpaid and settlement["account_type"] != "LIABILITY":
        raise AccountingPostingError("Unpaid supplier invoices must map to an approved AP liability account.")
    if not unpaid and payment_category in {"CREDIT CARD","CREDIT_CARD"} and settlement["account_type"] != "LIABILITY":
        raise AccountingPostingError("A credit-card bank/network mapping must point to a liability GL account.")
    if not unpaid and payment_category in {"PREPAID CARD","CASH IN BANK"} and settlement["account_type"] != "ASSET":
        raise AccountingPostingError("Debit/prepaid card mappings must point to an approved asset GL account.")
    if not unpaid and payment_category not in {"CREDIT CARD","CREDIT_CARD","PREPAID CARD"} and settlement["account_type"] not in {"ASSET","LIABILITY"}:
        raise AccountingPostingError("Payment settlement mapping must be an asset or liability account.")

    for line in normalized:
        vm = line["vat_map"]
        if vm["recoverability"] in {"RECOVERABLE","PARTIAL"}:
            if not vm["input_vat_account_code"]:
                raise AccountingPostingError(f"VAT account mapping is missing for VAT rate {vm['vat_rate']}.")
            vat_account = _account(conn, vm["input_vat_account_code"])
            if vat_account["account_type"] != "ASSET":
                raise AccountingPostingError("Input VAT account must be an approved asset account.")
    return {"invoice":dict(invoice),"items":normalized,"settlement":settlement,
            "coa":coa_cfg,"vat_policy":vat_cfg,"posting_policy":posting_cfg,
            # Keep the validated currency conversion values available to the
            # posting transaction; these were previously local-only variables.
            "source_currency":source_currency,
            "exchange_rate":exchange_rate,
            "exchange_rate_date":exchange_rate_date,
            "header_total":header_total,
            "header_total_aed":header_total_aed}


def _document_type(conn, invoice_id: str) -> str:
    row = conn.execute(
        """SELECT event_details->>'document_type' AS document_type
           FROM public.AP_INVOICE_AUDIT_LOG
           WHERE invoice_id=%s AND event_type='INVOICE_APPROVED_AND_SAVED'
           ORDER BY created_at DESC LIMIT 1""", (invoice_id,)
    ).fetchone()
    return str((row or {}).get("document_type") or "TAX_INVOICE").upper()


def post_invoice(invoice_id: str, actor: str) -> dict:
    """Create and finalize one balanced AP journal in the same PostgreSQL transaction."""
    from backend.ap_db import get_connection
    actor = str(actor or "").strip()
    if not actor:
        raise AccountingPostingError("A posting user is required.")
    with get_connection() as conn:
        inv_lock = conn.execute(
            "SELECT invoice_id FROM public.AP_INVOICE_SUMMARY WHERE invoice_id=%s FOR UPDATE",
            (invoice_id,),
        ).fetchone()
        if not inv_lock:
            raise AccountingPostingError("Invoice was not found.")
        ready = accounting_readiness(conn, invoice_id)
        invoice = ready["invoice"]
        # Keep the validated company code in the posting scope.
        # accounting_readiness validates it against AP_ACTIVE_COMPANY; this
        # value is also persisted on the journal header below.
        invoice_company_code = int(invoice.get("company_code") or 0)
        if invoice_company_code <= 0:
            raise AccountingPostingError(
                "Invoice has no valid Company Code. Assign the active company before posting."
            )
        source_currency = ready["source_currency"]
        exchange_rate = ready["exchange_rate"]
        exchange_rate_date = ready["exchange_rate_date"]
        header_total = ready["header_total"]
        header_total_aed = ready["header_total_aed"]
        existing = conn.execute(
            "SELECT journal_id,journal_number,journal_status FROM public.AP_JOURNAL_HEADERS WHERE invoice_id=%s",
            (invoice_id,),
        ).fetchone()
        if existing:
            raise AccountingPostingError(f"Journal {existing['journal_number']} already exists for this invoice.")

        doc_type = _document_type(conn, invoice_id)
        if doc_type == "TAX_CREDIT_NOTE":
            raise AccountingPostingError("Credit-note posting requires a separately approved credit-note reversal/offset policy. No journal was created.")
        journal_number = conn.execute(
            "SELECT 'APJ-' || TO_CHAR(CURRENT_DATE,'YYYYMM') || '-' || LPAD(nextval('public.ap_journal_number_seq')::text,6,'0') AS n"
        ).fetchone()["n"]
        posting_date = date.today()
        lines = []
        line_no = 1
        total_debit = Decimal("0.00")
        for entry in ready["items"]:
            item = entry["item"]
            expense = entry["expense"]
            vm = entry["vat_map"]
            vat = entry["vat_aed"]
            net = entry["net_aed"]
            recoverable = Decimal("0.00")
            if vm["recoverability"] == "RECOVERABLE":
                recoverable = vat
            elif vm["recoverability"] == "PARTIAL":
                recoverable = (vat * Decimal(str(vm["recovery_percentage"] or 0)) / Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)
            nonrecoverable = vat - recoverable
            expense_total = net + nonrecoverable
            if expense_total > 0:
                lines.append({"line_number":line_no,"account_code":expense["account_code"],
                    "account_name_snapshot":expense["account_name"],
                    "line_description":str(item["item_description"] or "AP expense"),
                    "debit":expense_total,"credit":Decimal("0.00"),
                    "vat_code":vm["vat_code"],"vat_amount":nonrecoverable,
                    "source_invoice_item_id":item["invoice_item_id"]})
                total_debit += expense_total
                line_no += 1
            if recoverable > 0:
                vat_account = _account(conn, vm["input_vat_account_code"])
                lines.append({"line_number":line_no,"account_code":vat_account["account_code"],
                    "account_name_snapshot":vat_account["account_name"],
                    "line_description":f"Recoverable Input VAT – {vm['description']}",
                    "debit":recoverable,"credit":Decimal("0.00"),
                    "vat_code":vm["vat_code"],"vat_amount":recoverable,
                    "source_invoice_item_id":item["invoice_item_id"]})
                total_debit += recoverable
                line_no += 1
        settlement = ready["settlement"]
        if total_debit <= 0:
            raise AccountingPostingError("No positive debit amount is available for posting.")
        lines.append({"line_number":line_no,"account_code":settlement["account_code"],
            "account_name_snapshot":settlement["account_name"],
            "line_description":f"Settlement – {invoice['supplier_name']}",
            "debit":Decimal("0.00"),"credit":total_debit,
            "vat_code":None,"vat_amount":Decimal("0.00"),"source_invoice_item_id":None})
        debit = sum((x["debit"] for x in lines),Decimal("0.00"))
        credit = sum((x["credit"] for x in lines),Decimal("0.00"))
        if debit != credit:
            raise AccountingPostingError("Journal does not balance; posting was cancelled.")

        header = conn.execute(
            """INSERT INTO public.AP_JOURNAL_HEADERS
               (journal_number,invoice_id,journal_type,journal_status,posting_date,currency,
                payment_method_text,payment_category,payment_status,source_invoice_number,
                supplier_name,narration,total_debit,total_credit,source_snapshot,
                payment_provider,card_network,masked_card_number,source_currency,
                exchange_rate,exchange_rate_date,source_total_amount,company_code)
               VALUES (%s,%s,'AP_INVOICE','DRAFT',%s,'AED',%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s,%s,%s,%s,%s,%s,%s,%s)
               RETURNING journal_id""",
            (journal_number,invoice_id,posting_date,invoice.get("payment_method_text"),
             invoice.get("payment_category"),invoice.get("payment_status"),invoice.get("invoice_number"),
             invoice.get("supplier_name"),f"AP invoice {invoice.get('invoice_number')} – {invoice.get('supplier_name')}",
             debit,credit,json.dumps({"invoice_id":str(invoice_id),"supplier_name":invoice["supplier_name"],
                                      "invoice_number":invoice["invoice_number"],"document_type":doc_type,
                                      "source_currency":source_currency,"source_total":str(header_total),
                                      "exchange_rate":str(exchange_rate),"exchange_rate_date":str(exchange_rate_date),
                                      "aed_equivalent":str(header_total_aed)}),
             invoice.get("payment_provider"),invoice.get("card_network"),invoice.get("masked_card_number"),
             source_currency,exchange_rate,exchange_rate_date,header_total,invoice_company_code),
        ).fetchone()
        journal_id = header["journal_id"]
        for line in lines:
            conn.execute(
                """INSERT INTO public.AP_JOURNAL_LINES
                   (journal_id,line_number,account_code,account_name_snapshot,line_description,
                    debit,credit,vat_code,vat_amount,source_invoice_item_id)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (journal_id,line["line_number"],line["account_code"],line["account_name_snapshot"],
                 line["line_description"],line["debit"],line["credit"],line["vat_code"],line["vat_amount"],
                 line["source_invoice_item_id"]),
            )
        conn.execute(
            """UPDATE public.AP_JOURNAL_HEADERS
               SET journal_status='POSTED',posted_by=%s,posted_at=NOW(),updated_at=NOW()
               WHERE journal_id=%s""", (actor,journal_id)
        )
        posted = conn.execute(
            """UPDATE public.AP_INVOICE_SUMMARY
               SET is_posted=TRUE,posted=TRUE,pending=FALSE,
                   posted_at=NOW(),posted_by=%s,posting_reference=%s,updated_at=NOW()
               WHERE invoice_id=%s AND COALESCE(is_posted,FALSE)=FALSE
               RETURNING invoice_id,posted_at,posting_reference""",
            (actor,journal_number,invoice_id),
        ).fetchone()
        if not posted:
            raise AccountingPostingError("Invoice posting state changed concurrently. Transaction rolled back.")
        intake_ref = conn.execute(
            """SELECT event_details->>'intake_id' AS intake_id
               FROM public.AP_INVOICE_AUDIT_LOG
               WHERE invoice_id=%s AND event_type='INVOICE_APPROVED_AND_SAVED'
               ORDER BY created_at DESC LIMIT 1""", (invoice_id,)
        ).fetchone()
        if intake_ref and intake_ref.get("intake_id"):
            conn.execute(
                """UPDATE public.AP_INPUT_VAT
                   SET posting_status='POSTED',journal_id=%s,posting_reference=%s,posted_at=NOW(),
                       extraction_status='POSTED',updated_at=NOW()
                   WHERE intake_id=%s""",
                (journal_id,journal_number,intake_ref["intake_id"]),
            )
        conn.execute(
            """INSERT INTO public.AP_INVOICE_AUDIT_LOG(invoice_id,event_type,event_status,event_details)
               VALUES (%s,'AP_JOURNAL_POSTED','SUCCESS',%s::jsonb)""",
            (invoice_id,json.dumps({"journal_id":str(journal_id),"journal_number":journal_number,
                                    "actor":actor,"posted_at":str(posted["posted_at"])})),
        )
        conn.execute(
            """INSERT INTO public.AP_SYSTEM_AUDIT_LOG(event_type,event_status,actor,event_details)
               VALUES ('AP_INVOICE_LEDGER_POSTED','SUCCESS',%s,%s::jsonb)""",
            (actor,json.dumps({"invoice_id":str(invoice_id),"journal_id":str(journal_id),
                               "journal_number":journal_number,"debit":str(debit),"credit":str(credit)})),
        )
        # Confirm that the committed journal is visible through the live GL and
        # trial-balance views. These are ordinary PostgreSQL views, so no separate
        # TB posting operation is required; they reflect the journal transaction.
        ledger_check = conn.execute(
            """SELECT COUNT(*) AS line_count,
                      COALESCE(SUM(debit),0) AS total_debit,
                      COALESCE(SUM(credit),0) AS total_credit
               FROM public.V_AP_GENERAL_LEDGER WHERE journal_id=%s""",
            (journal_id,),
        ).fetchone()
        if int(ledger_check["line_count"] or 0) != len(lines):
            raise AccountingPostingError("The posted journal is not fully visible in the General Ledger view. Transaction rolled back.")
        if money(ledger_check["total_debit"]) != debit or money(ledger_check["total_credit"]) != credit:
            raise AccountingPostingError("General Ledger totals do not match the journal. Transaction rolled back.")
        tb_check = conn.execute(
            """SELECT COALESCE(SUM(total_debit),0) AS total_debit,
                      COALESCE(SUM(total_credit),0) AS total_credit
               FROM public.V_AP_TRIAL_BALANCE"""
        ).fetchone()
        gl_check = conn.execute(
            """SELECT COALESCE(SUM(debit),0) AS total_debit,
                      COALESCE(SUM(credit),0) AS total_credit
               FROM public.V_AP_GENERAL_LEDGER"""
        ).fetchone()
        if money(tb_check["total_debit"]) != money(gl_check["total_debit"]) or money(tb_check["total_credit"]) != money(gl_check["total_credit"]):
            raise AccountingPostingError("Trial Balance does not reconcile to the posted General Ledger. Transaction rolled back.")
        return {"invoice_id":str(invoice_id),"journal_id":str(journal_id),
                "journal_number":journal_number,"posting_date":str(posting_date),
                "total_debit":str(debit),"total_credit":str(credit),"posted_at":str(posted["posted_at"]),
                "status":"POSTED","general_ledger_verified":True,"trial_balance_verified":True,
                "journal_line_count":len(lines)}


def get_accounting_readiness(invoice_id: str) -> dict:
    from backend.ap_db import get_connection
    with get_connection() as conn:
        return accounting_readiness(conn, invoice_id)
