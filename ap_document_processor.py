from __future__ import annotations

import re
from pathlib import Path
from typing import Any


_MONEY = r"(?:AED\s*)?([0-9][0-9,]*\.\d{2})"


def _clean_text(value: str) -> str:
    return re.sub(r"[ \t]+", " ", value.replace("\x00", " ")).strip()


def extract_document_text(path: str | Path, mime_type: str = "") -> tuple[str, str]:
    """Extract searchable PDF text or OCR an image when Tesseract is installed."""
    file_path = Path(path)
    suffix = file_path.suffix.lower()
    if suffix == ".pdf" or mime_type == "application/pdf":
        import fitz
        pages: list[str] = []
        used_ocr = False
        with fitz.open(file_path) as document:
            for page in document:
                page_text = page.get_text("text", sort=False)
                if not page_text.strip():
                    import pytesseract
                    from PIL import Image
                    import io
                    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                    image = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
                    page_text = pytesseract.image_to_string(image, config="--psm 6")
                    used_ocr = True
                pages.append(page_text)
        combined = _clean_text("\n".join(pages))
        return combined, "PDF_TEXT_AND_OCR" if used_ocr else "PDF_TEXT"
    if suffix in {".jpg", ".jpeg", ".png", ".webp"}:
        from PIL import Image, ImageOps, ImageEnhance, ImageFilter
        import pytesseract

        def _ocr_quality(candidate: str) -> tuple[int, int]:
            # Prefer OCR passes that capture the receipt's financial summary
            # and identity fields. A mathematically balanced VAT row receives
            # the strongest score so noisy digits are less likely to win.
            score = 0
            checks = (
                r"bill\s*amount", r"taxable\s*amt", r"vat", r"inv\s*#",
                r"date", r"trn", r"visa|cash|master",
                r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}",
            )
            for pattern in checks:
                score += 2 if re.search(pattern, candidate, re.I) else 0
            money = re.findall(r"(?<![A-Za-z])\d[\d,]*\.\d{2}(?![A-Za-z])", candidate)
            score += min(len(money), 12)
            summary = re.search(
                r"(?:VAT\s*%[\s\S]{0,220}?Taxable\s*Amt|Taxable\s*Amt[\s\S]{0,100}?VAT)"
                r"[\s\S]{0,180}?(\d+(?:\.\d+)?\s*%)\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})",
                candidate, re.I
            )
            balanced = 0
            if summary:
                try:
                    base = float(summary.group(2).replace(",", ""))
                    tax = float(summary.group(3).replace(",", ""))
                    gross_match = re.search(r"Bill\s*Amount\s*[:：]?\s*([\d,]+\.\d{2})", candidate, re.I)
                    if gross_match:
                        gross = float(gross_match.group(1).replace(",", ""))
                        balanced = int(abs(base + tax - gross) <= 0.02)
                except (TypeError, ValueError):
                    balanced = 0
            return score + balanced * 30, len(candidate)

        with Image.open(file_path) as image_file:
            original = image_file.convert("RGB")
            # Preserve the Tesseract OCR engine and PSM 6. Improve faint,
            # photographed POS receipts using an enlarged grayscale,
            # autocontrast and adaptive-threshold pass.
            scale = 3 if max(original.size) < 1800 else 2
            enlarged = original.resize(
                (original.width * scale, original.height * scale),
                Image.Resampling.LANCZOS
            )
            gray = ImageOps.grayscale(enlarged)
            contrast = ImageOps.autocontrast(gray, cutoff=1)
            sharpened = ImageEnhance.Sharpness(
                ImageEnhance.Contrast(contrast).enhance(1.6)
            ).enhance(1.8)
            # A separate light-threshold pass is often best for faint thermal
            # receipt print; keep it independent from sharpening to avoid
            # erasing narrow decimal digits.
            receipt_threshold = ImageOps.autocontrast(gray).point(
                lambda pixel: 255 if pixel > 155 else 0
            )
            candidates = []
            for image_variant in (original, sharpened, receipt_threshold):
                for psm in (6,):
                    recognized = pytesseract.image_to_string(
                        image_variant, config=f"--psm {psm}"
                    )
                    if recognized.strip():
                        candidates.append(recognized)
            if not candidates:
                return "", "IMAGE_OCR"
            best = max(candidates, key=_ocr_quality)
            return _clean_text(best), "IMAGE_OCR"
    raise ValueError("Unsupported document type for extraction.")


def _first(patterns: list[str], text: str, flags: int = re.IGNORECASE) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text, flags)
        if match:
            return _clean_text(match.group(1))
    return None


def _amount(value: str | None) -> float | None:
    return float(value.replace(",", "")) if value else None


