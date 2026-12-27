from __future__ import annotations
from datetime import datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID
from pathlib import Path
import re
import shutil
import hashlib
from backend.ap_config import settings
from backend.ap_db import get_connection
from backend.ap_artifacts import artifact_paths, write_reviewed_header_csv, write_reviewed_items_csv
from backend.ap_expense_classification_library import classify_expense_item, classify_expense_items_batch, resolve_category_gl_mapping


def _ensure_original_upload(intake, conn) -> Path:
    """Resolve the original invoice only inside Uploaded-Doc, restoring a byte-identical copy if available."""
    upload_root = settings.UPLOAD_DIR.resolve()
    raw_path = str(intake.get("local_storage_path") or "").strip()
    stored_path = Path(raw_path).expanduser() if raw_path else None
    original_name = Path(str(intake.get("original_filename") or "invoice")).name
    stored_name = stored_path.name if stored_path else ""
    source = stored_path.resolve() if stored_path else None

    if source and upload_root in source.parents and source.is_file():
        return source

    expected_sha256 = str(intake.get("file_sha256") or "").strip().lower()
    if not re.fullmatch(r"[a-f0-9]{64}", expected_sha256):
        raise ValueError(
            "The original uploaded document is missing from Uploaded-Doc and cannot be safely recovered because its SHA-256 fingerprint is unavailable."
        )

    project_root = Path(__file__).resolve().parents[1]
    search_roots = [
        project_root,
        settings.DATA_DIR.resolve(),
        project_root / "Uploaded-Doc",
        project_root / "data" / "Uploaded-Doc",
    ]
    candidates = []
    seen_roots = set()
    for root in search_roots:
        try:
            root = root.resolve()
            if root in seen_roots or not root.is_dir():
                continue
            seen_roots.add(root)
            for candidate in root.iterdir():
                if not candidate.is_file():
                    continue
                if candidate.name in {original_name, stored_name} or candidate.name.endswith("_" + original_name):
                    candidates.append(candidate)
        except OSError:
            continue

    recovered_source = None
    for candidate in candidates:
        try:
            digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
        except OSError:
            continue
        if digest == expected_sha256:
            recovered_source = candidate
            break

    if recovered_source is None:
        raise ValueError(
            "The original uploaded document is missing from Uploaded-Doc. Re-upload the original invoice PDF; approval was not completed."
        )

    upload_root.mkdir(parents=True, exist_ok=True)
    target = upload_root / recovered_source.name
    if target.exists():
        try:
            target_digest = hashlib.sha256(target.read_bytes()).hexdigest()
        except OSError:
            target_digest = ""
        if target_digest != expected_sha256:
            suffix = recovered_source.suffix
            target = upload_root / f"{recovered_source.stem}_{expected_sha256[:12]}{suffix}"

    if not target.exists():
        temporary = target.with_name(target.name + ".restore.tmp")
        shutil.copy2(recovered_source, temporary)
        temporary.replace(target)

    conn.execute(
        "UPDATE public.AP_UPLOAD_INTAKE_QUEUE SET local_storage_path=%s, updated_at=NOW() WHERE intake_id=%s",
        (str(target), intake["intake_id"]),
    )
    return target.resolve()


def _ensure_directory_path(path: Path) -> list[str]:
    """Create a directory path, preserving any file that blocks a required folder.

    A conflicting file is renamed beside its original location rather than
    deleted or overwritten. Returned paths identify the preserved files.
    """
    path = Path(path)
    if not path.is_absolute():
        path = path.resolve()

    current = Path(path.anchor)
    preserved_conflicts: list[str] = []
    for part in path.parts[1:]:
        current = current / part
        if current.exists() and not current.is_dir():
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            preserved = current.with_name(f"{current.name}.file-conflict-{stamp}")
            suffix = 1
            while preserved.exists():
                preserved = current.with_name(
                    f"{current.name}.file-conflict-{stamp}-{suffix}"
                )
                suffix += 1
            current.rename(preserved)
            preserved_conflicts.append(str(preserved))

        if not current.exists():
            current.mkdir()

        if not current.is_dir():
            raise NotADirectoryError(
                f"Required directory path is blocked by a non-directory entry: {current}"
            )

    return preserved_conflicts


def _date(value: str | None):
    if not value:
        return None
    value = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%y", "%d/%m/%y", "%d-%b-%Y", "%d %b %Y", "%d-%b-%y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise ValueError("Invoice date is not recognized. Please enter YYYY-MM-DD.")


