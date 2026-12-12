"""
Receipt Media Processor, Discount Distinction, and Financial Reconciliation Engine
Handles:
- JPG/JPEG/PNG/WebP/PDF multi-page preprocessing & local archival
- Optional PaddleOCR text extraction (sequential before Vision)
- SHA-256 content fingerprinting
- Item-level vs receipt-level discount separation (no double-counting)
- Deterministic Python financial validation & discrepancy attribution
"""

import hashlib
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

from backend.core.config import settings
from backend.ocr.ocr_service import shared_ocr_service
from backend.ocr.pdf_processor import (
    detect_media_format,
    normalize_image_for_processing,
    render_pdf_bytes_to_pages,
    rotate_image_in_place,
)

ALLOWED_RECEIPT_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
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
    max_pdf_pages: Optional[int] = None,
    max_image_dimension: Optional[int] = None,
    max_file_size_mb: Optional[int] = None,
    run_ocr: bool = True,
) -> Dict[str, Any]:
    """
    Validate and persist original uploaded receipt files (JPEG, PNG, WebP, PDF),
    render PDF pages / EXIF-transpose & resize working copies, extract embedded PDF text,
    and optionally run PaddleOCR sequentially before Vision.
    """
    if not files:
        raise ValueError("No receipt files provided.")

    eff_max_pages = int(max_pdf_pages if max_pdf_pages is not None else settings.RECEIPT_MAX_PAGES)
    eff_max_dim = int(max_image_dimension if max_image_dimension is not None else settings.RECEIPT_MAX_IMAGE_DIMENSION)
    eff_max_bytes = int(max_file_size_mb if max_file_size_mb is not None else settings.RECEIPT_MAX_FILE_SIZE_MB) * 1024 * 1024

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
    page_truncation_warnings: List[str] = []

    for idx, (orig_name, content, mime_type) in enumerate(files, 1):
        if not content:
            raise ValueError(f"Uploaded file '{orig_name}' is empty.")
        if len(content) > eff_max_bytes:
            raise ValueError(
                f"Uploaded file '{orig_name}' exceeds maximum size limit ({eff_max_bytes // (1024 * 1024)} MB)."
            )

        fmt = detect_media_format(orig_name or "", content, mime_type)
        ext_map = {"jpeg": ".jpg", "png": ".png", "webp": ".webp", "pdf": ".pdf"}
        ext = Path(orig_name or "").suffix.lower()
        if ext not in ALLOWED_RECEIPT_EXTENSIONS:
            ext = ext_map[fmt]

        raw_chunks.append(content)
        safe_orig_stem = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in Path(orig_name).stem)[:40] or f"page_{idx}"
        stored_name = f"{idx:02d}_{safe_orig_stem}{ext}"
        stored_path = receipt_dir / stored_name
        stored_path.write_bytes(content)
        stored_rel_paths.append(str(stored_path))

        if fmt == "pdf":
            pdf_res = render_pdf_bytes_to_pages(
                content,
                work_dir,
                file_index=idx,
                max_pdf_pages=eff_max_pages,
                max_dimension=eff_max_dim,
            )
            vision_image_paths.extend(pdf_res["page_image_paths"])
            if pdf_res["combined_text"]:
                extracted_texts.append(pdf_res["combined_text"])
            if pdf_res.get("truncated"):
                page_truncation_warnings.append(
                    f"PDF '{orig_name}' has {pdf_res['total_pages']} pages; processed first {eff_max_pages} pages."
                )
        else:
            vision_path = work_dir / f"page_{idx:02d}.jpg"
            normalize_image_for_processing(content, vision_path, max_dimension=eff_max_dim)
            vision_image_paths.append(str(vision_path))

    ocr_result_dict: Optional[Dict[str, Any]] = None
    ocr_status = "Disabled"
    if run_ocr and settings.ENABLE_PADDLEOCR and vision_image_paths:
        ocr_res = shared_ocr_service.extract_text_from_images(vision_image_paths)
        ocr_result_dict = ocr_res.model_dump()
        ocr_status = ocr_res.status
        if ocr_res.ok:
            for page in getattr(ocr_res, "pages", None) or []:
                rot = int(getattr(page, "rotation_ccw", 0) or 0)
                src = getattr(page, "source_path", None)
                if rot in (90, 180, 270) and src:
                    rotate_image_in_place(Path(src), rot)
        if ocr_res.ok and ocr_res.full_text:
            # Keep embedded digital PDF text first if present; otherwise use OCR text
            if not extracted_texts:
                extracted_texts.append(ocr_res.full_text)
            elif len("\n".join(extracted_texts).strip()) < 30:
                extracted_texts.append(ocr_res.full_text)

    if not primary_mime:
        low_name = primary_filename.lower()
        if low_name.endswith(".pdf"):
            primary_mime = "application/pdf"
        elif low_name.endswith(".png"):
            primary_mime = "image/png"
        elif low_name.endswith(".webp"):
            primary_mime = "image/webp"
        else:
            primary_mime = "image/jpeg"

    return {
        "stored_paths": stored_rel_paths,
        "vision_image_paths": vision_image_paths,
        "raw_extracted_text": "\n\n".join(extracted_texts).strip() or None,
        "ocr_status": ocr_status,
        "ocr_result": ocr_result_dict,
        "page_warnings": page_truncation_warnings,
        "content_hash": compute_bytes_sha256(raw_chunks),
        "primary_filename": primary_filename,
        "primary_mime": primary_mime,
    }


