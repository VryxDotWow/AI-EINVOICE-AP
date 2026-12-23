from __future__ import annotations
import csv
from datetime import datetime, date
from pathlib import Path
from typing import Any
from uuid import UUID
from backend.ap_config import settings

TEXT_DIR = settings.DATA_DIR / "Extracted-Text"
CSV_DIR = settings.DATA_DIR / "Extracted-CSV"
TEXT_DIR.mkdir(parents=True, exist_ok=True)
CSV_DIR.mkdir(parents=True, exist_ok=True)

HEADER_COLUMNS = [
    "intake_id", "supplier_name", "supplier_trn", "invoice_number",
    "invoice_date", "transaction_date", "currency", "net_amount",
    "vat_rate_percent", "vat_amount", "total_amount", "extraction_method", "review_status"
]
ITEM_COLUMNS = [
    "intake_id", "line_number", "description", "quantity",
    "unit_price_incl_vat", "unit_price_excl_vat", "line_net_amount",
    "vat_rate_percent", "vat_amount", "line_total_incl_vat", "raw_line"
]


def artifact_paths(intake_id: str) -> dict[str, Path]:
    UUID(str(intake_id))
    stem = str(intake_id)
    return {
        "text": TEXT_DIR / f"{stem}.txt",
        "header_csv": CSV_DIR / f"{stem}_header.csv",
        "items_csv": CSV_DIR / f"{stem}_items.csv",
    }


def _date_iso(value: Any) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    raw = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%d %b %Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return raw


def _write_csv(path: Path, columns: list[str], row: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerow({key: row.get(key, "") for key in columns})


def write_text_artifact(intake_id: str, text: str) -> str:
    """Persist the complete extracted text as stage one, before any CSV parsing."""
    path = artifact_paths(intake_id)["text"]
    path.write_text(text, encoding="utf-8")
    return str(path)


def write_csv_artifacts(intake_id: str, result: dict[str, Any]) -> dict[str, str]:
    """Convert a previously saved TXT extraction into structured CSV datasets."""
    paths = artifact_paths(intake_id)
    f = result.get("fields", {})
    header = {
        "intake_id": intake_id,
        "supplier_name": f.get("supplier_name_candidate") or "",
        "supplier_trn": f.get("supplier_trn_candidate") or "",
        "invoice_number": f.get("invoice_number_candidate") or "",
        "invoice_date": _date_iso(f.get("invoice_date_candidate")),
        "transaction_date": _date_iso(f.get("transaction_date_candidate") or f.get("invoice_date_candidate")),
        "currency": f.get("currency_candidate") or "",
        "net_amount": f.get("net_amount_candidate") if f.get("net_amount_candidate") is not None else "",
        "vat_rate_percent": f.get("vat_rate_percent_candidate") if f.get("vat_rate_percent_candidate") is not None else "",
        "vat_amount": f.get("vat_amount_candidate") if f.get("vat_amount_candidate") is not None else "",
        "total_amount": f.get("total_amount_candidate") if f.get("total_amount_candidate") is not None else "",
        "extraction_method": result.get("method", ""),
        "review_status": "PENDING_HUMAN_REVIEW",
    }
    _write_csv(paths["header_csv"], HEADER_COLUMNS, header)
    with paths["items_csv"].open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=ITEM_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for item in result.get("items", []):
            writer.writerow({"intake_id": intake_id, **item})
    return {"header_csv": str(paths["header_csv"]), "items_csv": str(paths["items_csv"])}


def write_extraction_artifacts(intake_id: str, text: str, result: dict[str, Any]) -> dict[str, str]:
    paths = artifact_paths(intake_id)
    paths["text"].write_text(text, encoding="utf-8")
    f = result.get("fields", {})
    header = {
        "intake_id": intake_id,
        "supplier_name": f.get("supplier_name_candidate") or "",
        "supplier_trn": f.get("supplier_trn_candidate") or "",
        "invoice_number": f.get("invoice_number_candidate") or "",
        "invoice_date": _date_iso(f.get("invoice_date_candidate")),
        "transaction_date": _date_iso(f.get("transaction_date_candidate") or f.get("invoice_date_candidate")),
        "currency": f.get("currency_candidate") or "",
        "net_amount": f.get("net_amount_candidate") if f.get("net_amount_candidate") is not None else "",
        "vat_rate_percent": f.get("vat_rate_percent_candidate") if f.get("vat_rate_percent_candidate") is not None else "",
        "vat_amount": f.get("vat_amount_candidate") if f.get("vat_amount_candidate") is not None else "",
        "total_amount": f.get("total_amount_candidate") if f.get("total_amount_candidate") is not None else "",
        "extraction_method": result.get("method", ""),
        "review_status": "PENDING_HUMAN_REVIEW",
    }
    _write_csv(paths["header_csv"], HEADER_COLUMNS, header)
    items = result.get("items", [])
    items_path = paths["items_csv"]
    items_path.parent.mkdir(parents=True, exist_ok=True)
    with items_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=ITEM_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for item in items:
            writer.writerow({"intake_id": intake_id, **item})
    return {key: str(path) for key, path in paths.items()}


def write_reviewed_header_csv(intake_id: str, fields: dict[str, Any]) -> str:
    paths = artifact_paths(intake_id)
    row = {
        "intake_id": intake_id,
        "supplier_name": fields.get("supplier_name", ""),
        "supplier_trn": fields.get("supplier_trn", ""),
        "invoice_number": fields.get("invoice_number", ""),
        "invoice_date": _date_iso(fields.get("invoice_date", "")),
        "transaction_date": _date_iso(fields.get("transaction_date") or fields.get("invoice_date", "")),
        "currency": fields.get("currency", "AED"),
        "net_amount": fields.get("net_amount", ""),
        "vat_amount": fields.get("vat_amount", ""),
        "total_amount": fields.get("total_amount", ""),
        "extraction_method": "HUMAN_REVIEWED",
        "review_status": "APPROVED",
    }
    _write_csv(paths["header_csv"], HEADER_COLUMNS, row)
    return str(paths["header_csv"])


def write_reviewed_items_csv(intake_id: str, items: list[dict[str, Any]]) -> str:
    paths = artifact_paths(intake_id)
    path = paths["items_csv"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=ITEM_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        for index, item in enumerate(items, 1):
            writer.writerow({"intake_id": intake_id, "line_number": index, **item})
    return str(path)


def delete_extraction_artifacts(intake_id: str) -> list[str]:
    """Delete generated TXT and CSV artifacts for a cleared intake; preserve original upload."""
    removed: list[str] = []
    for key in ("header_csv", "items_csv", "text"):
        path = artifact_paths(intake_id)[key]
        try:
            path.unlink(missing_ok=True)
            removed.append(key)
        except OSError:
            # Raise so the caller can report cleanup failure instead of claiming success.
            raise
    return removed
