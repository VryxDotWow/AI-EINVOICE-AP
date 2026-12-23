"""
VRYX AI E-INVOICING AP — Accounting Library
Version: 1.0 (standalone starter module)

Purpose
-------
A separate, reusable accounting module for proposing and validating AP journal
vouchers. This module does NOT modify the invoice application, OCR pipeline,
database, or existing project files.

Important controls
------------------
* Uses only account codes supplied in an approved COA mapping.
* Does not invent COA account codes.
* Does not assume VAT recoverability; that must be explicitly supplied by an
  approved tax configuration / reviewer.
* Does not infer payment account from card brand alone.
* Builds a balanced journal proposal. Database posting must be implemented by
  the application's trusted persistence layer in a transaction.
* Testing purge is intentionally NOT implemented here. Purge must be a separate,
  privileged, backup-gated database maintenance operation.
"""

from __future__ import annotations

from dataclasses import dataclass, asdict
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Mapping, Optional, Sequence
from uuid import uuid4
from datetime import date, datetime, timezone


LIBRARY_VERSION = "1.0"


class AccountingError(ValueError):
    """Raised when accounting evidence or configuration is insufficient."""


def money(value: Any, currency: str = "AED") -> Decimal:
    """Convert a value to currency precision (2 decimal places by default)."""
    try:
        amount = Decimal(str(value))
    except Exception as exc:
        raise AccountingError(f"Invalid monetary amount: {value!r}") from exc
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class JournalLine:
    account_code: str
    account_name: str
    description: str
    debit: Decimal = Decimal("0.00")
    credit: Decimal = Decimal("0.00")


@dataclass
class JournalProposal:
    journal_id: str
    journal_type: str
    source_invoice_id: str
    supplier_name: str
    currency: str
    posting_date: str
    narration: str
    lines: list[JournalLine]
    total_debit: Decimal
    total_credit: Decimal
    status: str = "PROPOSED"
    validation_errors: list[str] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "journal_id": self.journal_id,
            "journal_type": self.journal_type,
            "source_invoice_id": self.source_invoice_id,
            "supplier_name": self.supplier_name,
            "currency": self.currency,
            "posting_date": self.posting_date,
            "narration": self.narration,
            "lines": [
                {
                    **asdict(line),
                    "debit": str(line.debit),
                    "credit": str(line.credit),
                }
                for line in self.lines
            ],
            "total_debit": str(self.total_debit),
            "total_credit": str(self.total_credit),
            "status": self.status,
            "validation_errors": self.validation_errors or [],
        }


