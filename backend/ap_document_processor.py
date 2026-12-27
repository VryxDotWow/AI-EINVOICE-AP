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
            # Prioritize reliable identity and financial fields, not raw text length.
            score = 0
            checks = (
                (r"bill\s*amount\s*[:：]?\s*\d[\d,]*\.\d{2}", 14),
                (r"taxable\s*amt", 3),
                (r"vat", 2),
                (r"inv\s*#", 3),
                (r"date\s*[:：]?\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}", 5),
                (r"trn\s*no\.?\s*[:：]?\s*\d{10,15}", 5),
                (r"visa|cash|master", 2),
                (r"\bNWZ\b", 4),
            )
            for pattern, weight in checks:
                if re.search(pattern, candidate, re.I):
                    score += weight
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
            upper = best.upper()
            # Supplement full-page OCR with two narrowly-scoped POS receipt
            # summary crops. Full-page segmentation often stops before the
            # bill/tax footer on long, narrow thermal receipts.
            if ("NW2Z" in upper or "NWZ" in upper or "WEST ZONE" in upper
                    or "100311953200003" in upper):
                try:
                    width, height = original.size

                    # Bill/payment total strip. PSM 6 consistently reads the
                    # printed Bill Amount on this receipt.
                    bill_crop = original.crop((
                        int(width * 0.02), int(height * 0.70),
                        int(width * 0.98), int(height * 0.88)
                    ))
                    bill_crop = ImageOps.autocontrast(
                        ImageOps.grayscale(bill_crop), cutoff=1
                    ).resize(
                        (bill_crop.width * 3, bill_crop.height * 3),
                        Image.Resampling.LANCZOS
                    )
                    bill_text = pytesseract.image_to_string(
                        bill_crop, config="--oem 3 --psm 6"
                    )

                    # VAT table strip. PSM 4 retains the four-column row
                    # (rate, taxable base, VAT, total) better than full-page PSM 6.
                    vat_crop = original.crop((
                        int(width * 0.02), int(height * 0.89),
                        int(width * 0.98), int(height * 0.97)
                    ))
                    vat_crop = ImageOps.autocontrast(
                        ImageOps.grayscale(vat_crop), cutoff=1
                    ).resize(
                        (vat_crop.width * 3, vat_crop.height * 3),
                        Image.Resampling.LANCZOS
                    )
                    vat_text = pytesseract.image_to_string(
                        vat_crop, config="--oem 3 --psm 4"
                    )

                    additions = []
                    if bill_text.strip():
                        additions.append("POS BILL SUMMARY OCR:\n" + bill_text.strip())
                    if vat_text.strip():
                        additions.append("POS VAT SUMMARY OCR:\n" + vat_text.strip())
                    if additions:
                        best = best.rstrip() + "\n" + "\n".join(additions)

                    rate_match = re.search(r"(?<!\d)(\d{1,2}(?:\.\d{1,2})?)\s*%", vat_text)
                    if rate_match:
                        best = best.rstrip() + "\nVAT RATE: " + rate_match.group(1) + "%"
                except Exception:
                    # Never discard the primary full-page OCR result if a crop
                    # enhancement fails on an unusual image.
                    pass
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


