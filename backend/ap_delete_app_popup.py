"""Reusable VRYX AP delete-button application library.

This module owns the Delete/Remove API endpoints and serves the browser-side
button component from /api/delete-app.js. Dashboard screens should create
buttons through VryxAPDeleteApp.createButton() rather than implementing
independent deletion requests.
"""
from __future__ import annotations

from flask import Blueprint, Response, current_app, jsonify, request

from backend.ap_deletion import delete_selected_invoice, delete_selected_upload

bp = Blueprint("ap_delete_app", __name__)
BUILD = "SEQ164_AP_DELETE_APP_LIBRARY"

DELETE_BUTTON_JS = r'''(function (global) {
  "use strict";

  function showApprovedDeleteNotice() {
    const existing = document.getElementById('vryxApprovedDeleteNotice');
    if (existing) existing.remove();

    const overlay = document.createElement('div');
    overlay.id = 'vryxApprovedDeleteNotice';
    overlay.setAttribute('role', 'alertdialog');
    overlay.setAttribute('aria-modal', 'true');
    overlay.setAttribute('aria-label', 'Deletion blocked');
    overlay.style.cssText = [
      'position:fixed', 'inset:0', 'z-index:2147483000', 'display:flex',
      'align-items:center', 'justify-content:center', 'padding:20px',
      'background:rgba(0,0,0,.72)'
    ].join(';');

    const panel = document.createElement('div');
    panel.style.cssText = [
      'width:min(440px,100%)', 'box-sizing:border-box', 'padding:25px 24px 18px',
      'background:#090909', 'border:1px solid #b58b2a', 'border-radius:12px',
      'box-shadow:0 18px 60px rgba(0,0,0,.65)', 'color:#f5df9a',
      'font:600 17px/1.45 Arial,sans-serif', 'text-align:center'
    ].join(';');

    const message = document.createElement('div');
    message.textContent = 'Already Approved, Cannot be Deleted';
    const hint = document.createElement('div');
    hint.textContent = 'This message will close in 5 seconds. Press ESC to close now.';
    hint.style.cssText = 'margin-top:13px;color:#d4c18d;font:12px/1.5 Arial,sans-serif';
    panel.append(message, hint);
    overlay.append(panel);
    document.body.append(overlay);

    let closed = false;
    const close = () => {
      if (closed) return;
      closed = true;
      clearTimeout(timer);
      document.removeEventListener('keydown', onKeyDown, true);
      overlay.remove();
    };
    const onKeyDown = event => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        close();
      }
    };
    document.addEventListener('keydown', onKeyDown, true);
    const timer = setTimeout(close, 5000);
    panel.tabIndex = -1;
    panel.focus();
  }

  async function deleteRecord(item, button, options) {
    const opts = options || {};
    const registered = Boolean(item && item._registered);
    const approvalStatus = String(item && item.approval_status || '').trim().toUpperCase();
    if (registered && approvalStatus === 'APPROVED') {
      showApprovedDeleteNotice();
      return false;
    }
    const recordId = registered ? item.invoice_id : item && item.intake_id;
    if (!recordId) {
      (opts.toast || global.alert)('Delete was not started: the selected record has no unique ID.');
      return false;
    }
    if (button && button.dataset.deleteBusy === '1') return false;

    const displayName = item.invoice_number || item.original_filename || item.supplier_name || 'selected record';
    const promptText = opts.confirmText || (
      'PERMANENTLY DELETE ' + (registered ? 'THIS REGISTERED INVOICE?' : 'THIS PENDING UPLOAD?') + '\n' +
      displayName + '\n\nThe selected record and its exclusively linked PostgreSQL records, original document, TXT, CSV, Excel register row and approved copy (if any) will be removed. Audit history is retained. This cannot be undone.'
    );
    const confirmDelete = opts.confirm || global.confirm.bind(global);
    if (!confirmDelete(promptText)) return false;

    const originalLabel = opts.label || (registered ? 'Delete' : 'Remove');
    if (button) {
      button.dataset.deleteBusy = '1';
      button.disabled = true;
      button.textContent = opts.busyLabel || 'Deleting…';
    }

    try {
      if (typeof opts.api !== 'function') throw new Error('Delete API helper is unavailable.');
      const url = registered
        ? '/api/invoices/' + encodeURIComponent(recordId) + '/delete'
        : '/api/uploads/' + encodeURIComponent(recordId) + '/clear';
      const payload = registered
        ? await opts.api(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })
        : await opts.api(url, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ reason: opts.reason || 'Permanently deleted by AP reviewer' })
          });

      if (registered && payload.deleted !== true) {
        throw new Error(payload.error || 'The server did not confirm deletion of the registered invoice.');
      }
      if (!registered && (!payload.upload || payload.upload.processing_status !== 'DELETED')) {
        throw new Error(payload.error || payload.message || 'The server did not confirm deletion of the pending upload.');
      }

      let followUpWarning = '';
      if (typeof opts.verify === 'function') {
        try { await opts.verify(item, payload); }
        catch (verifyError) { followUpWarning = 'The server confirmed deletion, but the follow-up check needs attention: ' + verifyError.message; }
      }
      if (typeof opts.refresh === 'function') {
        try { await opts.refresh(item, payload); }
        catch (refreshError) {
          followUpWarning = [followUpWarning, 'The record was deleted, but the dashboard could not refresh: ' + refreshError.message].filter(Boolean).join(' ');
        }
      }

      const warnings = payload.cleanup_warnings || (payload.upload && payload.upload.cleanup_warnings) || [];
      if (warnings.length || followUpWarning) {
        (opts.toast || global.alert)('Delete request completed. ' + warnings.join('; ') + ' ' + followUpWarning);
      } else {
        (opts.toast || global.alert)('Deleted successfully: ' + displayName);
      }
      return true;
    } catch (error) {
      (opts.toast || global.alert)('DELETE FAILED: ' + (error && error.message ? error.message : String(error)));
      return false;
    } finally {
      if (button) {
        button.dataset.deleteBusy = '0';
        button.disabled = false;
        button.textContent = originalLabel;
      }
    }
  }

  function createButton(item, options) {
    const opts = options || {};
    const button = document.createElement('button');
    button.type = 'button';
    button.className = opts.className || 'recent-action-btn';
    button.textContent = opts.label || (item && item._registered ? 'Delete' : 'Remove');
    button.title = opts.title || 'Permanently delete this selected record and its exclusively linked data and files';
    if (opts.style) button.style.cssText = opts.style;
    button.addEventListener('click', function (event) {
      event.preventDefault();
      event.stopPropagation();
      deleteRecord(item, button, opts);
    });
    return button;
  }

  global.VryxAPDeleteApp = Object.freeze({
    build: 'SEQ164_AP_DELETE_APP_LIBRARY',
    createButton: createButton,
    deleteRecord: deleteRecord
  });
})(window);
'''