class APAccountingEngine:
    """
    Creates AP journal proposals using a supplied approved COA.

    Required COA keys:
        expense, input_vat, accounts_payable

    Optional COA keys:
        cash, bank, credit_card_payable, cheque_clearing,
        petty_cash, gateway_clearing

    Each value must be a mapping containing:
        code, name, approved=True

    Example:
        coa = {
            "expense": {"code": "ACTUAL-CODE", "name": "Office Expense",
                        "approved": True},
            ...
        }

    Replace all illustrative account names/codes with the entity's real
    approved COA. No default account codes are provided.
    """

    REQUIRED_COA_KEYS = ("expense", "accounts_payable")

    def __init__(self, approved_coa: Mapping[str, Mapping[str, Any]]):
        self.coa = dict(approved_coa)

    def _account(self, key: str) -> Mapping[str, Any]:
        account = self.coa.get(key)
        if not account:
            raise AccountingError(
                f"COA mapping missing for '{key}'. Import the actual company COA."
            )
        if account.get("approved") is not True:
            raise AccountingError(
                f"COA account '{key}' is not marked approved; posting is blocked."
            )
        code = str(account.get("code", "")).strip()
        name = str(account.get("name", "")).strip()
        if not code or not name:
            raise AccountingError(
                f"COA mapping '{key}' must contain an actual account code and name."
            )
        return account

    def _line(self, key: str, description: str,
              debit: Decimal = Decimal("0.00"),
              credit: Decimal = Decimal("0.00")) -> JournalLine:
        account = self._account(key)
        return JournalLine(
            account_code=str(account["code"]),
            account_name=str(account["name"]),
            description=description,
            debit=debit,
            credit=credit,
        )

    def build_unpaid_invoice_jv(
        self,
        invoice: Mapping[str, Any],
        *,
        expense_coa_key: str = "expense",
        vat_recoverable: bool = False,
        approved_vat_amount: Any = None,
        tax_review_reference: Optional[str] = None,
        posting_date: Optional[str] = None,
    ) -> JournalProposal:
        """
        Build a proposal for an unpaid supplier invoice.

        invoice required fields:
            invoice_id, supplier_name, currency, net_amount, total_amount

        VAT:
            If vat_recoverable=True, approved_vat_amount and
            tax_review_reference are mandatory. Otherwise VAT remains part of
            the expense/asset amount unless the reviewer supplies a more
            specific non-recoverable VAT account treatment.
        """
        required = ("invoice_id", "supplier_name", "currency",
                    "net_amount", "total_amount")
        missing = [field for field in required if invoice.get(field) in (None, "")]
        if missing:
            raise AccountingError("Invoice is missing: " + ", ".join(missing))

        invoice_id = str(invoice["invoice_id"])
        supplier = str(invoice["supplier_name"])
        currency = str(invoice["currency"]).upper()
        total = money(invoice["total_amount"], currency)
        net = money(invoice["net_amount"], currency)

        if total <= 0 or net < 0 or net > total:
            raise AccountingError("Invoice amounts are invalid.")

        lines: list[JournalLine] = []
        if vat_recoverable:
            if approved_vat_amount is None or not tax_review_reference:
                raise AccountingError(
                    "Recoverable VAT requires an approved amount and tax review reference."
                )
            vat = money(approved_vat_amount, currency)
            if vat < 0 or net + vat != total:
                raise AccountingError(
                    "Net amount plus approved recoverable VAT must equal invoice total."
                )
            lines.append(self._line(
                expense_coa_key, "Expense / purchase net amount", debit=net
            ))
            lines.append(self._line(
                "input_vat", f"Recoverable Input VAT ({tax_review_reference})",
                debit=vat
            ))
        else:
            # Without approved VAT recoverability, do not split out Input VAT.
            # Debit the gross amount to the selected expense/asset classification.
            lines.append(self._line(
                expense_coa_key,
                "Invoice gross amount; VAT recoverability not confirmed",
                debit=total
            ))

        lines.append(self._line(
            "accounts_payable", f"Supplier liability — {supplier}", credit=total
        ))

        debit_total = sum((line.debit for line in lines), Decimal("0.00"))
        credit_total = sum((line.credit for line in lines), Decimal("0.00"))
        proposal = JournalProposal(
            journal_id=f"JV-{uuid4().hex[:12].upper()}",
            journal_type="JV",
            source_invoice_id=invoice_id,
            supplier_name=supplier,
            currency=currency,
            posting_date=posting_date or date.today().isoformat(),
            narration=f"AP invoice recognition — {supplier} — {invoice_id}",
            lines=lines,
            total_debit=debit_total,
            total_credit=credit_total,
            validation_errors=[],
        )
        self.validate(proposal)
        return proposal

    @staticmethod
    def validate(proposal: JournalProposal) -> None:
        errors: list[str] = []
        if not proposal.lines:
            errors.append("Journal has no lines.")
        for index, line in enumerate(proposal.lines, start=1):
            if bool(line.debit) == bool(line.credit):
                errors.append(
                    f"Line {index} must contain either a debit or a credit, not both/neither."
                )
            if line.debit < 0 or line.credit < 0:
                errors.append(f"Line {index} contains a negative amount.")
            if not line.account_code or not line.account_name:
                errors.append(f"Line {index} has no mapped COA account.")
        if proposal.total_debit != proposal.total_credit:
            errors.append(
                f"Journal is unbalanced: Dr {proposal.total_debit} / "
                f"Cr {proposal.total_credit}."
            )
        if errors:
            proposal.validation_errors = errors
            raise AccountingError("; ".join(errors))
        proposal.validation_errors = []

    @staticmethod
    def post_gate(
        *,
        invoice_status: str,
        duplicate_exists: bool,
        accounting_period_open: bool,
        human_confirmed: bool,
        proposal: JournalProposal,
    ) -> None:
        """Final application-side gate. Does not write to the database."""
        if invoice_status.upper() != "APPROVED":
            raise AccountingError("Only an APPROVED invoice can be posted to J/V.")
        if duplicate_exists:
            raise AccountingError("A journal already exists for this invoice.")
        if not accounting_period_open:
            raise AccountingError("The accounting period is closed or unconfigured.")
        if not human_confirmed:
            raise AccountingError("Posting was not confirmed by the user.")
        APAccountingEngine.validate(proposal)


def posting_confirmation_message() -> str:
    return "Do you want to post this invoice to J/V? Y = Post; N = Cancel."


def utc_audit_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


# Intentionally no database connection, automatic posting, deletion, or purge
# implementation in this standalone module. The Flask application's trusted
# service layer must perform the final DB transaction, idempotency check,
# audit insert, GL update, and report refresh after explicit user confirmation.
