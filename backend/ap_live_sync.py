"""Live PostgreSQL synchronization for the VRYX AP backend.

Reads always come from PostgreSQL. Existing AP write services commit their
own transactions; wrappers below fetch a fresh SQL snapshot after commit.
No in-memory invoice cache and no schema changes are used.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable

from backend.ap_db import database_ready
from backend.ap_repositories import dashboard_summary, list_recent_invoices


def _json_safe(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def database_status() -> dict[str, Any]:
    connected = bool(database_ready())
    return {
        "status": "LIVE" if connected else "DATABASE_DISCONNECTED",
        "postgresql_connected": connected,
        "database": "vryx_einvoice_ap",
        "source": "postgresql",
    }


def fresh_snapshot(invoice_limit: int = 100) -> dict[str, Any]:
    """Return a fresh committed dashboard snapshot directly from PostgreSQL."""
    if not database_ready():
        raise RuntimeError("PostgreSQL is unavailable; live refresh cannot complete.")
    return _json_safe({
        "source": "postgresql",
        "refreshed_at": datetime.now().astimezone().isoformat(),
        "summary": dashboard_summary(),
        "invoices": list_recent_invoices(max(1, min(int(invoice_limit), 200))),
    })


def after_mutation(operation: Callable[..., Any], *args: Any, **kwargs: Any) -> dict[str, Any]:
    """Run a transaction-safe AP service, then fetch the newly committed SQL state."""
    result = operation(*args, **kwargs)
    return {
        "result": _json_safe(result),
        "database": database_status(),
        "snapshot": fresh_snapshot(),
    }


def approve_upload_live(intake_id: str, fields: dict[str, Any]) -> dict[str, Any]:
    from backend.ap_review import approve_intake
    return after_mutation(approve_intake, intake_id, fields)


def reject_upload_live(intake_id: str, reason: str = "Rejected during human review") -> dict[str, Any]:
    from backend.ap_review import reject_intake
    return after_mutation(reject_intake, intake_id, reason)


def clear_upload_live(intake_id: str, reason: str = "Permanently removed by user") -> dict[str, Any]:
    from backend.ap_intake import clear_intake
    return after_mutation(clear_intake, intake_id, reason)


def delete_invoice_live(invoice_id: str) -> dict[str, Any]:
    from backend.ap_deletion import delete_selected_invoice
    return after_mutation(delete_selected_invoice, invoice_id)


def health_live() -> dict[str, Any]:
    return database_status()