def _supplier_block(text: str) -> str | None:
    """Return the explicitly labelled supplier section when present."""
    lines = [line.strip() for line in text.splitlines()]
    for index, line in enumerate(lines):
        if re.fullmatch(r"(?:SUPPLIER|VENDOR|FROM)\s*:?", line, re.I):
            block = []
            for candidate in lines[index + 1:index + 12]:
                if re.fullmatch(r"(?:BILL\s+TO|CLIENT|CUSTOMER|BUYER|INVOICE\s+DETAILS|PAYMENT\s+INFORMATION)\s*:?", candidate, re.I):
                    break
                if candidate:
                    block.append(candidate)
            return "\n".join(block)
    return None


def _extract_labelled_amount(text: str, label_pattern: str) -> str | None:
    """Read an amount following a standalone summary label in stacked PDF layouts."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    matches = [i for i, line in enumerate(lines) if re.fullmatch(label_pattern, line, re.I)]
    for index in reversed(matches):
        for candidate in lines[index + 1:index + 4]:
            match = re.search(r"(?:AED|USD|EUR|GBP|SAR|INR|PKR|QAR|KWD|BHD|OMR|JPY|CNY)?\s*([0-9][0-9,]*\.\d{2})", candidate, re.I)
            if match:
                return match.group(1)
    return None


def _vat_from_summary(text: str) -> str | None:
    # PDF text layers may emit the summary values as three separate lines.
    summary_block = re.search(r"VAT\s*%[\s\S]{0,350}?VAT\s*Amoun.?[\s\S]{0,250}?(\d+(?:\.\d+)?\s*%\s*\n\s*[0-9][0-9,]*\.\d{2}\s*\n\s*([0-9][0-9,]*\.\d{2}))", text, re.I)
    if summary_block:
        return summary_block.group(2)
    # Prefer a VAT-summary row: percentage, taxable base, then VAT amount.
    summary = re.search(r"\b\d+(?:\.\d+)?\s*%\s+([0-9][0-9,]*\.\d{2})\s+([0-9][0-9,]*\.\d{2})", text)
    if summary:
        return summary.group(2)
    # UAE invoices commonly put VAT % / Amount Excl. VAT / VAT Amount in a
    # three-column summary, with the numeric row on a later extracted line.
    header = re.search(r"VAT\s*%[\s\S]{0,180}?Amount\s*Excl\.?\s*VAT[\s\S]{0,100}?VAT\s*Amount", text, re.I)
    if header:
        tail = text[header.end():header.end() + 500]
        for line in tail.splitlines():
            numbers = re.findall(r"(?<![A-Za-z])\d[\d,]*\.\d{2}", line)
            if len(numbers) >= 2:
                return numbers[-1]
        # PDF text extraction can flatten the table into a single line.
        rows = re.findall(r"\d+(?:\.\d+)?\s*%\s+([\d,]+\.\d{2})\s+([\d,]+\.\d{2})", tail)
        if rows:
            return rows[0][1]

    # Fallback: sum VAT amounts from item rows when the invoice summary is absent.
    item_vat = []
    for line in text.splitlines():
        if re.search(r"\bVAT\b", line, re.I):
            continue
        vals = re.findall(r"(?<![A-Za-z])\d[\d,]*\.\d{2}", line)
        # Item rows in common retail invoices contain a VAT amount followed by
        # an inclusive total; the penultimate amount is the VAT amount.
        if len(vals) >= 5:
            item_vat.append(float(vals[-2].replace(",", "")))
    if item_vat:
        return f"{sum(item_vat):.2f}"
    return None


def extract_invoice_items(text: str) -> list[dict[str, Any]]:
    """Extract common seven-column retail invoice rows from PDF text layers."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    items: list[dict[str, Any]] = []
    description = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        # OCR often returns an entire product row on one line rather than seven stacked values.
        inline_values = re.findall(r"(?<![A-Za-z])\d[\d,]*(?:\.\d+)?", line)
        if len(inline_values) >= 7 and not re.search(r"barcode|description|qty|unit price|total price|vat rate|vat amount|invoice|total amount|payment type", line, re.I):
            numeric_tokens = inline_values[-7:]
            prefix = re.sub(r"(?<![A-Za-z])\d[\d,]*(?:\.\d+)?", " ", line).strip(" :-|")
            candidate_description = prefix or description
            if candidate_description:
                try:
                    vals = [float(v.replace(",", "")) for v in numeric_tokens]
                    items.append({"line_number": len(items) + 1, "description": candidate_description,
                        "quantity": vals[0], "unit_price_incl_vat": vals[1], "unit_price_excl_vat": vals[2],
                        "line_net_amount": vals[3], "vat_rate_percent": vals[4], "vat_amount": vals[5],
                        "line_total_incl_vat": vals[6], "raw_line": line})
                    description = ""
                    i += 1
                    continue
                except ValueError:
                    pass
        if (not re.search(r"barcode|description|qty|unit price|total price|vat rate|vat amount|invoice|total amount|payment type", line, re.I)
                and not re.fullmatch(r"[0-9][0-9,]*\.?[0-9]*", line)
                and not re.search(r"[\u0600-\u06FF\uFB50-\uFDFF\uFE70-\uFEFF]", line)
                and len(line) > 2):
            description = line
        if re.fullmatch(r"[0-9][0-9,]*\.?[0-9]*", line):
            nums = []
            j = i
            while j < len(lines) and len(nums) < 7 and re.fullmatch(r"[0-9][0-9,]*\.?[0-9]*", lines[j]):
                nums.append(lines[j].replace(",", "")); j += 1
            if len(nums) == 7 and description:
                try:
                    vals = [float(v) for v in nums]
                    items.append({
                        "line_number": len(items) + 1,
                        "description": description,
                        "quantity": vals[0],
                        "unit_price_incl_vat": vals[1],
                        "unit_price_excl_vat": vals[2],
                        "line_net_amount": vals[3],
                        "vat_rate_percent": vals[4],
                        "vat_amount": vals[5],
                        "line_total_incl_vat": vals[6],
                        "raw_line": " | ".join(nums),
                    })
                    description = ""
                    i = j
                    continue
                except ValueError:
                    pass
        i += 1
    return items



