from __future__ import annotations

import hashlib
import re
from pathlib import Path

ALLOWED_MIME_BY_EXT = {
    "pdf": {"application/pdf"},
    "jpg": {"image/jpeg"},
    "jpeg": {"image/jpeg"},
    "png": {"image/png"},
}


def safe_upload_name(filename: str) -> str:
    base = Path(filename or "invoice").name
    cleaned = re.sub(r"[^A-Za-z0-9._ -]", "_", base).strip(" ._")
    return cleaned[:180] or "invoice_upload"


def validate_upload(filename: str, mimetype: str) -> tuple[bool, str]:
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if ext not in ALLOWED_MIME_BY_EXT:
        return False, "Only PDF, JPG and PNG invoice files are accepted."
    if mimetype and mimetype not in ALLOWED_MIME_BY_EXT[ext]:
        return False, "The file extension and detected content type do not match."
    return True, "OK"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
