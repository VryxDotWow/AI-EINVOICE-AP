"""Central deletion service for AI-E-INVOICING-AP.

All API routes, background jobs and future modules must call this library rather
than importing deletion implementations directly. It dispatches to the safe,
transaction-aware routines for pending uploads and registered invoices.
"""
from __future__ import annotations
from typing import Any


def delete_selected_upload(intake_id: str, reason: str = "Permanently removed by user") -> dict[str, Any]:
    """Delete one pending/unregistered upload and its exclusively linked data."""
    from backend.ap_intake import clear_intake
    return clear_intake(intake_id, reason)


def delete_selected_invoice(invoice_id: str) -> dict[str, Any]:
    """Delete one registered invoice and its exclusively linked data."""
    from backend.ap_invoice_delete import delete_invoice_record
    return delete_invoice_record(invoice_id)


def delete_selected(kind: str, record_id: str, reason: str | None = None) -> dict[str, Any]:
    """Unified entry point; kind must be 'upload' or 'invoice'."""
    normalized = (kind or "").strip().lower()
    if normalized == "upload":
        return delete_selected_upload(record_id, reason or "Permanently removed by user")
    if normalized == "invoice":
        return delete_selected_invoice(record_id)
    raise ValueError("Deletion kind must be 'upload' or 'invoice'.")