def _extract_payment_evidence(text: str) -> dict[str, Any]:
    """Extract explicit payment evidence without assuming an unstated method.

    Payment method, category, and settlement status are independent fields.
    A method alone never proves that an invoice was paid.
    """
    upper = _clean_text(text).upper()
    cash_scan_text = re.sub(r"\bNON[- ]?CASH\b", "", upper)
    cash_hits = bool(re.search(r"\bCASH\b", cash_scan_text))
    noncash_hits = bool(re.search(
        r"\b(?:NON[- ]?CASH|VISA|MASTER(?:CARD)?|AMERICAN\s+EXPRESS|AMEX|DEBIT\s+CARD|CREDIT\s+CARD)\b", upper
    ))

    cash_tendered = _first([
        r"\bCASH\s*(?:AED\s*)?([0-9][0-9,]*\.\d{2})",
        r"\b(?:CASH\s+TENDERED|TENDERED)\s*[:：]?\s*(?:AED\s*)?([0-9][0-9,]*\.\d{2})",
    ], text)
    change_returned = _first([
        r"(?:AMOUNT\s+TO\s+RETURN|CHANGE\s+(?:DUE|RETURNED)?|CHANGE)\s*[:：]?\s*(?:AED\s*)?([0-9][0-9,]*\.\d{2})",
    ], text)

    method = None
    category = "UNKNOWN"
    status = "NOT_VERIFIED"
    review_required = False
    reasoning = "No explicit payment method was found; method remains unclassified."

    if cash_hits and noncash_hits:
        method = "CONFLICTING PAYMENT EVIDENCE"
        review_required = True
        reasoning = "Both cash and non-cash payment indicators were found; manual review is required."
    elif re.search(r"\b(?:VISA|MASTER(?:CARD)?)\s+DEBIT\b|\bDEBIT\s+CARD\b", upper):
        match = re.search(r"\b(?:VISA|MASTER(?:CARD)?)\s+DEBIT\b|\bDEBIT\s+CARD\b", upper)
        method = re.sub(r"\s+", " ", match.group(0))
        category = "Cash in Bank"
        reasoning = "Explicit debit-card evidence; categorized as Cash in Bank."
    elif re.search(r"\b(?:VISA|MASTER(?:CARD)?)\s+CREDIT\b|\bCREDIT\s+CARD\b", upper):
        match = re.search(r"\b(?:VISA|MASTER(?:CARD)?)\s+CREDIT\b|\bCREDIT\s+CARD\b", upper)
        method = re.sub(r"\s+", " ", match.group(0))
        category = "Credit Card"
        reasoning = "Explicit credit-card evidence."
    elif re.search(r"\b(?:AMERICAN\s+EXPRESS|AMEX)\b", upper) and noncash_hits:
        method = "AMERICAN EXPRESS"
        category = "Credit Card"
        reasoning = "Explicit non-cash American Express evidence."
    elif re.search(r"\bVISA\b", upper) and noncash_hits:
        method = "VISA"
        category = "Credit Card"
        reasoning = "Explicit non-cash Visa evidence; card type not specified."
    elif re.search(r"\bMASTER(?:CARD)?\b", upper) and noncash_hits:
        method = "MASTERCARD"
        category = "Credit Card"
        reasoning = "Explicit non-cash Mastercard evidence; card type not specified."
    elif cash_hits:
        method = "CASH"
        category = "Cash"
        reasoning = "Explicit cash payment-method wording; settlement is not assumed."
        tender = _amount(cash_tendered)
        change = _amount(change_returned)
        bill = _amount(_first([
            r"(?:BILL\s+AMOUNT|TOTAL\s+AMOUNT|GRAND\s+TOTAL|TOTAL)\s*[:：]?\s*(?:AED\s*)?([0-9][0-9,]*\.\d{2})"
        ], text))
        if tender is not None and change is not None and tender > 0 and 0 <= change < tender:
            paid_amount = round(tender - change, 2)
            if bill is None or abs(paid_amount - bill) <= 0.01:
                status = "PAID_INDICATED"
                reasoning = "Cash tender and returned change indicate settlement; the amount is reconciled when a bill total is available."
    elif noncash_hits:
        method = "CARD – BRAND UNKNOWN"
        review_required = True
        reasoning = "Non-cash indicator found but card brand/type is not identifiable."
    else:
        review_required = True

    return {
        "payment_method_text_candidate": method,
        "payment_category_candidate": category,
        "payment_status_candidate": status,
        "cash_tendered_candidate": _amount(cash_tendered),
        "change_returned_candidate": _amount(change_returned),
        "payment_evidence_text_candidate": text if method or cash_tendered or change_returned else None,
        "payment_reasoning_candidate": reasoning,
        "payment_review_required": review_required,
    }


