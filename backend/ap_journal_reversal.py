from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from uuid import UUID

from backend.ap_db import get_connection


class JournalReversalError(ValueError):
    """A safe, user-displayable journal reversal validation error."""


def reverse_posted_invoice_journal(invoice_id: str, reason: str, actor: str) -> dict:
    """Post a separate, balanced reversal JV while preserving the original POSTED JV.

    Important: create the reversal as DRAFT, insert all reversed lines, then
    transition it to POSTED. This deliberately invokes the existing journal
    validation and posting-trigger chain (including subsidiary-ledger sync).
    """
    try:
        invoice_uuid = UUID(str(invoice_id))
    except (TypeError, ValueError) as exc:
        raise JournalReversalError("A valid invoice ID is required.") from exc

    reason = str(reason or "").strip()
    actor = str(actor or "").strip()
    if len(reason) < 5:
        raise JournalReversalError("Enter a reversal reason of at least 5 characters.")
    if not actor:
        raise JournalReversalError("A valid authorized user is required to reverse a journal.")

    standard_remark = (
        "REVERSAL ENTRY – Original journal reversed due to accounting error. "
        "Refer to original JV {journal_number}."
    )

    with get_connection() as conn:
        # Fail fast with an actionable message if the required SEQ328 schema
        # migration has not been applied. A reversal uses the same invoice_id
        # as the original journal, so the old UNIQUE(invoice_id) constraint
        # must be removed before a second journal can be inserted.
        schema_state = conn.execute(
            """SELECT current_database() AS database_name,
                      to_regclass('public.ap_journal_headers') IS NOT NULL AS has_headers,
                      to_regclass('public.ap_journal_lines') IS NOT NULL AS has_lines,
                      to_regclass('public.ap_journal_entry_references') IS NOT NULL AS has_je_refs,
                      to_regclass('public.ap_journal_number_seq') IS NOT NULL AS has_jv_seq,
                      to_regclass('public.ap_journal_entry_number_seq') IS NOT NULL AS has_je_seq,
                      to_regclass('public.v_ap_general_ledger') IS NOT NULL AS has_gl_view,
                      EXISTS (SELECT 1 FROM information_schema.columns
                              WHERE table_schema='public' AND table_name='ap_journal_headers'
                                AND column_name='reversal_of_journal_id') AS has_reversal_link,
                      EXISTS (SELECT 1 FROM information_schema.columns
                              WHERE table_schema='public' AND table_name='ap_journal_headers'
                                AND column_name='reversal_reason') AS has_reversal_reason,
                      EXISTS (SELECT 1 FROM information_schema.columns
                              WHERE table_schema='public' AND table_name='ap_journal_headers'
                                AND column_name='reversal_remark') AS has_reversal_remark,
                      EXISTS (SELECT 1 FROM pg_constraint c
                              WHERE c.conrelid='public.ap_journal_headers'::regclass
                                AND c.contype='u'
                                AND (SELECT array_agg(a.attname ORDER BY a.attname)
                                     FROM unnest(c.conkey) k(attnum)
                                     JOIN pg_attribute a ON a.attrelid=c.conrelid AND a.attnum=k.attnum)
                                    = ARRAY['invoice_id']::name[]) AS invoice_id_unique
            """
        ).fetchone()
        required_flags = ('has_headers','has_lines','has_je_refs','has_jv_seq',
                          'has_je_seq','has_gl_view','has_reversal_link',
                          'has_reversal_reason','has_reversal_remark')
        missing = [flag for flag in required_flags if not schema_state.get(flag)]
        if schema_state.get('database_name') != 'vryx_einvoice_ap':
            raise JournalReversalError(
                f"Journal reversal stopped: connected database is {schema_state.get('database_name')!r}, not 'vryx_einvoice_ap'."
            )
        if missing or schema_state.get('invoice_id_unique'):
            details = []
            if schema_state.get('invoice_id_unique'):
                details.append("the old UNIQUE(invoice_id) constraint is still present")
            if missing:
                details.append("missing schema objects/columns: " + ", ".join(missing))
            raise JournalReversalError(
                "Journal reversal schema is not ready. Apply and verify SEQ328_JOURNAL_REVERSAL_SCHEMA_FIX.sql in database vryx_einvoice_ap first; "
                + "; ".join(details) + ". No journal was created."
            )

        invoice = conn.execute(
            """SELECT invoice_id,is_posted,posting_reference,company_code
               FROM public.AP_INVOICE_SUMMARY
               WHERE invoice_id=%s
               FOR UPDATE""",
            (invoice_uuid,),
        ).fetchone()
        if not invoice:
            raise JournalReversalError("Invoice was not found.")
        if not invoice.get("is_posted") and not invoice.get("posting_reference"):
            raise JournalReversalError("This invoice has no confirmed posting to reverse.")

        original = conn.execute(
            """SELECT journal_id,journal_number,invoice_id,journal_type,journal_status,
                      posting_date,currency,payment_method_text,payment_category,payment_status,
                      source_invoice_number,supplier_name,narration,total_debit,total_credit,
                      source_snapshot,payment_provider,card_network,masked_card_number,
                      source_currency,exchange_rate,exchange_rate_date,source_total_amount,company_code
               FROM public.AP_JOURNAL_HEADERS
               WHERE invoice_id=%s
                 AND journal_status='POSTED'
                 AND reversal_of_journal_id IS NULL
               ORDER BY posted_at DESC NULLS LAST,created_at DESC
               LIMIT 1
               FOR UPDATE""",
            (invoice_uuid,),
        ).fetchone()
        if not original:
            raise JournalReversalError("No original POSTED journal was found for this invoice.")

        original_id = original["journal_id"]
        already = conn.execute(
            """SELECT journal_id,journal_number
               FROM public.AP_JOURNAL_HEADERS
               WHERE reversal_of_journal_id=%s
               LIMIT 1""",
            (original_id,),
        ).fetchone()
        if already:
            raise JournalReversalError(
                f"This journal has already been reversed by {already['journal_number']}."
            )

        original_lines = conn.execute(
            """SELECT line_number,account_code,account_name_snapshot,line_description,
                      debit,credit,vat_code,vat_amount,source_invoice_item_id
               FROM public.AP_JOURNAL_LINES
               WHERE journal_id=%s
               ORDER BY line_number
               FOR UPDATE""",
            (original_id,),
        ).fetchall()
        if len(original_lines) < 2:
            raise JournalReversalError("The original journal has no complete accounting lines.")

        debit = sum(
            (Decimal(str(line["credit"] or 0)) for line in original_lines),
            Decimal("0.00"),
        )
        credit = sum(
            (Decimal(str(line["debit"] or 0)) for line in original_lines),
            Decimal("0.00"),
        )
        if debit <= 0 or debit != credit:
            raise JournalReversalError(
                "The original journal lines are not balanced. No reversal was created."
            )

        posting_date = date.today()
        journal_number = conn.execute(
            """SELECT 'JV-' || TO_CHAR(%s::date,'YYYY') || '-' ||
                      LPAD(nextval('public.ap_journal_number_seq')::text,6,'0') AS n""",
            (posting_date,),
        ).fetchone()["n"]

        original_number = str(original["journal_number"])
        remark = standard_remark.format(journal_number=original_number)
        old_snapshot = original.get("source_snapshot") or {}
        if not isinstance(old_snapshot, dict):
            old_snapshot = {"original_source_snapshot": old_snapshot}
        reversal_snapshot = {
            **old_snapshot,
            "journal_kind": "AP_JOURNAL_REVERSAL",
            "reversal_of_journal_id": str(original_id),
            "reversal_of_journal_number": original_number,
            "reversal_reason": reason,
            "reversal_remark": remark,
            "reversed_by": actor,
        }
        company_code = original.get("company_code") or invoice.get("company_code")

        # Insert DRAFT first. The later status transition to POSTED invokes the
        # database's existing validation and posting-trigger chain.
        header = conn.execute(
            """INSERT INTO public.AP_JOURNAL_HEADERS
               (journal_number,invoice_id,journal_type,journal_status,posting_date,currency,
                payment_method_text,payment_category,payment_status,source_invoice_number,
                supplier_name,narration,total_debit,total_credit,source_snapshot,
                payment_provider,card_network,masked_card_number,source_currency,
                exchange_rate,exchange_rate_date,source_total_amount,company_code,
                reversal_of_journal_id,reversal_reason,reversal_remark)
               VALUES (%s,%s,'AP_REVERSAL','DRAFT',%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,
                       %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               RETURNING journal_id""",
            (
                journal_number, invoice_uuid, posting_date, original.get("currency") or "AED",
                original.get("payment_method_text"), original.get("payment_category"),
                original.get("payment_status"), original.get("source_invoice_number"),
                original.get("supplier_name"), f"{remark} Reason: {reason}",
                debit, credit, json.dumps(reversal_snapshot),
                original.get("payment_provider"), original.get("card_network"),
                original.get("masked_card_number"), original.get("source_currency"),
                original.get("exchange_rate"), original.get("exchange_rate_date"),
                original.get("source_total_amount"), company_code,
                original_id, reason, remark,
            ),
        ).fetchone()
        reversal_id = header["journal_id"]

        # Match the existing AP posting implementation's JE numbering and
        # reference-table contract. This is a document reference, not a second GL posting.
        je_number = conn.execute(
            """SELECT 'JE-' || TO_CHAR(%s::date,'YYYY') || '-' ||
                      LPAD(nextval('public.ap_journal_entry_number_seq')::text,6,'0') AS n""",
            (posting_date,),
        ).fetchone()["n"]
        conn.execute(
            """INSERT INTO public.AP_JOURNAL_ENTRY_REFERENCES
               (journal_id,je_number,company_code)
               VALUES (%s,%s,%s)""",
            (reversal_id, je_number, company_code),
        )

        for index, line in enumerate(original_lines, start=1):
            conn.execute(
                """INSERT INTO public.AP_JOURNAL_LINES
                   (journal_id,line_number,account_code,account_name_snapshot,line_description,
                    debit,credit,vat_code,vat_amount,source_invoice_item_id)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (
                    reversal_id, index, line["account_code"],
                    line["account_name_snapshot"],
                    f"REVERSAL – {line['line_description'] or ''}".strip(),
                    Decimal(str(line["credit"] or 0)),
                    Decimal(str(line["debit"] or 0)),
                    line.get("vat_code"),
                    -Decimal(str(line["vat_amount"] or 0)),
                    line.get("source_invoice_item_id"),
                ),
            )

        # This transition is essential: it invokes journal validation and
        # posting-triggered subsidiary ledger synchronization.
        conn.execute(
            """UPDATE public.AP_JOURNAL_HEADERS
               SET journal_status='POSTED',posted_by=%s,posted_at=NOW(),updated_at=NOW()
               WHERE journal_id=%s AND journal_status='DRAFT'""",
            (actor, reversal_id),
        )
        posted = conn.execute(
            """SELECT journal_status,posted_by,posted_at,total_debit,total_credit
               FROM public.AP_JOURNAL_HEADERS
               WHERE journal_id=%s""",
            (reversal_id,),
        ).fetchone()
        if not posted or posted["journal_status"] != "POSTED":
            raise JournalReversalError("The reversal journal could not be finalized as POSTED.")
        if Decimal(str(posted["total_debit"])) != debit or Decimal(str(posted["total_credit"])) != credit:
            raise JournalReversalError("The finalized reversal totals do not match its journal lines.")

        audit_details = {
            "original_journal_id": str(original_id),
            "original_journal_number": original_number,
            "reversal_journal_id": str(reversal_id),
            "reversal_journal_number": journal_number,
            "reversal_je_number": je_number,
            "reason": reason,
            "remark": remark,
            "actor": actor,
            "debit": str(debit),
            "credit": str(credit),
        }
        conn.execute(
            """INSERT INTO public.AP_INVOICE_AUDIT_LOG
               (invoice_id,event_type,event_status,event_details)
               VALUES (%s,'AP_JOURNAL_REVERSED','SUCCESS',%s::jsonb)""",
            (invoice_uuid, json.dumps(audit_details)),
        )
        conn.execute(
            """INSERT INTO public.AP_JOURNAL_AUDIT
               (journal_id,event_type,actor,event_details)
               VALUES (%s,'JOURNAL_REVERSED',%s,%s::jsonb)""",
            (original_id, actor, json.dumps({
                "reversal_journal_id": str(reversal_id),
                "reversal_journal_number": journal_number,
                "reason": reason,
                "remark": remark,
            })),
        )
        conn.execute(
            """INSERT INTO public.AP_JOURNAL_AUDIT
               (journal_id,event_type,actor,event_details)
               VALUES (%s,'REVERSAL_JOURNAL_POSTED',%s,%s::jsonb)""",
            (reversal_id, actor, json.dumps({
                "original_journal_id": str(original_id),
                "original_journal_number": original_number,
                "reason": reason,
                "remark": remark,
            })),
        )
        conn.execute(
            """INSERT INTO public.AP_SYSTEM_AUDIT_LOG
               (event_type,event_status,actor,event_details)
               VALUES ('AP_JOURNAL_REVERSED','SUCCESS',%s,%s::jsonb)""",
            (actor, json.dumps(audit_details)),
        )

        gl_check = conn.execute(
            """SELECT COUNT(*) AS line_count,
                      COALESCE(SUM(debit),0) AS total_debit,
                      COALESCE(SUM(credit),0) AS total_credit
               FROM public.V_AP_GENERAL_LEDGER
               WHERE journal_id=%s""",
            (reversal_id,),
        ).fetchone()
        if int(gl_check["line_count"] or 0) != len(original_lines):
            raise JournalReversalError(
                "Reversal journal is not fully visible in the General Ledger. Transaction rolled back."
            )
        if (Decimal(str(gl_check["total_debit"])) != debit
                or Decimal(str(gl_check["total_credit"])) != credit):
            raise JournalReversalError(
                "General Ledger totals do not match the reversal journal. Transaction rolled back."
            )

        # Verify account-by-account cancellation. Avoid comparing global GL totals
        # with the Trial Balance view, which may intentionally omit unapproved COA
        # accounts and can therefore cause an unrelated pre-existing mismatch.
        cancellation = conn.execute(
            """SELECT COUNT(*) AS account_count,
                      COALESCE(SUM(ABS(net_amount)),0) AS absolute_net
               FROM (
                   SELECT account_code,
                          SUM(debit-credit) AS net_amount
                   FROM public.AP_JOURNAL_LINES
                   WHERE journal_id IN (%s,%s)
                   GROUP BY account_code
               ) q
               WHERE net_amount <> 0""",
            (original_id, reversal_id),
        ).fetchone()
        if int(cancellation["account_count"] or 0) != 0:
            raise JournalReversalError(
                "The reversal does not exactly offset the original journal by account. Transaction rolled back."
            )

    return {
        "invoice_id": str(invoice_uuid),
        "original_journal_id": str(original_id),
        "original_journal_number": original_number,
        "reversal_journal_id": str(reversal_id),
        "reversal_journal_number": journal_number,
        "reversal_je_number": je_number,
        "reason": reason,
        "remark": remark,
        "total_debit": str(debit),
        "total_credit": str(credit),
        "status": "POSTED",
        "original_remains_posted": True,
        "general_ledger_verified": True,
        "account_by_account_reversal_verified": True,
    }