def extract_invoice_fields(text: str) -> dict[str, Any]:
    """Conservative invoice field candidates; all candidates require human review."""
    supplier = None
    for line in (line.strip() for line in text.splitlines()):
        if line and not re.search(r"invoice|tax invoice|receipt|statement|date|trn", line, re.I):
            supplier = line[:180]
            break

    invoice_number = _first([
        r"(?:invoice\s*(?:no\.?|number|#)|inv\s*#)\s*[:#-]?\s*([A-Z0-9][A-Z0-9./_-]{1,})",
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
    trn = _first([
        r"(?:TRN|Tax\s*Registration\s*Number)\s*[:#-]?\s*([0-9][0-9 -]{12,17}[0-9])"
    ], text)
    invoice_date = _first([
        r"(?:invoice\s*date|date)\s*[:#-]?\s*(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})",
        r"(?:invoice\s*date|date)\s*[:#-]?\s*(\d{4}-\d{2}-\d{2})",
        r"(?:invoice\s*da.?e|date)\s*[:#-]?\s*(\d{1,2}[- ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[- , ]+\d{4})",
        r"invoice\s*da.?e\s*\n\s*:?\s*(\d{1,2}[- ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[- , ]+\d{4})",
    ], text)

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
            if re.search(r"invoice\s*no", line, re.I):
                nearby = compact_lines[index:index + 8]
                numeric_candidates = []
                date_candidates = []
                for candidate in nearby:
                    numeric_candidates.extend(re.findall(r"(?<!\d)(\d{6,})(?!\d)", candidate))
                    date_candidates.extend(re.findall(
                        r"\b(\d{1,2}[-/ ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[-/ , ]+\d{4})\b",
                        candidate, re.I))
                if not invoice_number and numeric_candidates:
                    invoice_number = numeric_candidates[0]
                if not invoice_date and date_candidates:
                    invoice_date = date_candidates[0]
                break

    # Fallback: date may be printed as a standalone value after a colon.
    if not invoice_date:
        date_match = re.search(
            r"(?m)^\s*:\s*(\d{1,2}[-/ ](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[-/ , ]+\d{4})\s*$",
            text, re.I)
        if date_match:
            invoice_date = date_match.group(1)

    if document_type == "TAX_CREDIT_NOTE" and credit_note_date:
        invoice_date = credit_note_date

    explicit_currency = _first([
        r"\b(AED|USD|EUR|GBP|SAR|INR|PKR|QAR|KWD|BHD|OMR|JPY|CNY)\b"
    ], text)
    if explicit_currency:
        currency = explicit_currency.upper()
    elif re.search(
        r"\b(?:Dubai|DUBAL|Abu\s+Dhabi|Sharjah|Ajman|Umm\s+Al\s+Quwain|Ras\s+Al\s+Khaimah|Fujairah)\b"
        r"|\bU\.?A\.?E\.?\b|\bUnited\s+Arab\s+Emirates\b",
        text, re.I
    ):
        currency = "AED"
    else:
        currency = None
    total = _first([
        r"(?:grand\s*total|total\s*amount(?:\s*incl\.?\s*VAT)?|amount\s*due|net\s*total)\s*[:：]?\s*(?:incl\.?\s*VAT\s*)?(?:AED|د\.إ)?\s*([0-9][0-9,]*\.\d{2})",
        r"Total\s*Amount\s*Incl\.?\s*VAT[\s\S]{0,180}?([0-9][0-9,]*\.\d{2})",
        r"Amount\s*[:：]?\s*AED\s*([0-9][0-9,]*\.\d{2})",
    ], text)
    if not total:
        total = _first([
            r"\bBill\s*Amount\s*[:：]?\s*([0-9][0-9,]*\.\d{2})"
        ], text)
    if not total:
        # Some PDF fonts split characters in the "Total Amount" label; the
        # explicit AED amount on the same line remains a reliable candidate.
        total = _first([
            r"To.?al\s*Amoun.?\s*Incl\.?\s*VAT[^\n]{0,100}?AED\s*([0-9][0-9,]*\.\d{2})",
            r"Total Amount Incl\.? VAT[^\n]{0,100}?([0-9][0-9,]*\.\d{2})",
        ], text)

    vat = _vat_from_summary(text)
    net = None

    # SEQ356: handle summary labels whose amounts are emitted on the next
    # extracted PDF text line (e.g. "Subtotal\nAED 59,000.00").
    # Parsing-only: OCR engine, settings, and TXT-first order are unchanged.
    summary_lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    summary_amounts = {}
    for idx, label_line in enumerate(summary_lines):
        label = label_line.strip().upper().rstrip(":")
        if label == "SUBTOTAL":
            target = "SUBTOTAL"
        elif label == "TOTAL":
            target = "TOTAL"
        elif label == "GRAND TOTAL":
            target = "GRAND TOTAL"
        # A bare VAT is often a product-table column heading, not the
        # invoice summary. Only accept an explicit VAT summary label.
        elif re.fullmatch(r"VAT\s*\(\s*\d+(?:\.\d+)?\s*%\s*\)", label, re.I):
            target = "VAT"
        elif label in {"VAT AMOUNT", "TOTAL VAT", "INPUT VAT"}:
            target = "VAT"
        else:
            continue
        for candidate_line in summary_lines[idx + 1:idx + 4]:
            amount_match = re.search(
                r"(?<![A-Z0-9])(?:AED|د\.?إ)?\s*(-?[0-9][0-9,]*\.\d{2})(?![0-9])",
                candidate_line, re.I
            )
            if amount_match:
                summary_amounts[target] = amount_match.group(1).replace(",", "")
                break
    if not net and summary_amounts.get("SUBTOTAL"):
        net = summary_amounts["SUBTOTAL"]
    # Prefer the explicit VAT summary amount over weak matches elsewhere.
    if summary_amounts.get("VAT"):
        vat = summary_amounts["VAT"]
    if not total:
        total = summary_amounts.get("TOTAL") or summary_amounts.get("GRAND TOTAL")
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
    vat_rate = None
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
                vat_rate = rate_match.group(1)
                net, vat = numeric_values[0], numeric_values[1]
                break
    # POS receipts often print the tax summary on one row:
    # 5% 20.43 1.02 21.45. Parse this even when OCR keeps it on one line.
    compact_tax_row = re.search(
        r"(?im)^\s*(\d+(?:\.\d+)?)\s*%\s+"
        r"([0-9][0-9,]*\.\d{2})\s+"
        r"([0-9][0-9,]*\.\d{2})"
        r"(?:\s+([0-9][0-9,]*\.\d{2}))?",
        text
    )
    if compact_tax_row:
        vat_rate = vat_rate or compact_tax_row.group(1)
        net = net or compact_tax_row.group(2)
        vat = vat or compact_tax_row.group(3)
        if total is None and compact_tax_row.group(4):
            total = compact_tax_row.group(4)

    if not vat:
        vat = _first([
            r"(?:VAT\s*Amount|tax\s*amount)\s*[:：]?\s*(?:AED\s*)?([0-9][0-9,]*\.\d{2})"
        ], text)

    # Derive a missing tax component only when the document explicitly supplies
    # both the gross total and VAT rate. Do not invent a rate or gross amount.
    try:
        gross_value = float(total.replace(",", "")) if total else None
        net_value = float(net.replace(",", "")) if net else None
        vat_value = float(vat.replace(",", "")) if vat else None
        rate_value = float(vat_rate) if vat_rate else None
        if gross_value is not None and rate_value is not None and 0 < rate_value < 100:
            if net_value is None and vat_value is None:
                net_value = round(gross_value / (1 + rate_value / 100), 2)
                vat_value = round(gross_value - net_value, 2)
                net, vat = f"{net_value:.2f}", f"{vat_value:.2f}"
            elif net_value is None and vat_value is not None:
                net_value = round(gross_value - vat_value, 2)
                if abs(net_value * rate_value / 100 - vat_value) <= 0.02:
                    net = f"{net_value:.2f}"
            elif vat_value is None and net_value is not None:
                vat_value = round(gross_value - net_value, 2)
                if abs(net_value * rate_value / 100 - vat_value) <= 0.02:
                    vat = f"{vat_value:.2f}"
            elif net_value is not None and vat_value is not None:
                if abs(net_value + vat_value - gross_value) <= 0.02:
                    net_value = round(gross_value - vat_value, 2)
                    net = f"{net_value:.2f}"
    except (TypeError, ValueError):
        pass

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

    return {
        "supplier_name_candidate": supplier,
        "supplier_trn_candidate": re.sub(r"\D", "", trn) if trn else None,
        "document_type_candidate": document_type,
        "additional_reference_number_candidate": additional_reference_number,
        "invoice_number_candidate": invoice_number,
        "invoice_date_candidate": invoice_date,
        "currency_candidate": currency,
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