def _detect_invoice_currency(text: str) -> str | None:
    """Identify the currency attached to invoice totals in saved OCR TXT.

    Ignore unrelated currency mentions (for example, supplier address/payment
    instructions) when a total line explicitly identifies the invoice currency.
    If evidence remains genuinely ambiguous, return None rather than guessing.
    """
    patterns = [
        ("AED", r"\bAED\b|د\.إ|دإ|UAE\s*DIRHAM"),
        ("USD", r"\bUSD\b|US\s*DOLLARS?\b|\$"),
        ("EUR", r"\bEUR\b|EUROS?\b|€"),
        ("GBP", r"\bGBP\b|POUNDS?\s*STERLING\b|£"),
        ("SAR", r"\bSAR\b|SAUDI\s*RIYALS?\b"),
        ("INR", r"\bINR\b|INDIAN\s*RUPEES?\b|₹"),
        ("PKR", r"\bPKR\b|PAKISTANI\s*RUPEES?\b"),
        ("QAR", r"\bQAR\b|QATARI\s*RIYALS?\b"),
        ("KWD", r"\bKWD\b|KUWAITI\s*DINARS?\b"),
        ("BHD", r"\bBHD\b|BAHRAINI\s*DINARS?\b"),
        ("OMR", r"\bOMR\b|OMANI\s*RIYALS?\b"),
        ("JPY", r"\bJPY\b|JAPANESE\s*YEN\b|¥"),
        ("CNY", r"\bCNY\b|\bRMB\b|YUAN\b|元"),
    ]
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    # Strongest evidence: currency printed on the invoice total/payment line.
    total_lines = [line for line in lines if re.search(
        r"grand\s*total|total\s*amount|amount\s*due|net\s*total|balance\s*due|invoice\s*total", line, re.I
    )]
    for line in reversed(total_lines):
        found = [code for code, pattern in patterns if re.search(pattern, line, re.I)]
        if len(found) == 1:
            return found[0]
        if len(found) > 1:
            # Prefer explicit three-letter codes over ambiguous currency symbols.
            explicit = [code for code, _ in patterns if re.search(rf"\b{code}\b", line, re.I)]
            if len(explicit) == 1:
                return explicit[0]
    # Next: explicit invoice-currency labels, not incidental mentions.
    for line in lines:
        if re.search(r"invoice\s*currency|currency\s*[:：]", line, re.I):
            found = [code for code, pattern in patterns if re.search(pattern, line, re.I)]
            if len(found) == 1:
                return found[0]
            explicit = [code for code, _ in patterns if re.search(rf"\b{code}\b", line, re.I)]
            if len(explicit) == 1:
                return explicit[0]
    # UAE domestic invoice rule: when the saved TXT identifies a UAE address
    # and no currency is explicitly attached to an invoice total/currency label,
    # use AED. Incidental OCR noise or unrelated currency mentions must not
    # override the invoice's UAE context.
    if re.search(r"\b(?:Dubai|DUBAL|Abu\s+Dhabi|Sharjah|Ajman|Umm\s+Al\s+Quwain|Ras\s+Al\s+Khaimah|Fujairah)\b[\s,().\-]*(?:U\.?A\.?E\.?|UAE|United\s+Arab\s+Emirates)\b|\bUnited\s+Arab\s+Emirates\b|\bDUBAL\b", text, re.I):
        return "AED"
    # Last resort: a single distinct currency across the TXT. Never guess if
    # several currencies are mentioned and no total/label disambiguates them.
    found = [code for code, pattern in patterns if re.search(pattern, text, re.I)]
    return found[0] if len(found) == 1 else None

