"""
Receipt Media Processor, Discount Distinction, and Financial Reconciliation Engine
Handles:
- JPG/JPEG/PNG/PDF multi-page preprocessing & local archival
- SHA-256 content fingerprinting
- Item-level vs receipt-level discount separation (no double-counting)
- Inclusive vs exclusive GST/tax reconciliation & confidence/uncertainty flagging
"""

import hashlib
import io
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple
from PIL import Image, ImageOps

ALLOWED_RECEIPT_EXTENSIONS = {".jpg", ".jpeg", ".png", ".pdf"}
DISCOUNT_TYPES = (
    "item",
    "coupon",
    "promo",
    "bogo",
    "loyalty",
    "cashback",
    "bank_offer",
    "platform",
    "delivery",
    "invoice",
)


def compute_bytes_sha256(chunks: List[bytes]) -> str:
    h = hashlib.sha256()
    for chunk in chunks:
        h.update(chunk)
    return h.hexdigest()


def prepare_receipt_media(
    files: List[Tuple[str, bytes, Optional[str]]],
    storage_dir: Path,
    receipt_id: str,
    max_pdf_pages: int = 6,
) -> Dict[str, Any]:
    """
    Validate and persist original uploaded receipt files (JPG, JPEG, PNG, PDF),
    render PDF pages / EXIF-transpose & resize working copies for vision extraction,
    and extract embedded PDF text where available.
    """
    if not files:
        raise ValueError("No receipt files provided.")

    receipt_dir = storage_dir / receipt_id
    receipt_dir.mkdir(parents=True, exist_ok=True)
    work_dir = receipt_dir / "_vision_pages"
    work_dir.mkdir(parents=True, exist_ok=True)

    stored_rel_paths: List[str] = []
    vision_image_paths: List[str] = []
    extracted_texts: List[str] = []
    raw_chunks: List[bytes] = []
    primary_filename = files[0][0] or "receipt.jpg"
    primary_mime = files[0][2] or ""

    for idx, (orig_name, content, mime_type) in enumerate(files, 1):
        if not content:
            raise ValueError(f"Uploaded file '{orig_name}' is empty.")
        ext = Path(orig_name or "").suffix.lower()
        if not ext and mime_type:
            if "pdf" in mime_type.lower():
                ext = ".pdf"
            elif "png" in mime_type.lower():
                ext = ".png"
            else:
                ext = ".jpg"
        if ext not in ALLOWED_RECEIPT_EXTENSIONS:
            raise ValueError(
                f"Unsupported file format '{ext or orig_name}'. Supported formats: JPG, JPEG, PNG, PDF."
            )

        raw_chunks.append(content)
        safe_orig_stem = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in Path(orig_name).stem)[:40] or f"page_{idx}"
        stored_name = f"{idx:02d}_{safe_orig_stem}{ext}"
        stored_path = receipt_dir / stored_name
        stored_path.write_bytes(content)
        stored_rel_paths.append(str(stored_path))

        if ext == ".pdf":
            pdf_pages, pdf_text = _process_pdf_bytes(content, work_dir, idx, max_pdf_pages=max_pdf_pages)
            vision_image_paths.extend(pdf_pages)
            if pdf_text:
                extracted_texts.append(pdf_text)
        else:
            vision_path = work_dir / f"page_{idx:02d}.jpg"
            with Image.open(io.BytesIO(content)) as raw_img:
                transposed = ImageOps.exif_transpose(raw_img)
                rgb_img = transposed.convert("RGB")
                rgb_img.thumbnail((1280, 1280))
                rgb_img.save(str(vision_path), format="JPEG", quality=88)
            vision_image_paths.append(str(vision_path))

    return {
        "stored_paths": stored_rel_paths,
        "vision_image_paths": vision_image_paths,
        "raw_extracted_text": "\n\n".join(extracted_texts).strip() or None,
        "content_hash": compute_bytes_sha256(raw_chunks),
        "primary_filename": primary_filename,
        "primary_mime": primary_mime or ("application/pdf" if primary_filename.lower().endswith(".pdf") else "image/jpeg"),
    }


def _process_pdf_bytes(
    pdf_bytes: bytes,
    work_dir: Path,
    file_index: int,
    max_pdf_pages: int = 6,
) -> Tuple[List[str], str]:
    """Extract embedded text and render PDF pages as JPEG images using PyMuPDF (fallback pypdf)."""
    rendered_paths: List[str] = []
    text_parts: List[str] = []

    try:
        import fitz  # PyMuPDF

        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        try:
            page_count = min(len(doc), max_pdf_pages)
            for p_idx in range(page_count):
                page = doc[p_idx]
                txt = (page.get_text("text") or "").strip()
                if txt:
                    text_parts.append(txt)
                pix = page.get_pixmap(dpi=160)
                img_bytes = pix.tobytes("png")
                out_path = work_dir / f"pdf_{file_index}_p{p_idx + 1}.jpg"
                with Image.open(io.BytesIO(img_bytes)) as img:
                    rgb = img.convert("RGB")
                    rgb.thumbnail((1280, 1280))
                    rgb.save(str(out_path), format="JPEG", quality=88)
                rendered_paths.append(str(out_path))
        finally:
            doc.close()
        return rendered_paths, "\n".join(text_parts).strip()
    except ImportError:
        pass

    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(pdf_bytes))
        for page in reader.pages[:max_pdf_pages]:
            txt = (page.extract_text() or "").strip()
            if txt:
                text_parts.append(txt)
        return rendered_paths, "\n".join(text_parts).strip()
    except Exception as exc:
        raise ValueError(f"Could not read PDF receipt: {exc}")


