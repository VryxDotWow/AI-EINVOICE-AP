from __future__ import annotations
from datetime import datetime, timedelta, timezone
from threading import Lock
import secrets
import hashlib
import hmac
from flask import session

# Temporary local testing credential requested by the project owner.
# The plain-text password is not embedded in the application; verification uses a salted PBKDF2 hash.
_ACTION_PASSWORD_SALT = bytes.fromhex("7c2f9a6d4b1e83c0a5d7f9126e4b3c80")
_ACTION_PASSWORD_DIGEST = bytes.fromhex("653d4464031d0e55951f6c5152ad0d4ef741d31bf31acaa38da0ccf18820e055")


def _password_matches(candidate: str) -> bool:
    digest = hashlib.pbkdf2_hmac("sha256", str(candidate or "").encode("utf-8"),
                                 _ACTION_PASSWORD_SALT, 310000)
    return hmac.compare_digest(digest, _ACTION_PASSWORD_DIGEST)
_ALLOWED_ACTIONS = {"approve", "post_invoice", "undo_approval", "reverse_posting", "financial_correction", "clear_audit", "audit_view", "backup_invoice_data", "purge_invoice_data", "restore_invoice_data", "correct_expense_category", "approve_and_post"}
_ATTEMPTS: dict[str, tuple[int, datetime]] = {}
_LOCK = Lock()


def authorize(action: str, password: str, uses: int = 1) -> bool:
    action = str(action or "").strip().lower()
    if action not in _ALLOWED_ACTIONS:
        raise ValueError("Unsupported authorization action.")
    key = str(session.setdefault("_vryx_session_key", secrets.token_urlsafe(18)))
    now = datetime.now(timezone.utc)
    with _LOCK:
        count, started = _ATTEMPTS.get(key, (0, now))
        if now - started > timedelta(minutes=10):
            count, started = 0, now
        if count >= 5:
            raise ValueError("Too many incorrect password attempts. Wait 10 minutes and try again.")
        if not _password_matches(password):
            _ATTEMPTS[key] = (count + 1, started)
            return False
        _ATTEMPTS.pop(key, None)
    expires = (now + timedelta(minutes=5)).timestamp()
    grants = {action: {"uses": max(1, min(int(uses or 1), 250)), "expires": expires}}
    # A category correction is explicitly part of the pending approval flow.
    # The same administrator password authorizes one retry of the normal approve
    # endpoint; all financial/category/GL checks still execute there.
    if action == "correct_expense_category":
        grants["approve"] = {"uses": 1, "expires": expires}
    elif action == "approve_and_post":
        # One supervisor authorization funds both steps of the unified workflow.
        grants["approve"] = {"uses": max(1, min(int(uses or 1), 250)), "expires": expires}
        grants["post_invoice"] = {"uses": max(1, min(int(uses or 1), 250)), "expires": expires}
    session["_vryx_action_grants"] = grants
    return True


def consume(action: str) -> bool:
    grants = session.get("_vryx_action_grants", {})
    grant = grants.get(str(action)) if isinstance(grants, dict) else None
    if not grant or float(grant.get("expires", 0)) < datetime.now(timezone.utc).timestamp():
        session.pop("_vryx_action_grants", None)
        return False
    remaining = int(grant.get("uses", 0)) - 1
    if remaining <= 0:
        grants.pop(str(action), None)
    else:
        grant["uses"] = remaining
        grants[str(action)] = grant
    session["_vryx_action_grants"] = grants
    return True