def _extract_invoice_date_candidate(text: str) -> str | None:
    """Extract a printed invoice/issue date from common UAE invoice TXT layouts."""
    month = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
    date_patterns = [
        rf"\b\d{{1,2}}[./-]\d{{1,2}}[./-]\d{{2,4}}\b",
        rf"\b\d{{4}}[./-]\d{{1,2}}[./-]\d{{1,2}}\b",
        rf"\b\d{{1,2}}\s+{month}\s+\d{{2,4}}\b",
        rf"\b{month}\s+\d{{1,2}},?\s+\d{{2,4}}\b",
    ]
    lines = [line.strip(" \t:|") for line in str(text or "").splitlines()]
    labels = re.compile(
        r"\b(?:invoice|tax invoice|document|issue)\s*(?:date|dt\.?)\b|\bdate\s+of\s+issue\b",
        re.I,
    )
    generic_date = re.compile(r"^\s*(?:" + "|".join(date_patterns) + r")\s*$", re.I)

    # First use explicitly labelled invoice/issue date lines and their adjacent
    # value lines (OCR/PDF often separates the label from its value).
    for i, line in enumerate(lines):
        if labels.search(line):
            for candidate in lines[i:i + 4]:
                match = re.search("|".join(date_patterns), candidate, re.I)
                if match:
                    return match.group(0)
    # Common paired layout: "Invoice No" then "Invoice Date" labels, followed
    # by values on the next lines or in a compact metadata block.
    for i, line in enumerate(lines):
        if re.search(r"\binvoice\s*(?:no|number|#)", line, re.I):
            for candidate in lines[i:i + 10]:
                if re.search(r"\b(?:invoice|issue)\s*(?:date|dt\.?)\b|\bdate\s+of\s+issue\b", candidate, re.I):
                    match = re.search("|".join(date_patterns), candidate, re.I)
                    if match:
                        return match.group(0)
            for j in range(i, min(i + 10, len(lines))):
                if re.search(r"\b(?:invoice|issue)\s*(?:date|dt\.?)\b", lines[j], re.I):
                    for candidate in lines[j:j + 3]:
                        match = re.search("|".join(date_patterns), candidate, re.I)
                        if match:
                            return match.group(0)
    # Only accept an unlabelled standalone date when it is near invoice metadata;
    # avoid mistaking due date, supply date or item dates for invoice issue date.
    for i, line in enumerate(lines):
        if re.search(r"\binvoice\s*(?:no|number|#)", line, re.I):
            for candidate in lines[i:i + 6]:
                if generic_date.match(candidate):
                    return candidate
    return None