def _normalize_payment_method(value: str | None, method_text: str | None = None, category: str | None = None) -> str:
    """Return the canonical payment_method value stored on AP_INVOICE_SUMMARY.

    Keep the original wording in payment_method_text; this field is the
    normalized machine-readable method used by downstream accounting logic.
    """
    raw = str(value or "").strip().upper().replace("-", "_").replace(" ", "_")
    text = str(method_text or "").strip().upper()
    cat = str(category or "").strip().upper()
    combined = f"{raw} {text} {cat}"

    if raw in {"CASH", "CASH_PAYMENT"} or re.search(r"\bCASH\b", text) or cat in {"CASH", "CASH PAYMENT"}:
        return "CASH"
    if raw in {"DEBIT_CARD", "DEBIT"} or "DEBIT CARD" in combined or cat == "DEBIT CARD":
        return "DEBIT_CARD"
    if raw in {"CREDIT_CARD", "CREDIT"} or "CREDIT CARD" in combined or any(x in combined for x in ("VISA", "MASTERCARD", "MASTER CARD", "AMERICAN EXPRESS", "AMEX")) or cat == "CREDIT CARD":
        return "CREDIT_CARD"
    if raw in {"PREPAID_CARD", "PREPAID"} or "PREPAID" in combined:
        return "PREPAID_CARD"
    if raw in {"BANK_TRANSFER", "BANK", "CASH_IN_BANK"} or "BANK TRANSFER" in combined or cat == "CASH IN BANK":
        return "BANK_TRANSFER"
    if raw in {"CHECK", "CHEQUE"} or re.search(r"\b(CHECK|CHEQUE)\b", combined):
        return "CHECK"
    if raw in {"OTHER", "OTHERS"} or cat == "OTHERS":
        return "OTHERS"
    return "UNKNOWN"


def _normalize_payment_category(value: str | None, method_text: str | None = None) -> str:
    raw = str(value or "").strip().upper().replace("_", " ").replace("-", " ")
    method = str(method_text or "").strip().upper()
    if raw in {"CASH","CASH PAYMENT"} or "CASH" == method:
        return "Cash"
    if raw in {"CREDIT CARD","CREDIT","CARD CREDIT"} or ("CREDIT" in method and ("VISA" in method or "MASTER" in method or "CARD" in method)):
        return "Credit Card"
    if raw in {"PREPAID CARD","PREPAID"} or "PREPAID" in method:
        return "Prepaid Card"
    if raw in {"CASH IN BANK","BANK TRANSFER","DEBIT CARD","BANK","CASH IN BANK / DEBIT"} or "DEBIT" in method or "BANK TRANSFER" in method:
        return "Cash in Bank"
    if raw in {"UNKNOWN","NOT KNOWN",""}:
        return "UNKNOWN"
    return "UNKNOWN"


def _validate_approval_amounts(net: Decimal, vat: Decimal, total: Decimal, document_type: str) -> None:
    """Validate invoice or credit-note amounts without losing source signs."""
    is_credit_note = str(document_type or "TAX_INVOICE").strip().upper() == "TAX_CREDIT_NOTE"
    if is_credit_note:
        # Some existing saved-TXT records preserve the source's negative signs,
        # while legacy-normalized credit-note records already carry positive
        # return magnitudes. Accept either consistent convention, never a mix.
        if total == 0:
            raise ValueError("Credit note total must be greater than zero in magnitude.")
        nonzero_signs = {1 if value > 0 else -1 for value in (net, vat, total) if value != 0}
        if len(nonzero_signs) > 1:
            raise ValueError("Credit note net, VAT and total must use consistent source signs.")
        if abs(vat) > abs(total):
            raise ValueError("Credit note VAT cannot exceed the credit note total.")
        if abs((net + vat) - total) > Decimal("0.02"):
            raise ValueError("Credit note totals do not balance: net amount + VAT must equal credit note total (within AED 0.02).")
        return
    if total < 0 or vat < 0 or vat > total:
        raise ValueError("Amounts are invalid. VAT cannot be negative or exceed the invoice total.")
    if net < 0 or abs((net + vat) - total) > Decimal("0.02"):
        raise ValueError("Invoice totals do not balance: net amount + VAT must equal total amount (within AED 0.02).")



def _recover_header_amounts_from_txt(text: str) -> dict[str, Decimal]:
    """Recover explicitly labelled subtotal, VAT and total from saved TXT."""
    lines = [re.sub(r"\s+", " ", line).strip() for line in str(text or "").splitlines()]
    found: dict[str, Decimal] = {}
    labels = {
        "SUBTOTAL": "net_amount",
        "VAT": "vat_amount",
        "TOTAL": "total_amount",
        "GRAND TOTAL": "total_amount",
    }
    for index, line in enumerate(lines):
        key = labels.get(line.upper().strip().rstrip(":"))
        if not key or key in found:
            continue
        for candidate in lines[index + 1:index + 4]:
            match = re.search(
                r"(?<![A-Z0-9])(?:AED|د\.?إ)?\s*(-?[0-9][0-9,]*\.\d{2})(?![0-9])",
                candidate, re.I
            )
            if match:
                try:
                    found[key] = Decimal(match.group(1).replace(",", ""))
                except InvalidOperation:
                    pass
                break
    return found


