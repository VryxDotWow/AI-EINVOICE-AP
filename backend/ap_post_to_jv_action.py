"""Isolated POST TO JV action handler for VRYX AI E-Invoicing AP.

Place this file at: backend/ap_post_to_jv_action.py

The Flask route should delegate to execute_post_to_jv_action(); the existing
accounting engine (backend.ap_post_to_jv.post_invoice) remains unchanged.
This module does not connect to PostgreSQL itself and does not alter invoices.
"""
from __future__ import annotations

from typing import Any, Callable


class PostToJVActionError(Exception):
    """Expected authorization, identity, or setup failure for POST TO JV."""

    def __init__(self, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.status_code = status_code


def execute_post_to_jv_action(
    invoice_id: str,
    *,
    consume_authorization: Callable[[str], bool],
    current_user: Callable[[], dict[str, Any] | None],
    setup_status: Callable[[], dict[str, Any]],
    logger: Any = None,
) -> dict[str, Any]:
    """Authorize and execute one invoice's existing journal-posting function.

    Authorization is consumed once, before posting. The function then resolves
    the authenticated actor (or the legacy local-admin state only when initial
    owner setup is still required) and delegates all accounting checks and the
    balanced PostgreSQL transaction to backend.ap_post_to_jv.post_invoice.

    Returns the posting result. Raises PostToJVActionError for authorization or
    identity failures and preserves AccountingPostingError from the engine.
    """
    normalized_invoice_id = str(invoice_id or "").strip()
    if not normalized_invoice_id:
        raise PostToJVActionError("Invoice ID is required.", 400)

    # Keep the one-time action token check isolated to this action only.
    if not consume_authorization("post_invoice"):
        raise PostToJVActionError(
            "Posting authorization is required. Re-authorize and try again.", 401
        )

    actor_user = current_user()
    if actor_user:
        actor = str(
            actor_user.get("display_name") or actor_user.get("username") or ""
        ).strip()
        if not actor:
            raise PostToJVActionError(
                "A valid posting user could not be identified.", 401
            )
    else:
        # Legacy local-administrator mode is permitted only before the first
        # application owner is configured. It still requires the action token.
        try:
            setup = setup_status()
        except Exception as exc:
            if logger:
                logger.exception(
                    "Could not verify application user setup before AP posting"
                )
            raise PostToJVActionError(
                "Could not verify application user setup. Sign in and try again.",
                503,
            ) from exc

        if not setup.get("setup_required"):
            raise PostToJVActionError(
                "Please sign in before posting a journal voucher.", 401
            )
        actor = "Local Administrator"

    # Delayed import avoids circular imports and leaves the accounting engine
    # untouched. It remains responsible for approval, GL/VAT, company,
    # duplicate-posting, balance, GL and Trial Balance verification.
    from backend.ap_post_to_jv import post_invoice

    try:
        return post_invoice(normalized_invoice_id, actor)
    except Exception:
        if logger:
            logger.exception(
                "POST TO JV failed for invoice %s", normalized_invoice_id
            )
        raise


# Flask route integration (keep this route in ap_app.py):
#
# from backend.ap_post_to_jv_action import (
#     execute_post_to_jv_action, PostToJVActionError,
# )
#
# @app.post("/api/invoices/<invoice_id>/post-to-jv")
# def post_invoice_to_jv(invoice_id):
#     try:
#         result = execute_post_to_jv_action(
#             invoice_id,
#             consume_authorization=ap_action_security.consume,
#             current_user=ap_auth.current_user,
#             setup_status=ap_auth.setup_status,
#             logger=app.logger,
#         )
#         return jsonify({
#             "message": "Journal voucher posted to the General Ledger.",
#             "posting": result,
#         }), 200
#     except PostToJVActionError as exc:
#         return jsonify({"error": str(exc)}), exc.status_code
#     except AccountingPostingError as exc:
#         # Keep the existing app.py accounting-error audit handling here.
#         return jsonify({"error": str(exc)}), 400
#     except Exception as exc:
#         app.logger.exception("Could not post AP invoice %s to JV", invoice_id)
#         return jsonify({"error": "Could not post invoice to JV", "detail": str(exc)}), 503
