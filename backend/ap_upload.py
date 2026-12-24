from __future__ import annotations

import re
from pathlib import Path
from typing import Any


def build_storage_filename(filename: str, sha256: str, upload_dir: Path, *, is_reupload: bool = False) -> str:
    """Build a safe, deterministic storage name without overwriting an existing file."""
    original = Path(filename or "invoice").name
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(original).stem).strip("._-") or "invoice"
    suffix = Path(original).suffix.lower()
    digest = re.sub(r"[^a-fA-F0-9]", "", str(sha256 or ""))[:16].lower() or "nohash"
    base = f"{stem}_{digest}"
    if is_reupload:
        base += "_reupload"
    candidate = f"{base}{suffix}"
    n = 2
    while (Path(upload_dir) / candidate).exists():
        candidate = f"{base}_{n}{suffix}"
        n += 1
    return candidate


def validate_upload_duplicate(conn: Any, sha256: str) -> dict[str, Any]:
    """Reject existing active/registered content; allow only reversed, unposted invoices."""
    digest = str(sha256 or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        return {"decision": "REJECT", "reason": "Invalid document fingerprint."}

    queued = conn.execute(
        """SELECT intake_id, processing_status
           FROM public.AP_UPLOAD_INTAKE_QUEUE
           WHERE LOWER(file_sha256)=%s
           ORDER BY uploaded_at DESC NULLS LAST
           LIMIT 1""",
        (digest,),
    ).fetchone()
    if queued:
        status = str(queued.get("processing_status") or "").upper()
        # A reversed upload may be reintroduced only when the registered invoice
        # itself proves that it was reversed and never posted. Queue-only matches
        # are treated as duplicates to avoid duplicate OCR jobs.
        return {"decision": "REJECT", "reason": f"This document already exists in the upload queue ({status or 'registered'}).", "intake_id": str(queued.get("intake_id") or "")}

    row = conn.execute(
        """SELECT invoice_id, approval_status, COALESCE(is_posted,FALSE) AS is_posted,
                  COALESCE(posting_reference,'') AS posting_reference
           FROM public.AP_INVOICE_SUMMARY
           WHERE LOWER(file_sha256)=%s
           ORDER BY uploaded_at DESC NULLS LAST
           LIMIT 1""",
        (digest,),
    ).fetchone()
    if not row:
        return {"decision": "ALLOW"}

    status = str(row.get("approval_status") or "").upper()
    if status == "REVERSED" and not row.get("is_posted") and not row.get("posting_reference"):
        return {"decision": "ALLOW_REVERSED", "invoice_id": str(row.get("invoice_id") or ""), "reason": "Previously approved invoice was reversed and was not posted."}
    return {"decision": "REJECT", "invoice_id": str(row.get("invoice_id") or ""), "reason": "This invoice document is already registered."}