def extract_invoice_fields(text: str) -> dict[str, Any]:
    """Conservative invoice field candidates; all candidates require human review."""
    supplier = None
    supplier_section = _supplier_block(text)
    if supplier_section:
        for line in (line.strip() for line in supplier_section.splitlines()):
            if line and not re.search(r"^(?:address|trn|tax registration number|phone|tel|email|website|swift|bank)\b", line, re.I):
                supplier = line[:180]
                break
    if not supplier:
        ignored_brand_lines = re.compile(
            r"^(?:INV\d*\.?[A-Z]*|INVOICE SOFTWARE|INVOICE\s+DETAILS|PAYMENT\s+INFORMATION|BILL\s+TO(?:\s*[—-].*)?|SUPPLIER|CLIENT|CUSTOMER)$",
            re.I,
        )
        for line in (line.strip() for line in text.splitlines()):
            if (line and not ignored_brand_lines.fullmatch(line)
                    and not re.search(r"invoice|tax invoice|receipt|statement|date|trn|address", line, re.I)):
                supplier = line[:180]
                break
    invoice_number = _first([
        r"(?:invoice\s*(?:no\.?|number|#)|inv\s*#|(?:anv|any)\s*#)\s*[:#-]?\s*([A-Z0-9][A-Z0-9./_-]{1,})",
        r"invoice\s*no\.?\s*\n\s*:?\s*([A-Z0-9][A-Z0-9./_-]{1,})",
        r"(?:bill\s*(?:no\.?|number))\s*[:#-]?\s*([A-Z0-9][A-Z0-9./_-]{1,})",
    ], text)
    document_type = "TAX_CREDIT_NOTE" if re.search(r"tax\s+credit\s+note|credit\s+note", text, re.I) else "TAX_INVOICE"
    additional_reference_number = None
    credit_note_date = None
    if document_type == "TAX_CREDIT_NOTE":
        # Carrefour and similar supplier TXT layouts place labels in one block
        # and their colon-prefixed values in the following block.
        labels = re.search(
            r"Tax\s+Credit\s+Note\s+No\.?[\s\S]{0,160}?Order\s+Date[\s\S]{0,100}?Tax\s+Credit\s+Note\s+Date[\s\S]{0,100}?Ref\.\s*Inv\s*No\.?",
            text, re.I
        )
        if labels:
            value_block = text[labels.end():labels.end()+500]
            values = re.findall(r"(?m)^\s*:\s*([^\n]+)", value_block)
            if len(values) >= 4:
                invoice_number = values[0].strip()
                credit_note_date = values[2].strip()
                additional_reference_number = values[3].strip()
        if not invoice_number:
            invoice_number = _first([
                r"Tax\s+Credit\s+Note\s+No\.?\s*[:#-]?\s*([A-Z0-9][A-Z0-9./_-]{5,})"
            ], text)
        if not credit_note_date:
            credit_note_date = _first([
                r"Tax\s+Credit\s+Note\s+Date\s*[:#-]?\s*(\d{1,2}[- ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[- ]+\d{4})"
            ], text)
        if not additional_reference_number:
            additional_reference_number = _first([
                r"Ref\.\s*Inv\s*No\.?\s*[:#-]?\s*([A-Z0-9][A-Z0-9./_-]{5,})"
            ], text)
        if credit_note_date:
            invoice_date = credit_note_date
    trn_source = supplier_section if supplier_section else text
    trn = _first([
        r"(?:TRN(?:\s*NO\.?)?|Tax\s*Registration\s*Number)\s*[:#-]?\s*([0-9][0-9 -]{7,17}[0-9])"
    ], trn_source)
    invoice_date = _first([
        r"(?:invoice\s*date|date)\s*[^0-9\n]{0,8}(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
        r"(?:invoice\s*date|date)\s*[^0-9\n]{0,8}(\d{4}-\d{2}-\d{2})",
        r"(?:invoice\s*da.?e|date)\s*[:#-]?\s*(\d{1,2}[- ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[- , ]+\d{4})",
        r"invoice\s*da.?e\s*\n\s*:?\s*(\d{1,2}[- ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[- , ]+\d{4})",
    ], text)
    if not invoice_date:
        invoice_date = _extract_invoice_date_candidate(text)

    # Receipt/POS TXT can print the transaction date on an unlabeled sale line
    # beside the time (for example: "JOHN 7:43:23 PM 13 Nov 2026 Dine In").
    if not invoice_date:
        receipt_date = re.search(
            r"\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4})\b",
            text, re.I)
        if receipt_date:
            invoice_date = receipt_date.group(1)

    # Some retail PDF text layers emit both labels first and values below them.
    paired = re.search(
        r"Invoice\s*No\.?\s*\nInvoice\s*Da.?e\s*\n\s*:\s*(\d{6,})\s*\n\s*:\s*(\d{1,2}[- ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[- ]+\d{4})",
        text, re.I
    )
    if paired:
        invoice_number = paired.group(1)
        invoice_date = paired.group(2)

    # Layout-aware fallback for PDF text layers that split labels and values
    # onto separate lines (common in UAE retail tax invoices).
    compact_lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not invoice_number or not invoice_date:
        for index, line in enumerate(compact_lines):
            if re.search(r"invoice\\s*no", line, re.I):
                nearby = compact_lines[index:index + 8]
                numeric_candidates = []
                date_candidates = []
                for candidate in nearby:
                    numeric_candidates.extend(re.findall(r"(?<!\\d)(\\d{6,})(?!\\d)", candidate))
                    date_candidates.extend(re.findall(
                        r"\b(\\d{1,2}[-/ ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[-/ , ]+\\d{4})\b",
                        candidate, re.I))
                if not invoice_number and numeric_candidates:
                    invoice_number = numeric_candidates[0]
                if not invoice_date and date_candidates:
                    invoice_date = date_candidates[0]
                break

    # Fallback: date may be printed as a standalone value after a colon.
    if not invoice_date:
        date_match = re.search(
            r"(?m)^\\s*:\\s*(\\d{1,2}[-/ ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[-/ , ]+\\d{4})\\s*$",
            text, re.I)
        if date_match:
            invoice_date = date_match.group(1)

    if document_type == "TAX_CREDIT_NOTE" and credit_note_date:
        invoice_date = credit_note_date

    # Currency is identified from the saved OCR TXT, prioritizing invoice total lines.
    currency = _detect_invoice_currency(text)
    # Stacked invoice summaries often put labels and amounts on separate lines.
    # Prefer exact summary labels over values from the item table.
    summary_total = _extract_labelled_amount(text, r"TOTAL")
    summary_net = _extract_labelled_amount(text, r"SUBTOTAL")
    summary_vat = (
        _vat_from_summary(text)
        or _extract_labelled_amount(text, r"VAT\s*\(\s*\d+(?:\.\d+)?\s*%\s*\)")
        or _extract_labelled_amount(text, r"VAT\s+Amount")
        or _extract_labelled_amount(text, r"VAT")
    )
    total = summary_total or _first([
        r"(?:grand\s*total|total\s*amount(?:\s*incl\.?\s*VAT)?|amount\s*due|net\s*total)\s*[:：]?\s*(?:incl\.?\s*VAT\s*)?(?:AED|USD|EUR|GBP|SAR|INR|PKR|QAR|KWD|BHD|OMR|JPY|CNY|د\.إ)?\s*([0-9][0-9,]*\.\d{2})",
        r"Total\s*Amount\s*Incl\.?\s*VAT[\s\S]{0,180}?([0-9][0-9,]*\.\d{2})",
        r"Amount\s*[:：]?\s*AED\s*([0-9][0-9,]*\.\d{2})",
    ], text)
    if not total:
        total = _first([r"(?:grand\s*total|total\s*amount|total|amount\s*due)[^\n]{0,80}?(?:AED|USD|EUR|GBP|SAR|INR|PKR|QAR|KWD|BHD|OMR|JPY|CNY)\s*([0-9][0-9,]*\.\d{2})"], text)
    if not total:
        # Some PDF fonts split characters in the "Total Amount" label; the
        # explicit AED amount on the same line remains a reliable candidate.
        total = _first([
            r"To.?al\s*Amoun.?\s*Incl\.?\s*VAT[^\n]{0,100}?AED\s*([0-9][0-9,]*\.\d{2})",
            r"Total Amount Incl\.? VAT[^\n]{0,100}?([0-9][0-9,]*\.\d{2})",
        ], text)

    vat = summary_vat or _vat_from_summary(text)
    net = summary_net

    # POS receipts (including West Zone) commonly print a compact tax table:
    # "VAT% Taxable Amt VAT Total" followed by "5% 20.43 1.02 21.45".
    # The older parser only handled "Amount Excl. VAT / VAT Amount" labels.
    tax_row_header = re.search(
        r"(?:VAT\s*%[\s\S]{0,160}?Taxable\s*Amt|Taxable\s*Amt[\s\S]{0,100}?VAT)"
        r"[\s\S]{0,180}",
        text, re.I
    )
    if tax_row_header:
        tax_tail = tax_row_header.group(0)
        row = re.search(
            r"(\d+(?:\.\d+)?\s*%)\s+([0-9][0-9,]*\.\d{2})\s+([0-9][0-9,]*\.\d{2})(?:\s+([0-9][0-9,]*\.\d{2}))?",
            tax_tail, re.I
        )
        if row:
            vat_rate = row.group(1).replace("%", "").strip()
            net = net or row.group(2)
            vat = vat or row.group(3)
            if total is None and row.group(4):
                total = row.group(4)
    # POS receipts often label the gross figure as Bill Amount and place the
    # taxable base/VAT/gross as three adjacent values beneath a short tax header.
    if total is None:
        total = _first([r"\bBill\s+Amount\s*[:：]?\s*([0-9][0-9,]*\.\d{2})"], text)
    if net is None or vat is None:
        tax_header = re.search(r"(?:Taxable\s+Amt|Taxable\s+Amount)[^\n]{0,80}(?:VAT|Tax)[^\n]{0,40}Total", text, re.I)
        if tax_header:
            tail = text[tax_header.end():tax_header.end()+300]
            amounts = re.findall(r"(?<![A-Za-z])([0-9][0-9,]*\.\d{2})(?![A-Za-z])", tail)
            if len(amounts) >= 3:
                net = net or amounts[0]
                vat = vat or amounts[1]
                total = total or amounts[2]
    if document_type == "TAX_CREDIT_NOTE":
        refund_net = _first([
            r"Total\s+Refund\s+EXCL\.?\s+VAT[^\n]*?(-?[0-9][0-9,]*\.\d{2})",
            r"(?m)^\s*:\s*(-[0-9][0-9,]*\.\d{2})\s*$"
        ], text)
        refund_total = _first([
            r"Total\s+Amount\s+Incl\.?\s*VAT[^\n]*?AED\s*(-[0-9][0-9,]*\.\d{2})",
            r"Total\s+Amount\s+Incl\.?\s*VAT[^\n]*?(-[0-9][0-9,]*\.\d{2})"
        ], text)
        vat_summary = re.search(
            r"VAT\s*%[\s\S]{0,250}?Amount\s*Excl\.?\s*VAT[\s\S]{0,180}?VAT\s*Amount[\s\S]{0,180}?(-[0-9][0-9,]*\.\d{2})\s*\n\s*(-[0-9][0-9,]*\.\d{2})",
            text, re.I
        )
        if refund_net:
            net = f"{abs(float(refund_net.replace(',', ''))):.2f}"
        if vat_summary:
            vat = f"{abs(float(vat_summary.group(2).replace(',', ''))):.2f}"
        elif refund_net and refund_total:
            vat = f"{abs(float(refund_total.replace(',', '')) - float(refund_net.replace(',', ''))):.2f}"
        if refund_total:
            total = f"{abs(float(refund_total.replace(',', ''))):.2f}"
    vat_rate = locals().get("vat_rate")
    rate_label = re.search(r"(?m)^\s*VAT\s*\(\s*(\d+(?:\.\d+)?)\s*%\s*\)\s*$", text, re.I)
    if rate_label:
        vat_rate = rate_label.group(1)
    # VAT summary tables often place each column on a separate extracted line.
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for index, line in enumerate(lines):
        rate_match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*%", line)
        if rate_match:
            numeric_values = []
            for candidate in lines[index + 1:index + 5]:
                amount_match = re.fullmatch(r"([0-9][0-9,]*\.\d{2})", candidate)
                if amount_match:
                    numeric_values.append(amount_match.group(1))
                elif numeric_values:
                    break
            if len(numeric_values) >= 2:
                vat_rate = vat_rate or rate_match.group(1)
                net = net or numeric_values[0]
                vat = vat or numeric_values[1]
                break
    if not vat:
        vat = _first([
            r"(?:VAT\s*Amount|tax\s*amount)\s*[:：]?\s*(?:AED\s*)?([0-9][0-9,]*\.\d{2})"
        ], text)

    # Use captured retail line amounts as a cross-check/fallback for totals.
    parsed_items = extract_invoice_items(text)
    if parsed_items:
        item_net = sum(float(item.get("line_net_amount") or 0) for item in parsed_items)
        item_vat = sum(float(item.get("vat_amount") or 0) for item in parsed_items)
        item_total = sum(float(item.get("line_total_incl_vat") or 0) for item in parsed_items)
        if net is None:
            net = f"{item_net:.2f}"
        if vat is None:
            vat = f"{item_vat:.2f}"
        if total is None:
            total = f"{item_total:.2f}"

    payment_evidence = _extract_payment_evidence(text)
    return {
        **payment_evidence,
        "supplier_name_candidate": supplier,
        "supplier_trn_candidate": re.sub(r"\D", "", trn) if trn else None,
        "document_type_candidate": document_type,
        "additional_reference_number_candidate": additional_reference_number,
        "invoice_number_candidate": invoice_number,
        "invoice_date_candidate": invoice_date,
        "currency_candidate": currency,
        "foreign_currency_candidate": currency if currency and currency != "AED" else None,
        "foreign_amount_candidate": _amount(total) if currency and currency != "AED" else None,
        "forex_rate_candidate": None,
        "forex_rate_date_candidate": invoice_date if currency and currency != "AED" else None,
        "forex_rate_source_candidate": None,
        "aed_equivalent_candidate": _amount(total) if currency == "AED" else None,
        "total_amount_candidate": _amount(total),
        "vat_amount_candidate": _amount(vat),
        "vat_rate_percent_candidate": _amount(vat_rate),
        "net_amount_candidate": _amount(net),
        "transaction_date_candidate": invoice_date,
    }


def build_extraction_result(text: str, method: str) -> dict[str, Any]:
    fields = extract_invoice_fields(text)
    items = extract_invoice_items(text)
    populated = sum(value not in (None, "") for value in fields.values())
    confidence = round((populated / len(fields)) * 100, 1)
    return {
        "method": method,
        "text_characters": len(text),
        "fields": fields,
        "items": items,
        "field_coverage_percent": confidence,
        "review_required": True,
        "limitations": [
            "Candidate fields are rule-based and require human verification.",
            "TRN extraction is not FTA verification or VAT compliance validation.",
            "No GL, CAPEX/OPEX, payment, or accounting posting decision was made.",
        ],
    }