def _extract_invoice_detail_rows_from_txt(text: str, header_net: Decimal, header_vat: Decimal, header_total: Decimal) -> list[dict]:
    """Recover a clearly tabular invoice detail row from the saved TXT at review stage.

    This is a review-stage fallback only; it does not alter OCR or the TXT-first
    extraction pipeline. It accepts the vertical column layout emitted by the
    PDF text extractor when the item parser returned an empty JSON array.
    """
    lines = [re.sub(r"\s+", " ", x).strip() for x in str(text or "").splitlines()]
    try:
        start = next(i for i, line in enumerate(lines) if line.upper() == "INVOICE DETAILS")
    except StopIteration:
        return []
    end = next((i for i in range(start + 1, len(lines))
                if re.match(r"^(?:SIX THOUSAND|PAYMENT INFORMATION|BANK\b)", lines[i], re.I)), len(lines))
    section = lines[start + 1:end]
    # Locate the quantity/unit-price/subtotal/VAT sequence following a description.
    number = re.compile(r"^[\d,]+(?:\.\d{1,4})?$")
    # Saved TXT may contain VAT either with an explicit rate, e.g. 300.00 (5%),
    # or as a plain amount on its own line, e.g. 2,950.00. The latter is the
    # layout emitted for invoice 1007; infer the rate from the line amounts.
    vat_line = re.compile(
        r"^(?P<vat>[\d,]+\.\d{2})(?:\s*\((?P<rate>\d+(?:\.\d+)?)%\))?$",
        re.I,
    )
    for i, description in enumerate(section):
        if not description or description.lower() in {"description", "qty", "unit price (aed)", "subtotal (aed)", "vat"}:
            continue
        if i + 4 >= len(section):
            continue
        qty_s, unit_s, net_s, vat_s = section[i+1:i+5]
        if not number.fullmatch(qty_s) or not number.fullmatch(unit_s) or not number.fullmatch(net_s):
            continue
        vm = vat_line.fullmatch(vat_s)
        if not vm:
            continue
        try:
            qty = Decimal(qty_s.replace(",", ""))
            unit = Decimal(unit_s.replace(",", ""))
            line_net = Decimal(net_s.replace(",", ""))
            line_vat = Decimal(vm.group("vat").replace(",", ""))
            rate_text = vm.group("rate")
            rate = Decimal(rate_text) if rate_text else (
                (line_vat / line_net * Decimal("100")).quantize(Decimal("0.01"))
                if line_net > 0 else Decimal("0")
            )
        except (InvalidOperation, ZeroDivisionError):
            continue
        line_total = line_net + line_vat
        if qty <= 0 or abs(line_net - (qty * unit)) > Decimal("0.02"):
            continue
        if (abs(line_net-header_net) > Decimal("0.02") or
            abs(line_vat-header_vat) > Decimal("0.02") or
            abs(line_total-header_total) > Decimal("0.02")):
            continue
        return [{
            "description": description, "quantity": qty,
            "unit_price_excl_vat": unit, "unit_price_incl_vat": None,
            "line_net_amount": line_net, "vat_rate_percent": rate,
            "vat_amount": line_vat, "line_total_incl_vat": line_total,
            "raw_line": " | ".join(section[i:i+5]),
        }]
    return []