@bp.get("/api/delete-app.js")
def delete_app_script():
    response = Response(DELETE_BUTTON_JS, mimetype="application/javascript; charset=utf-8")
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@bp.post("/api/invoices/<invoice_id>/delete")
def delete_registered_invoice(invoice_id: str):
    try:
        result = delete_selected_invoice(invoice_id)
        return jsonify(result), 200
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 404
    except Exception as exc:
        current_app.logger.exception("Delete library could not remove registered invoice %s", invoice_id)
        return jsonify({"error": "Invoice deletion failed", "detail": str(exc)}), 503


@bp.post("/api/uploads/<intake_id>/clear")
def delete_pending_upload(intake_id: str):
    data = request.get_json(silent=True) or {}
    reason = str(data.get("reason") or "Permanently deleted by AP reviewer")[:500]
    try:
        result = delete_selected_upload(intake_id, reason)
        return jsonify({"message": result.get("message", "Pending upload deleted."), "upload": result}), 200
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except Exception as exc:
        current_app.logger.exception("Delete library could not remove pending upload %s", intake_id)
        return jsonify({"error": "Could not clear upload", "detail": str(exc)}), 503


def register_delete_app(app) -> None:
    """Register the reusable deletion API and its browser button library."""
    if not any(rule.endpoint.startswith("ap_delete_app.") for rule in app.url_map.iter_rules()):
        app.register_blueprint(bp)