def reconcile_receipt_financials(receipt: Dict[str, Any]) -> Dict[str, Any]:
    """
    Deterministic Python financial validation & reconciliation engine.
    The LLM is NEVER the source of truth for totals.
    Validates:
    - qty * unit_price vs item original/final totals
    - item-level vs receipt-level discounts (no double-counting)
    - GST inclusive vs exclusive pricing
    - delivery, handling, packaging, platform & other charges
    - printed subtotal vs items sum & printed grand total vs computed expected total
    Never silently alters receipt values to force totals to match.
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
    item_math_warnings: List[str] = []

    has_delivery_line = False
    has_tax_line = False

    for itm in items:
        itype = (itm.get("item_type") or "PRODUCT").upper()
        qty = float(itm.get("qty") if itm.get("qty") is not None else (itm.get("quantity") or 1.0))
        unit_price = itm.get("unit_price")
        final_p = float(itm.get("price") if itm.get("price") is not None else (itm.get("line_price") or 0.0))
        disc = max(0.0, float(itm.get("discount") if itm.get("discount") is not None else (itm.get("item_discount") or 0.0)))
        orig_p = itm.get("original_price") if itm.get("original_price") is not None else itm.get("original_amount")
        if orig_p is None:
            orig_p_val = round(final_p + disc, 2)
        else:
            orig_p_val = float(orig_p)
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
            if unit_price is not None and qty > 0:
                calc_orig = round(qty * float(unit_price), 2)
                # Also accept per-kg / per-L rate when qty is recorded in g or ml (e.g. 500 g * ₹90/kg = ₹45)
                item_unit = str(itm.get("unit") or "").strip().lower()
                per_base_matches = False
                if item_unit in ("g", "gm", "gms", "gram", "grams", "ml"):
                    calc_base = round((qty / 1000.0) * float(unit_price), 2)
                    per_base_matches = abs(calc_base - orig_p_val) <= 1.5 or abs(calc_base - final_p) <= 1.5
                if not per_base_matches and abs(calc_orig - orig_p_val) > 1.5 and abs(calc_orig - final_p) > 1.5:
                    item_math_warnings.append(
                        f"{itm.get('normalized_name') or itm.get('name') or 'Item'}: "
                        f"{qty:g} × ₹{float(unit_price):.2f} = ₹{calc_orig:.2f} vs line ₹{orig_p_val:.2f}"
                    )
            if itm.get("uncertain") or itm.get("uncertain_flag"):
                uncertain_item_names.append(str(itm.get("normalized_name") or itm.get("name") or "Item"))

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
            continue
        if dtype == "cashback":
            post_payment_cashback += amt
        else:
            receipt_discounts_unallocated += amt

    if discount_lines_sum > 0 and receipt_discounts_unallocated == 0.0:
        receipt_discounts_unallocated = discount_lines_sum

    printed_total_discount = receipt.get("total_discount")
    if printed_total_discount is not None:
        printed_disc_val = abs(float(printed_total_discount))
        captured_disc = round(sum_item_discounts + receipt_discounts_unallocated, 2)
        if captured_disc == 0.0 and printed_disc_val > 0:
            receipt_discounts_unallocated = printed_disc_val
            unclear_discount_allocation = True

    cgst = float(receipt.get("cgst") or 0.0)
    sgst = float(receipt.get("sgst") or 0.0)
    igst = float(receipt.get("igst") or 0.0)
    other_taxes = float(receipt.get("other_taxes") or 0.0)
    header_taxes = round(cgst + sgst + igst + other_taxes, 2)
    if header_taxes == 0.0 and receipt.get("tax_total") is not None:
        header_taxes = float(receipt.get("tax_total") or 0.0)
    effective_taxes = tax_lines_sum if has_tax_line and header_taxes == 0.0 else header_taxes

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

    # Identify fields contributing to any discrepancy
    contributing_fields: List[Dict[str, Any]] = []
    printed_subtotal = receipt.get("subtotal")
    if printed_subtotal is not None:
        sub_val = float(printed_subtotal)
        if abs(sub_val - sum_final_items) > 1.0 and abs(sub_val - sum_original_items) > 1.0:
            contributing_fields.append({
                "field": "subtotal",
                "label": "Printed Subtotal vs Line Items",
                "printed": round(sub_val, 2),
                "computed": round(sum_final_items, 2),
                "difference": round(sub_val - sum_final_items, 2),
            })

    if not reconciliation_ok:
        contributing_fields.extend([
            {"field": "items_sum", "label": "Items Total (after item discounts)", "amount": round(sum_final_items, 2)},
            {"field": "receipt_discounts", "label": "Receipt-Level Discounts", "amount": round(-receipt_discounts_unallocated, 2)},
            {"field": "taxes", "label": f"GST / Taxes ({'Inclusive' if tax_inclusive else 'Exclusive'})", "amount": round(0.0 if tax_inclusive else effective_taxes, 2)},
            {"field": "charges", "label": "Delivery, Handling, Packaging & Platform Fees", "amount": round(total_charges, 2)},
            {"field": "round_off", "label": "Round Off", "amount": round(round_off, 2)},
        ])

    flags: List[str] = []
    if grand_total_val is None:
        flags.append("Missing grand total on receipt — please verify final payable amount.")
    if not reconciliation_ok:
        flags.append(
            f"Receipt reconciliation difference of ₹{abs(reconciliation_diff):.2f} "
            f"(printed ₹{grand_total_val:.2f} vs computed ₹{computed_expected_total:.2f})."
        )
    if item_math_warnings:
        flags.append(f"Item qty × unit price check flagged: {'; '.join(item_math_warnings[:3])}.")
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
            contributing_fields.append({
                "field": "amount_paid",
                "label": "Amount Paid vs Grand Total",
                "printed": round(float(amount_paid), 2),
                "computed": round(grand_total_val, 2),
                "difference": paid_gap,
            })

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
        "delivery_charge": round(delivery, 2),
        "handling_charge": round(handling, 2),
        "packaging_charge": round(packaging, 2),
        "platform_fee": round(platform, 2),
        "other_charges": round(other_charges, 2),
        "round_off": round(round_off, 2),
        "computed_expected_total": computed_expected_total,
        "grand_total": grand_total_val,
        "reconciliation_diff": reconciliation_diff,
        "reconciliation_ok": reconciliation_ok,
        "contributing_fields": contributing_fields,
        "item_math_warnings": item_math_warnings,
        "review_required": len(flags) > 0,
        "flags": flags,
    }


def build_generic_bill_adjustments(
    receipt: Dict[str, Any],
    reconcile: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Build up to 3 generic non-product adjustment items (`GST / Taxes`, `Fees & Charges`,
    `Discounts / Offers`) from extracted receipt fields so Inbox Approval stays simple
    while item totals reconcile cleanly against the net bill amount.
    """
    rec = reconcile if reconcile is not None else reconcile_receipt_financials(receipt)
    items = receipt.get("items") or []
    has_tax_line = any((i.get("item_type") or "PRODUCT").upper() == "TAX" for i in items)
    has_fee_line = any((i.get("item_type") or "PRODUCT").upper() in ("FEE", "ADJUSTMENT") for i in items)
    has_disc_line = any((i.get("item_type") or "PRODUCT").upper() == "DISCOUNT" for i in items)

    cat = str(receipt.get("category") or "Misc").strip() or "Misc"
    adjustments: List[Dict[str, Any]] = []

    taxes_val = round(float(rec.get("taxes_total") or 0.0), 2)
    if not rec.get("tax_inclusive") and taxes_val > 0.01 and not has_tax_line:
        adjustments.append({
            "name": "GST / Taxes",
            "original_description": "GST / Taxes",
            "normalized_name": "GST / Taxes",
            "category": cat,
            "qty": 1.0,
            "unit": "pcs",
            "unit_price": taxes_val,
            "price": taxes_val,
            "item_type": "TAX",
            "extraction_source": "ocr+ai",
        })

    fees_val = round(float(rec.get("charges_total") or 0.0), 2)
    if fees_val > 0.01 and not has_fee_line:
        adjustments.append({
            "name": "Fees & Charges",
            "original_description": "Fees & Charges",
            "normalized_name": "Fees & Charges",
            "category": cat,
            "qty": 1.0,
            "unit": "pcs",
            "unit_price": fees_val,
            "price": fees_val,
            "item_type": "FEE",
            "extraction_source": "ocr+ai",
        })

    disc_val = round(float(rec.get("receipt_discounts_total") or 0.0), 2)
    if disc_val > 0.01 and not has_disc_line:
        adjustments.append({
            "name": "Discounts / Offers",
            "original_description": "Discounts / Offers",
            "normalized_name": "Discounts / Offers",
            "category": cat,
            "qty": 1.0,
            "unit": "pcs",
            "unit_price": disc_val,
            "price": disc_val,
            "item_type": "DISCOUNT",
            "extraction_source": "ocr+ai",
        })

    return adjustments