def approve_intake(intake_id: str, fields: dict, actor: str = "LOCAL_USER"):
    try:
        UUID(intake_id)
    except ValueError:
        raise ValueError("Invalid intake reference.")
    # The dashboard's quick-APPROVE action intentionally submits an empty JSON
    # body. Hydrate omitted review values from the saved TXT-first extraction
    # before validating, rather than rejecting every quick approval as blank.
    with get_connection() as intake_conn:
        approval_intake = intake_conn.execute(
            "SELECT extraction_result FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s",
            (intake_id,),
        ).fetchone()
    if not approval_intake:
        raise ValueError("Upload was not found.")
    approval_extraction = approval_intake.get("extraction_result") or {}
    approval_fields = approval_extraction.get("fields", {}) if isinstance(approval_extraction, dict) else {}
    fields = dict(fields or {})
    supplier = str(fields.get("supplier_name") or approval_fields.get("supplier_name_candidate") or "").strip()
    invoice_no = str(fields.get("invoice_number") or approval_fields.get("invoice_number_candidate") or "").strip()
    invoice_date = _date(fields.get("invoice_date") or approval_fields.get("invoice_date_candidate"))
    transaction_date = _date(fields.get("transaction_date") or approval_fields.get("transaction_date_candidate")) or invoice_date
    total_value = fields.get("total_amount")
    if total_value in (None, ""):
        total_value = approval_fields.get("total_amount_candidate")
    vat_value = fields.get("vat_amount")
    if vat_value in (None, ""):
        vat_value = approval_fields.get("vat_amount_candidate", 0)
    if not supplier or not invoice_no:
        raise ValueError("Supplier and invoice number are missing from the saved TXT extraction. Open the review form and complete them before approval.")
    # Recover only explicit labelled amounts from the saved TXT when Stage 2
    # stored missing/zero candidates. Normal approval validation still applies.
    txt_path = artifact_paths(intake_id)["text"]
    saved_txt = txt_path.read_text(encoding="utf-8", errors="replace") if txt_path.is_file() else ""
    txt_amounts = _recover_header_amounts_from_txt(saved_txt)
    if total_value in (None, "", 0, 0.0, "0", "0.00") and "total_amount" in txt_amounts:
        total_value = txt_amounts["total_amount"]
    if vat_value in (None, "", 0, 0.0, "0", "0.00") and "vat_amount" in txt_amounts:
        vat_value = txt_amounts["vat_amount"]
    try:
        total = Decimal(str(total_value))
        vat = Decimal(str(vat_value or 0))
    except (InvalidOperation, TypeError):
        raise ValueError("Enter valid numeric total and VAT amounts.")
    document_type = str(fields.get("document_type") or fields.get("document_type_candidate") or approval_fields.get("document_type_candidate") or "TAX_INVOICE").strip().upper()
    if document_type not in {"TAX_INVOICE", "TAX_CREDIT_NOTE", "RECEIPT", "OTHER"}:
        raise ValueError("Unsupported document type for approval.")
    trn = str(fields.get("supplier_trn") or "").strip() or None
    net_value = fields.get("net_amount")
    if net_value in (None, ""):
        net_value = approval_fields.get("net_amount_candidate")
    if net_value in (None, "", 0, 0.0, "0", "0.00") and "net_amount" in txt_amounts:
        net_value = txt_amounts["net_amount"]
    if net_value in (None, ""):
        net_value = total - vat
    try:
        net = Decimal(str(net_value))
    except (InvalidOperation, TypeError):
        raise ValueError("Enter a valid net amount.")
    _validate_approval_amounts(net, vat, total, document_type)
    items = fields.get("items") or []
    if not isinstance(items, list):
        raise ValueError("Invoice items must be supplied as a list.")
    # The worker classifies the TXT-derived item rows at Stage 2. Keep those
    # classifications when the review form submits only edited numeric fields.
    with get_connection() as extraction_conn:
        saved_intake = extraction_conn.execute(
            "SELECT extraction_result FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s",
            (intake_id,),
        ).fetchone()
        staged_items = extraction_conn.execute(
            """SELECT item_description,raw_line,expense_category_id,expense_category,
                      category_confidence,classification_status,classification_source,
                      matched_rule,gl_code,gl_description,gl_approval_status
               FROM public.AP_UPLOAD_INTAKE_ITEMS
               WHERE intake_id=%s ORDER BY line_number""",
            (intake_id,),
        ).fetchall()
    saved_extraction = (saved_intake or {}).get("extraction_result") or {}
    saved_items = saved_extraction.get("items", []) if isinstance(saved_extraction, dict) else []
    def _item_key(value):
        return re.sub(r"[^a-z0-9]+", " ", str(value or "").casefold()).strip()
    saved_classifications = {
        _item_key(x.get("item_description")): dict(x)
        for x in staged_items if x.get("item_description")
    }
    # Older intake records without the new staging table data can still use
    # classifications embedded in their saved TXT-derived extraction result.
    for saved_item in saved_items:
        if isinstance(saved_item, dict) and saved_item.get("description"):
            saved_classifications.setdefault(_item_key(saved_item.get("description")), saved_item)
    # Bulk approval may be submitted without a rendered review form. In that
    # case, hydrate line items from the saved TXT-first OCR extraction rather
    # than silently registering an invoice header with zero AP_INVOICE_ITEMS.
    if not items:
        items = saved_items
    normalized_items = []
    for index, item in enumerate(items, 1):
        if not isinstance(item, dict):
            continue
        description = str(item.get("description") or "").strip()
        if not description:
            continue
        def dec(key):
            value = item.get(key)
            return Decimal(str(value)) if value not in (None, "") else None
        try:
            quantity = dec("quantity")
            unit_price = dec("unit_price_excl_vat")
            unit_price_incl = dec("unit_price_incl_vat")
            line_net = dec("line_net_amount")
            vat_rate = dec("vat_rate_percent")
            item_vat = dec("vat_amount")
            line_total = dec("line_total_incl_vat")
        except (InvalidOperation, TypeError):
            raise ValueError(f"Invoice item {index} contains an invalid number.")
        saved_classification = saved_classifications.get(_item_key(description), {})
        normalized_items.append({
            "description": description, "quantity": quantity,
            "unit_price_incl_vat": unit_price_incl, "unit_price_excl_vat": unit_price,
            "line_net_amount": line_net, "vat_rate_percent": vat_rate,
            "vat_amount": item_vat, "line_total_incl_vat": line_total,
            "raw_line": str(item.get("raw_line") or saved_classification.get("raw_line") or ""),
            "expense_category_id": saved_classification.get("expense_category_id"),
            "expense_category": saved_classification.get("expense_category"),
            "category_confidence": saved_classification.get("category_confidence", 0),
            "classification_status": saved_classification.get("classification_status"),
            "classification_source": saved_classification.get("classification_source"),
            "matched_rule": saved_classification.get("matched_rule"),
            "gl_code": saved_classification.get("gl_code"),
            "gl_description": saved_classification.get("gl_description"),
            "gl_approval_status": saved_classification.get("gl_approval_status"),
        })
    with get_connection() as conn:
        intake = conn.execute(
            """SELECT * FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s FOR UPDATE""",
            (intake_id,),
        ).fetchone()
        if not intake:
            raise ValueError("Upload was not found.")
        if intake["processing_status"] != "PENDING_REVIEW":
            raise ValueError(f"This upload cannot be saved from status {intake['processing_status']}.")
        # Restore a deployment-lost source only from a byte-identical candidate.
        # The stored SHA-256 must match before any approval records are created.
        source_path = _ensure_original_upload(intake, conn)
        intake = dict(intake)
        intake["local_storage_path"] = str(source_path)
        # Use the saved TXT extraction as the authoritative fallback when the
        # review form did not populate a date. The TXT was parsed in Stage 2.
        extraction = intake.get("extraction_result") or {}
        extracted_fields = extraction.get("fields", {}) if isinstance(extraction, dict) else {}
        # If the TXT parser saved a header but no item JSON, recover a line only
        # when the printed invoice-detail columns reconcile exactly to the header.
        if not normalized_items:
            recovered = _extract_invoice_detail_rows_from_txt(
                intake.get("extracted_text") or "", net, vat, total
            )
            for recovered_item in recovered:
                normalized_items.append({
                    "description": recovered_item["description"],
                    "quantity": recovered_item["quantity"],
                    "unit_price_incl_vat": recovered_item["unit_price_incl_vat"],
                    "unit_price_excl_vat": recovered_item["unit_price_excl_vat"],
                    "line_net_amount": recovered_item["line_net_amount"],
                    "vat_rate_percent": recovered_item["vat_rate_percent"],
                    "vat_amount": recovered_item["vat_amount"],
                    "line_total_incl_vat": recovered_item["line_total_incl_vat"],
                    "raw_line": recovered_item["raw_line"],
                })
        if not normalized_items:
            raise ValueError(
                "Invoice line items could not be recovered from the saved TXT. "
                "Review the original invoice details and enter the line items before approval."
            )
        # Approval must not create an APPROVED invoice header when a line has
        # no approved category-to-GL allocation. Classify here, before the
        # invoice header is inserted, and carry the result into the item rows.
        # Re-evaluate the mandatory fruit/nut policy even when the intake row
        # already contains a stale category/status from an earlier classifier.
        # Only this explicit policy may override a previously saved category;
        # all other approved/manual classifications remain untouched.
        policy_classifications = {}
        for item in normalized_items:
            policy_result = classify_expense_item(conn, item["description"])
            from backend.ap_expense_classification_library import _is_fruit_item, _is_nut_item
            if _is_fruit_item(item["description"]) or _is_nut_item(item["description"]):
                if (policy_result or {}).get("source") != "FOOD_SUPPLIES_PRODUCE_POLICY":
                    raise ValueError(
                        "Food Supplies category is missing or inactive. "
                        "Activate the Food Supplies category before approving fruit or nut items."
                    )
                policy_classifications[id(item)] = policy_result

        missing_classification_items = [
            item for item in normalized_items
            if id(item) not in policy_classifications
            and (not item.get("expense_category_id") or not item.get("expense_category"))
        ]
        missing_classifications = iter(
            classify_expense_items_batch(conn, missing_classification_items)
        ) if missing_classification_items else iter(())
        for item in normalized_items:
            classification = policy_classifications.get(id(item))
            if classification is None and (
                not item.get("expense_category_id") or not item.get("expense_category")
            ):
                classification = next(missing_classifications, {})

            if classification and classification.get("source") == "FOOD_SUPPLIES_PRODUCE_POLICY":
                # Replace stale category and status, not just empty fields.
                item["expense_category_id"] = classification.get("expense_category_id")
                item["expense_category"] = classification.get("expense_category")
                item["category_confidence"] = classification.get("confidence", 100)
                item["classification_status"] = classification.get("classification_status", "AUTO_CLASSIFIED")
                item["classification_source"] = classification.get("source")
                item["matched_rule"] = classification.get("matched_rule")
                item["gl_code"] = classification.get("gl_code")
                item["gl_description"] = classification.get("gl_description")
                item["gl_approval_status"] = classification.get("gl_approval_status", "NOT_PROPOSED")
            else:
                item["expense_category_id"] = item.get("expense_category_id") or (classification or {}).get("expense_category_id")
                item["expense_category"] = item.get("expense_category") or (classification or {}).get("expense_category")
                item["category_confidence"] = item.get("category_confidence", (classification or {}).get("confidence", 0))
                item["classification_status"] = (
                    "AUTO_CLASSIFIED"
                    if item.get("expense_category_id") or (classification or {}).get("expense_category_id")
                    else (classification or {}).get("classification_status") or "NEEDS_REVIEW"
                )
                item["classification_source"] = item.get("classification_source") or (classification or {}).get("source") or "APPROVAL_REVIEW"
                item["matched_rule"] = item.get("matched_rule") or (classification or {}).get("matched_rule")
                item["gl_code"] = item.get("gl_code") or (classification or {}).get("gl_code")
                item["gl_description"] = item.get("gl_description") or (classification or {}).get("gl_description")
                item["gl_approval_status"] = item.get("gl_approval_status") or (classification or {}).get("gl_approval_status") or "NOT_PROPOSED"
            # Resolve GL mapping for existing and newly classified invoice lines.
            # Only confidently classified categories can trigger automatic mapping approval.
            if item.get("expense_category_id") and item.get("expense_category"):
                gl_resolution = resolve_category_gl_mapping(
                    conn,
                    item.get("expense_category_id"),
                    item.get("expense_category"),
                    item.get("classification_status") or "AUTO_CLASSIFIED",
                )
                item["gl_code"] = gl_resolution.get("gl_code") or item.get("gl_code")
                item["gl_description"] = gl_resolution.get("gl_description") or item.get("gl_description")
                item["gl_approval_status"] = gl_resolution.get("gl_approval_status") or item.get("gl_approval_status") or "NOT_PROPOSED"
                item["gl_mapping_auto_approved"] = gl_resolution.get("gl_mapping_auto_approved", False)

            if not item.get("expense_category_id") or not item.get("expense_category"):
                raise ValueError(
                    f"No expense category was selected for '{item['description']}'. The LLM must return a valid category before approval."
                )
            if not item.get("gl_code") or item.get("gl_approval_status") != "APPROVED":
                raise ValueError(
                    f"No approved GL mapping exists for category '{item.get('expense_category') or 'Unclassified'}' on line '{item['description']}'. Approval is blocked."
                )
        invoice_date = invoice_date or _date(extracted_fields.get("invoice_date_candidate"))
        transaction_date = transaction_date or _date(extracted_fields.get("transaction_date_candidate")) or invoice_date
        supplier = supplier or str(extracted_fields.get("supplier_name_candidate") or "").strip()
        invoice_no = invoice_no or str(extracted_fields.get("invoice_number_candidate") or "").strip()
        if not invoice_date:
            raise ValueError("Invoice date is missing from the review form and saved TXT extraction. Verify the original invoice date.")
        if not supplier or not invoice_no:
            raise ValueError("Supplier and invoice number are required before saving.")
        prior = conn.execute(
            """SELECT invoice_id FROM public.AP_INVOICE_AUDIT_LOG
               WHERE event_type='INVOICE_APPROVED_AND_SAVED'
                 AND event_details->>'intake_id'=%s
               ORDER BY created_at DESC LIMIT 1""", (intake_id,)
        ).fetchone()
        prior_invoice_id = prior["invoice_id"] if prior else None
        # Avoid nullable UUID bind parameters in an IS NULL predicate. Some
        # PostgreSQL/driver combinations cannot infer a NULL parameter type in
        # prepared statements; build the exclusion predicate only when present.
        duplicate_sql = """SELECT invoice_id FROM public.AP_INVOICE_SUMMARY
               WHERE COALESCE(deleted_flag,'N')<>'X'
                 AND (file_sha256=%s::text OR (lower(coalesce(supplier_name,''))=lower(%s::text)
                 AND lower(coalesce(invoice_number,''))=lower(%s::text) AND invoice_date=%s::date))"""
        duplicate_params = [intake["file_sha256"], supplier, invoice_no, invoice_date]
        if prior_invoice_id:
            duplicate_sql += " AND invoice_id<>%s::uuid"
            duplicate_params.append(str(prior_invoice_id))
        duplicate_sql += " LIMIT 1"
        duplicates = conn.execute(duplicate_sql.replace(" LIMIT 1", ""), tuple(duplicate_params)).fetchall()
        if duplicates:
            from backend.ap_upload import is_invoice_reversed_posted
            # Every matching historical invoice must be safely reversed. If even
            # one matching record is still active/unreversed, approval is blocked.
            unreversed_match = next(
                (row for row in duplicates
                 if not is_invoice_reversed_posted(conn, row["invoice_id"])),
                None,
            )
            if unreversed_match:
                raise ValueError("Possible duplicate detected. This invoice was not saved. Check the existing invoice register first.")
        # Preserve payment evidence extracted from the saved TXT unless the reviewer
        # explicitly supplied an override. Method, category and settlement are separate.
        payment_method_text = fields.get("payment_method_text") or extracted_fields.get("payment_method_text_candidate")
        raw_payment_category = fields.get("payment_category") or extracted_fields.get("payment_category_candidate") or "UNKNOWN"
        payment_category = _normalize_payment_category(raw_payment_category, payment_method_text)
        # Persist the normalized method in its own existing database column.
        # Do not infer settlement from the method: CASH is a method, not proof
        # that the invoice has been paid.
        payment_method = _normalize_payment_method(
            fields.get("payment_method"), payment_method_text, payment_category
        )
        payment_status = str(fields.get("payment_status") or extracted_fields.get("payment_status_candidate") or "NOT_VERIFIED").strip().upper()
        cash_tendered = fields.get("cash_tendered") or extracted_fields.get("cash_tendered_candidate")
        change_returned = fields.get("change_returned") or extracted_fields.get("change_returned_candidate")
        payment_evidence = fields.get("payment_evidence_text") or extracted_fields.get("payment_evidence_text_candidate")
        payment_reasoning = fields.get("payment_reasoning") or extracted_fields.get("payment_reasoning_candidate")
        payment_review_required = bool(fields.get("payment_review_required", extracted_fields.get("payment_review_required", False)))
        payment_provider = str(fields.get("payment_provider") or extracted_fields.get("payment_provider_candidate") or "").strip() or None
        card_network = str(fields.get("card_network") or extracted_fields.get("card_network_candidate") or "").strip().upper() or None
        card_type = str(fields.get("card_type") or extracted_fields.get("card_type_candidate") or "").strip().upper() or None
        masked_card_number = str(fields.get("masked_card_number") or extracted_fields.get("masked_card_number_candidate") or "").strip() or None
        if masked_card_number and not re.search(r"[*xX•]", masked_card_number):
            raise ValueError("Card number must be masked. Do not enter a full card number.")
        # UAE AP base-currency fallback: the database column is NOT NULL and
        # domestic invoices often omit an explicit currency label in OCR text.
        # Preserve any currency explicitly selected by the reviewer or detected
        # from the saved OCR TXT; use AED only when no currency was supplied.
        # A detected non-AED currency is never overwritten by this fallback.
        currency_evidence = (
            extracted_fields.get("currency_candidate")
            or fields.get("currency")
            or ""
        )
        currency = str(currency_evidence).strip().upper() or "AED"
        foreign_currency = str(
            fields.get("foreign_currency")
            or extracted_fields.get("foreign_currency_candidate")
            or (currency if currency != "AED" else "")
        ).strip().upper() or None
        foreign_amount_raw = fields.get("foreign_amount") or extracted_fields.get("foreign_amount_candidate")
        forex_rate_raw = fields.get("forex_rate") or extracted_fields.get("forex_rate_candidate")
        forex_rate_date = _date(fields.get("forex_rate_date") or extracted_fields.get("forex_rate_date_candidate")) if (fields.get("forex_rate_date") or extracted_fields.get("forex_rate_date_candidate")) else None
        forex_rate_source = str(fields.get("forex_rate_source") or extracted_fields.get("forex_rate_source_candidate") or "").strip() or None
        foreign_amount = Decimal(str(foreign_amount_raw)) if foreign_amount_raw not in (None, "") else (total if foreign_currency else None)
        forex_rate = Decimal(str(forex_rate_raw)) if forex_rate_raw not in (None, "") else None
        aed_equivalent = (foreign_amount * forex_rate).quantize(Decimal("0.01")) if foreign_currency and forex_rate and forex_rate > 0 else (total if currency == "AED" else None)
        if forex_rate is not None and forex_rate <= 0:
            raise ValueError("Forex rate must be greater than zero.")
        # Re-approval creates a new approved invoice row. The prior reversed row
        # remains soft-hidden with its original items/audit links intact.
        row = conn.execute(
            """INSERT INTO public.AP_INVOICE_SUMMARY
               (supplier_name,supplier_trn,invoice_number,invoice_date,transaction_date,
                subtotal,vat_amount,total_amount,original_filename,mime_type,file_size_bytes,
                file_sha256,local_storage_path,processing_status,is_verified,is_processed,deleted_flag,
                approval_status,approved_at,approved_by_label,pending,posted,
                payment_method_text,payment_method,payment_category,payment_status,cash_tendered,change_returned,
                payment_evidence_text,payment_reasoning,payment_review_required,
                payment_provider,card_network,card_type,masked_card_number,
                currency,foreign_currency,foreign_amount,forex_rate,forex_rate_date,forex_rate_source,aed_equivalent)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'PROCESSED',TRUE,TRUE,'N',
                       'APPROVED',NOW(),%s,FALSE,FALSE,
                       %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               RETURNING invoice_id,supplier_name,invoice_number,invoice_date,total_amount,vat_amount,processing_status""",
            (supplier,trn,invoice_no,invoice_date,transaction_date,net,vat,total,
             intake["original_filename"],intake["mime_type"],intake["file_size_bytes"],
             intake["file_sha256"],intake["local_storage_path"],actor,payment_method_text,payment_method,payment_category,
             payment_status,cash_tendered,change_returned,payment_evidence,payment_reasoning,payment_review_required,
             payment_provider,card_network,card_type,masked_card_number,
             currency,foreign_currency,foreign_amount,forex_rate,forex_rate_date,forex_rate_source,aed_equivalent),
        ).fetchone()
        write_reviewed_header_csv(intake_id, {
            "supplier_name": supplier, "supplier_trn": trn or "", "invoice_number": invoice_no,
            "invoice_date": str(invoice_date), "transaction_date": str(transaction_date),
            "net_amount": str(net), "vat_amount": str(vat), "total_amount": str(total),
        })
        write_reviewed_items_csv(intake_id, [{
            "description": item["description"], "quantity": item["quantity"] or "",
            "unit_price_incl_vat": item["unit_price_incl_vat"] or "",
            "unit_price_excl_vat": item["unit_price_excl_vat"] or "",
            "line_net_amount": item["line_net_amount"] or "",
            "vat_rate_percent": item["vat_rate_percent"] or "", "vat_amount": item["vat_amount"] or "",
            "line_total_incl_vat": item["line_total_incl_vat"] or "", "raw_line": item["raw_line"],
        } for item in normalized_items])
        for item in normalized_items:
            classification = None
            if not item.get("expense_category_id") or not item.get("expense_category"):
                classification = classify_expense_item(conn, item["description"])
            category_id = item.get("expense_category_id") or (classification or {}).get("expense_category_id")
            category_name = item.get("expense_category") or (classification or {}).get("expense_category") or "General Expense"
            category_confidence = item.get("category_confidence", 0)
            classification_status = item.get("classification_status") or (classification or {}).get("classification_status") or "NEEDS_REVIEW"
            classification_source = item.get("classification_source") or (classification or {}).get("source") or "APPROVAL_FALLBACK"
            matched_rule = item.get("matched_rule") or (classification or {}).get("matched_rule")
            gl_code = item.get("gl_code") or (classification or {}).get("gl_code")
            gl_description = item.get("gl_description") or (classification or {}).get("gl_description")
            gl_approval_status = item.get("gl_approval_status") or (classification or {}).get("gl_approval_status") or "NOT_PROPOSED"
            product_identification_status = (
                "IDENTIFIED_BY_RULE" if classification_status == "AUTO_CLASSIFIED" else "UNIDENTIFIED"
            )
            inserted_item = conn.execute(
                """INSERT INTO public.AP_INVOICE_ITEMS
                   (invoice_id, supplier_name, supplier_trn, transaction_date, item_description,
                    quantity, unit_price, vat_rate, vat_amount, line_total,
                    expense_category_id, expense_category, suggested_category, category_confidence,
                    product_identification_status, classification_status,
                    business_purpose_status, gl_code, gl_description, gl_approval_status)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                           %s,%s,'PENDING_REVIEW',%s,%s,%s)
                   RETURNING invoice_item_id""",
                (row["invoice_id"], supplier, trn, transaction_date, item["description"],
                 item["quantity"], item["unit_price_excl_vat"], item["vat_rate_percent"],
                 item["vat_amount"], item["line_total_incl_vat"], category_id, category_name,
                 category_name, category_confidence, product_identification_status, classification_status,
                 gl_code, gl_description, gl_approval_status),
            ).fetchone()
            conn.execute(
                """INSERT INTO public.AP_EXPENSE_CLASSIFICATION_AUDIT
                   (intake_id,invoice_item_id,item_description,expense_category_id,category_label,
                    confidence,classification_status,classification_source,matched_rule)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (intake_id, inserted_item["invoice_item_id"], item["description"], category_id,
                 category_name, category_confidence, classification_status,
                 classification_source, matched_rule),
            )
        # Keep the uploaded source untouched and copy it into the dated approved archive.
        # The original was validated/restored by SHA-256 before approval processing.
        approved_at = datetime.now().astimezone()
        approved_dir = settings.DATA_DIR / "Approved-Documents" / approved_at.strftime("%Y") / approved_at.strftime("%m")
        directory_conflicts = _ensure_directory_path(approved_dir)
        safe_original = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(intake["original_filename"]).name).strip("._") or "document"
        approved_path = approved_dir / f"{intake_id}_{safe_original}"
        shutil.copy2(source_path, approved_path)
        conn.execute(
            """INSERT INTO public.AP_INVOICE_AUDIT_LOG
               (invoice_id,event_type,event_status,event_details)
               VALUES (%s,'INVOICE_APPROVED_AND_SAVED','SUCCESS',
                       jsonb_build_object('intake_id',%s::text,'original_filename',%s::text,
                                          'approved_document_path',%s::text,'approved_at',%s::text,
                                          'supplier_name',%s::text,'invoice_number',%s::text,
                                          'document_type',%s::text,'additional_reference_number',%s::text,
                                          'approval_status','APPROVED',
                                          'preserved_directory_conflicts',%s::jsonb))""",
            (row["invoice_id"], intake_id, intake["original_filename"],
             str(approved_path), approved_at.isoformat(), supplier, invoice_no,
             document_type,
             str(fields.get('additional_reference_number') or fields.get('reference_invoice_number') or ''),
             __import__('json').dumps(directory_conflicts)),
        )
        conn.execute(
            """INSERT INTO public.AP_SYSTEM_AUDIT_LOG(event_type,event_status,actor,event_details)
               VALUES('INVOICE_APPROVED','SUCCESS',%s,%s::jsonb)""",
            (actor,__import__('json').dumps({'invoice_id':str(row['invoice_id']),'intake_id':intake_id,
                                      'supplier_name':supplier,'invoice_number':invoice_no,
                                      'approved_at':approved_at.isoformat(),'actor':actor}),),
        )
        conn.execute(
            """UPDATE public.AP_UPLOAD_INTAKE_QUEUE SET processing_status='COMPLETED',updated_at=NOW()
               WHERE intake_id=%s""", (intake_id,)
        )
        result = dict(row)
        result["invoice_id"] = str(result["invoice_id"])
        result["approved_document_path"] = str(approved_path)
        result["approved_at"] = approved_at.isoformat()
        result["approval_status"] = "APPROVED"
        return result


def reject_intake(intake_id: str, reason: str = "Rejected during human review"):
    with get_connection() as conn:
        row = conn.execute(
            """UPDATE public.AP_UPLOAD_INTAKE_QUEUE SET processing_status='REJECTED',
               failure_reason=%s,updated_at=NOW() WHERE intake_id=%s AND processing_status='PENDING_REVIEW'
               RETURNING intake_id""", (reason[:500], intake_id)
        ).fetchone()
        if not row:
            raise ValueError("Upload was not found or is not awaiting review.")
        return {"intake_id": str(row["intake_id"]), "processing_status": "REJECTED"}