def reconcile_receipt_financials(receipt: Dict[str, Any]) -> Dict[str, Any]:
    """
    Reconcile items, item-level discounts, receipt-level discounts, taxes (inclusive/exclusive),
    additional charges, round-off, grand total, and amount paid without double-counting.
    """
    items = receipt.get("items") or []
    discounts = receipt.get("discounts") or []

    sum_original_items = 0.0
    sum_final_items = 0.0
    sum_item_discounts = 0.0
    fee_lines_sum = 0.0
    tax_lines_sum = 0.0
    discount_lines_sum = 0.0
    uncertain_item_names: List[str] = []

    has_delivery_line = False
    has_tax_line = False

    for itm in items:
        itype = (itm.get("item_type") or "PRODUCT").upper()
        final_p = float(itm.get("price") if itm.get("price") is not None else (itm.get("line_price") or 0.0))
        disc = max(0.0, float(itm.get("discount") if itm.get("discount") is not None else (itm.get("item_discount") or 0.0)))
        orig_p = itm.get("original_price") if itm.get("original_price") is not None else itm.get("original_amount")
        if orig_p is None:
            orig_p_val = round(final_p + disc, 2)
        else:
            orig_p_val = float(orig_p)
            # If user/AI gave original_price and discount, ensure final_p consistency isn't lost;
            # if discount is 0 and orig_p_val > final_p, derive item discount without altering final_p.
            if disc == 0.0 and orig_p_val > final_p:
                disc = round(orig_p_val - final_p, 2)

        if itype == "DISCOUNT":
            discount_lines_sum += abs(final_p)
        elif itype == "TAX":
            has_tax_line = True
            tax_lines_sum += final_p
        elif itype in ("FEE", "ADJUSTMENT"):
            if "delivery" in str(itm.get("name") or "").lower():
                has_delivery_line = True
            fee_lines_sum += final_p
        else:
            sum_original_items += orig_p_val
            sum_final_items += final_p
            sum_item_discounts += disc
            if itm.get("uncertain") or itm.get("uncertain_flag"):
                uncertain_item_names.append(str(itm.get("normalized_name") or itm.get("name") or "Item"))

    # Separate receipt-level discounts that are NOT already subtracted inside item prices
    receipt_discounts_unallocated = 0.0
    post_payment_cashback = 0.0
    unclear_discount_allocation = False

    for d in discounts:
        amt = abs(float(d.get("amount") or 0.0))
        if amt <= 0:
            continue
        dtype = str(d.get("type") or "invoice").lower()
        allocated = bool(d.get("allocated_to_items", False))
        if allocated:
            # Already reflected in item final prices; do not double-subtract
            continue
        if dtype == "cashback":
            # Cashback typically does not reduce invoice grand_total unless explicit; track in savings
            post_payment_cashback += amt
        else:
            receipt_discounts_unallocated += amt

    # Also account for explicit DISCOUNT line items if not already listed in `discounts`
    if discount_lines_sum > 0 and receipt_discounts_unallocated == 0.0:
        receipt_discounts_unallocated = discount_lines_sum

    # Fallback if receipt has a top-level total_discount when neither item_discounts nor receipt_discounts list captured it
    printed_total_discount = receipt.get("total_discount")
    if printed_total_discount is not None:
        printed_disc_val = abs(float(printed_total_discount))
        captured_disc = round(sum_item_discounts + receipt_discounts_unallocated, 2)
        if captured_disc == 0.0 and printed_disc_val > 0:
            receipt_discounts_unallocated = printed_disc_val
            unclear_discount_allocation = True

    # Taxes
    cgst = float(receipt.get("cgst") or 0.0)
    sgst = float(receipt.get("sgst") or 0.0)
    igst = float(receipt.get("igst") or 0.0)
    other_taxes = float(receipt.get("other_taxes") or 0.0)
    header_taxes = round(cgst + sgst + igst + other_taxes, 2)
    if header_taxes == 0.0 and receipt.get("tax_total") is not None:
        header_taxes = float(receipt.get("tax_total") or 0.0)
    effective_taxes = tax_lines_sum if has_tax_line and header_taxes == 0.0 else header_taxes

    # Additional charges (avoid double-counting fee lines vs header fee fields)
    delivery = 0.0 if has_delivery_line else float(receipt.get("delivery_charge") or 0.0)
    handling = float(receipt.get("handling_charge") or 0.0)
    packaging = float(receipt.get("packaging_charge") or 0.0)
    platform = float(receipt.get("platform_fee") or 0.0)
    other_charges = float(receipt.get("other_charges") or 0.0)
    header_charges = round(delivery + handling + packaging + platform + other_charges, 2)
    if header_charges == 0.0 and receipt.get("fees_total") is not None and fee_lines_sum == 0.0:
        header_charges = float(receipt.get("fees_total") or 0.0)
    total_charges = round(fee_lines_sum + header_charges, 2)

    round_off = float(receipt.get("round_off") or 0.0)

    # Tax inclusive vs exclusive resolution
    grand_total = receipt.get("bill_total") if receipt.get("bill_total") is not None else receipt.get("grand_total")
    grand_total_val = float(grand_total) if grand_total is not None else None

    expected_exclusive = round(sum_final_items - receipt_discounts_unallocated + total_charges + effective_taxes + round_off, 2)
    expected_inclusive = round(sum_final_items - receipt_discounts_unallocated + total_charges + round_off, 2)

    tax_inclusive = receipt.get("tax_inclusive")
    if tax_inclusive is None:
        if grand_total_val is not None and effective_taxes > 0:
            if abs(grand_total_val - expected_inclusive) <= 1.0 and abs(grand_total_val - expected_exclusive) > 1.0:
                tax_inclusive = True
            else:
                tax_inclusive = False
        else:
            tax_inclusive = False

    computed_expected_total = expected_inclusive if tax_inclusive else expected_exclusive

    # Check if cashback WAS deducted from grand_total
    if (
        grand_total_val is not None
        and post_payment_cashback > 0
        and abs(grand_total_val - round(computed_expected_total - post_payment_cashback, 2)) <= 1.0
    ):
        receipt_discounts_unallocated = round(receipt_discounts_unallocated + post_payment_cashback, 2)
        computed_expected_total = round(computed_expected_total - post_payment_cashback, 2)

    reconciliation_diff = 0.0
    reconciliation_ok = True
    if grand_total_val is not None:
        reconciliation_diff = round(grand_total_val - computed_expected_total, 2)
        reconciliation_ok = abs(reconciliation_diff) <= 1.0

    # Flags & confidence checks
    flags: List[str] = []
    if grand_total_val is None:
        flags.append("Missing grand total on receipt — please verify final payable amount.")
    if not reconciliation_ok:
        flags.append(
            f"Receipt reconciliation difference of ₹{abs(reconciliation_diff):.2f} "
            f"(printed ₹{grand_total_val:.2f} vs computed ₹{computed_expected_total:.2f})."
        )
    if uncertain_item_names:
        flags.append(
            f"Uncertain extraction on {len(uncertain_item_names)} item(s): {', '.join(uncertain_item_names[:4])}."
        )
    for uf in receipt.get("uncertain_fields") or []:
        flags.append(f"Uncertain field: {uf}.")
    if unclear_discount_allocation:
        flags.append("Receipt-level discount could not be allocated to specific items and is kept at receipt level.")

    amount_paid = receipt.get("amount_paid")
    balance_due = receipt.get("balance_due")
    if amount_paid is not None and grand_total_val is not None:
        paid_gap = round(grand_total_val - float(amount_paid), 2)
        if abs(paid_gap) > 1.0 and (balance_due is None or abs(float(balance_due) - paid_gap) > 1.0):
            flags.append(
                f"Amount paid (₹{float(amount_paid):.2f}) differs from grand total (₹{grand_total_val:.2f})."
            )

    confidence = receipt.get("confidence")
    if confidence is not None and float(confidence) < 0.7:
        flags.append(f"Low AI extraction confidence ({float(confidence) * 100:.0f}%). Please review carefully.")

    total_savings = round(sum_item_discounts + receipt_discounts_unallocated + post_payment_cashback, 2)

    return {
        "subtotal_original": round(sum_original_items, 2),
        "subtotal_after_item_discounts": round(sum_final_items, 2),
        "item_discounts_total": round(sum_item_discounts, 2),
        "receipt_discounts_total": round(receipt_discounts_unallocated, 2),
        "cashback_total": round(post_payment_cashback, 2),
        "total_savings": total_savings,
        "taxes_total": round(effective_taxes, 2),
        "tax_inclusive": bool(tax_inclusive),
        "charges_total": round(total_charges, 2),
        "round_off": round(round_off, 2),
        "computed_expected_total": computed_expected_total,
        "grand_total": grand_total_val,
        "reconciliation_diff": reconciliation_diff,
        "reconciliation_ok": reconciliation_ok,
        "review_required": len(flags) > 0,
        "flags": flags,
    }
