"""
Receipt Ingestion, Intelligence Preview, Duplicate Detection, and SMS-to-Receipt Linking Service
Supports:
- JPG, JPEG, PNG, PDF & multi-page receipt uploads
- Two-step Extract -> Review -> Confirm/Reject workflow
- Immutable original_ai_json + user-corrected confirmed_json audit trail
- Duplicate receipt detection & careful SMS transaction enrichment
"""

import json
import uuid
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional, Tuple
from sqlalchemy.orm import Session
from sqlalchemy import desc, func

from backend.core.config import settings
from backend.core.categories import (
    resolve_ai_category,
    resolve_category_record,
    validate_category_strict,
)
from backend.models.models import Transaction, ReceiptRecord, BillItem, ProductAlias, ApprovalHistory
from backend.ai.supervisor import agent_supervisor
from backend.services.product_service import ProductService
from backend.services.product_normalizer import clean_alias_key, normalize_product_item
from backend.services.receipt_intelligence import (
    prepare_receipt_media,
    reconcile_receipt_financials,
    build_generic_bill_adjustments,
)
from backend.services.sms_parser import normalize_masked_account, _detect_bank
from analytics.merchant_normalizer import matches_merchant, clean_merchant_name


def _parse_date_only(val: Optional[str]) -> Optional[datetime]:
    if not val:
        return None
    try:
        return datetime.strptime(str(val)[:10], "%Y-%m-%d")
    except Exception:
        return None


class ReceiptService:
    def __init__(self, db: Session):
        self.db = db
        self.product_svc = ProductService(db)
        self.receipts_dir = settings.REPO_ROOT / "data" / "receipts"

    def find_matching_transactions(
        self,
        merchant: str,
        amount: Optional[float] = None,
        receipt_date: Optional[str] = None,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        """
        Score existing transactions for linking an itemised receipt based on
        merchant similarity, transaction date proximity, and amount match.
        """
        candidates = (
            self.db.query(Transaction)
            .filter(Transaction.status != "IGNORED")
            .order_by(desc(Transaction.created_at))
            .limit(200)
            .all()
        )
        target_dt = _parse_date_only(receipt_date)
        scored: List[Dict[str, Any]] = []

        for t in candidates:
            t_amt = float(t.final_amount if t.final_amount is not None else (t.sms_amount or 0.0))
            t_dt_str = t.transaction_date or (str(t.sms_timestamp)[:10] if t.sms_timestamp else None)
            t_dt = _parse_date_only(t_dt_str)

            score = 0.0
            reasons: List[str] = []

            merch_match = bool(merchant and t.merchant and matches_merchant(merchant, t.merchant))
            if merch_match:
                score += 0.45
                reasons.append("Merchant matched")

            if amount is not None and amount > 0 and t_amt > 0:
                diff = abs(t_amt - float(amount))
                pct_diff = diff / max(t_amt, float(amount))
                if diff <= 1.0:
                    score += 0.4
                    reasons.append("Exact amount match")
                elif diff <= 10.0 or pct_diff <= 0.05:
                    score += 0.22
                    reasons.append("Close amount match")

            if target_dt and t_dt:
                days_diff = abs((target_dt - t_dt).days)
                if days_diff == 0:
                    score += 0.2
                    reasons.append("Same date")
                elif days_diff <= 1:
                    score += 0.14
                    reasons.append("Within 1 day")
                elif days_diff <= 3:
                    score += 0.07
                    reasons.append("Within 3 days")
            elif not target_dt and merch_match and amount is not None:
                score += 0.05

            if score >= 0.4:
                scored.append({
                    "txn_id": t.txn_id,
                    "date": t_dt_str,
                    "merchant": t.merchant or "Unknown",
                    "amount": t_amt,
                    "category": t.category or "Misc",
                    "status": t.status,
                    "source": t.source,
                    "has_receipt": bool(t.bill_file_id or t.bill_link or t.receipt_id or len(t.bill_items) > 0),
                    "match_score": round(min(score, 1.0), 2),
                    "match_reasons": reasons,
                })

        scored.sort(key=lambda x: (-x["match_score"], x["has_receipt"]))
        return scored[:limit]

    def detect_duplicate_receipt(
        self,
        content_hash: Optional[str] = None,
        merchant: Optional[str] = None,
        receipt_number: Optional[str] = None,
        invoice_date: Optional[str] = None,
        grand_total: Optional[float] = None,
        exclude_receipt_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Check whether the same receipt has already been uploaded or attached
        using content hash, receipt number, or merchant + date + total on an already-receipted txn.
        """
        duplicates: List[Dict[str, Any]] = []
        seen_ids = set()

        if content_hash:
            q = self.db.query(ReceiptRecord).filter(
                ReceiptRecord.content_hash == content_hash,
                ReceiptRecord.status != "REJECTED",
            )
            if exclude_receipt_id:
                q = q.filter(ReceiptRecord.receipt_id != exclude_receipt_id)
            for r in q.all():
                seen_ids.add(r.receipt_id)
                duplicates.append({
                    "type": "EXACT_FILE_HASH",
                    "receipt_id": r.receipt_id,
                    "txn_id": r.txn_id,
                    "merchant": r.merchant_name,
                    "date": r.invoice_date,
                    "grand_total": r.grand_total,
                    "status": r.status,
                    "reason": "Identical receipt file has already been uploaded.",
                })

        if merchant and receipt_number and receipt_number.strip():
            q2 = self.db.query(ReceiptRecord).filter(
                func.lower(ReceiptRecord.receipt_number) == receipt_number.strip().lower(),
                ReceiptRecord.status != "REJECTED",
            )
            if exclude_receipt_id:
                q2 = q2.filter(ReceiptRecord.receipt_id != exclude_receipt_id)
            for r in q2.all():
                if r.receipt_id in seen_ids:
                    continue
                if r.merchant_name and matches_merchant(merchant, r.merchant_name):
                    seen_ids.add(r.receipt_id)
                    duplicates.append({
                        "type": "RECEIPT_NUMBER_MATCH",
                        "receipt_id": r.receipt_id,
                        "txn_id": r.txn_id,
                        "merchant": r.merchant_name,
                        "date": r.invoice_date,
                        "grand_total": r.grand_total,
                        "status": r.status,
                        "reason": f"Receipt #{receipt_number} for {r.merchant_name} already exists.",
                    })

        if merchant and invoice_date and grand_total is not None:
            existing_rcpts = self.db.query(ReceiptRecord).filter(
                ReceiptRecord.invoice_date == invoice_date,
                ReceiptRecord.status == "CONFIRMED",
            ).all()
            for r in existing_rcpts:
                if r.receipt_id in seen_ids:
                    continue
                if (
                    r.merchant_name
                    and matches_merchant(merchant, r.merchant_name)
                    and r.grand_total is not None
                    and abs(float(r.grand_total) - float(grand_total)) <= 1.0
                ):
                    seen_ids.add(r.receipt_id)
                    duplicates.append({
                        "type": "MERCHANT_DATE_TOTAL_MATCH",
                        "receipt_id": r.receipt_id,
                        "txn_id": r.txn_id,
                        "merchant": r.merchant_name,
                        "date": r.invoice_date,
                        "grand_total": r.grand_total,
                        "status": r.status,
                        "reason": f"A confirmed receipt for {r.merchant_name} on {invoice_date} (₹{r.grand_total}) already exists.",
                    })

        return duplicates

    def _apply_learned_aliases_to_preview(self, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Enrich preview items with 6-tier product matching (aliases, brand/variant/size, embeddings) without mutating DB."""
        enriched: List[Dict[str, Any]] = []
        for idx, itm in enumerate(items, 1):
            match_res = self.product_svc.match_product_candidate(itm, use_embeddings=True)
            norm = match_res["norm"]
            item_disc = round(float(itm.get("discount") or 0.0), 2)
            orig_price = (
                round(float(itm["original_price"]), 2)
                if itm.get("original_price") is not None
                else round(norm["line_price"] + item_disc, 2)
            )
            uncertain_flag = (
                bool(itm.get("uncertain", False))
                or bool(match_res.get("needs_user_review", False))
                or (norm["category"] == "Misc" and norm["item_type"] == "PRODUCT")
            )
            enriched.append({
                "temp_id": f"tmp_{idx}",
                "name": norm["original_description"],
                "original_description": norm["original_description"],
                "normalized_name": norm["normalized_name"],
                "brand": norm["brand"] or "",
                "variant": norm["variant"] or "",
                "pack_size": norm.get("pack_size") or "",
                "category": norm["category"],
                "qty": norm["quantity"],
                "unit": norm["unit"],
                "unit_price": norm["unit_price"],
                "original_price": orig_price,
                "discount": item_disc,
                "tax": itm.get("tax"),
                "price": norm["line_price"],
                "item_type": norm["item_type"],
                "confidence": itm.get("confidence"),
                "uncertain": uncertain_flag,
                "extraction_source": itm.get("extraction_source") or "ai_vision",
                "match_confidence": match_res.get("match_confidence"),
                "match_reason": match_res.get("match_reason"),
                "matching_candidates": match_res.get("matching_candidates") or [],
            })
        return enriched

    def extract_and_create_preview(
        self,
        files: List[Tuple[str, bytes, Optional[str]]],
        user_note: str = "",
        supervisor=None,
    ) -> Dict[str, Any]:
        """
        Step 1 of Receipt Intelligence:
        - Archive original image(s)/PDF
        - Extract all receipt-level fields, line items, discounts, and taxes via Vision AI
        - Reconcile financials & flag uncertainty
        - Check duplicates & candidate SMS transactions
        - Store immutable original_ai_json in `receipts` without modifying ledger transactions yet.
        """
        receipt_id = f"rcpt_{uuid.uuid4().hex[:12]}"
        media = prepare_receipt_media(files, self.receipts_dir, receipt_id)

        sup = supervisor or agent_supervisor
        ai_res = sup.process_receipt(
            image_paths=media["vision_image_paths"] or None,
            raw_text_hint=media.get("raw_extracted_text"),
            ocr_result=media.get("ocr_result"),
            user_note=user_note,
            filename=media["primary_filename"],
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        ocr_json_str = json.dumps(media.get("ocr_result")) if media.get("ocr_result") else None
        if not ai_res.get("ok") or not isinstance(ai_res.get("data"), dict):
            # Still persist failed/review-required receipt record so user can inspect or manually fill!
            err_msg = ai_res.get("error") or "Automatic extraction failed or receipt was blurry."
            fallback_data = {
                "merchant": "Unknown Merchant",
                "bill_total": None,
                "category": "Misc",
                "items": [],
                "discounts": [],
                "confidence": 0.0,
                "uncertain_fields": ["receipt_unreadable"],
            }
            rec = ReceiptRecord(
                receipt_id=receipt_id,
                status="REVIEW_REQUIRED",
                file_paths=json.dumps(media["stored_paths"]),
                original_filename=media["primary_filename"],
                mime_type=media["primary_mime"],
                content_hash=media["content_hash"],
                raw_extracted_text=media.get("raw_extracted_text"),
                original_ai_json=json.dumps({"error": err_msg, "raw": fallback_data}),
                merchant_name="Unknown Merchant",
                transaction_category="Misc",
                ai_confidence=0.0,
                review_required=1,
                flags_json=json.dumps([err_msg] + (media.get("page_warnings") or [])),
                ocr_status=media.get("ocr_status"),
                ocr_json=ocr_json_str,
                created_at=now_iso,
                updated_at=now_iso,
            )
            self.db.add(rec)
            self.db.commit()
            return {
                "ok": True,
                "extraction_ok": False,
                "error": err_msg,
                "receipt_id": receipt_id,
                "status": "REVIEW_REQUIRED",
                "receipt": self._build_preview_payload(rec, fallback_data, reconcile_receipt_financials(fallback_data)),
                "duplicates": self.detect_duplicate_receipt(content_hash=media["content_hash"], exclude_receipt_id=receipt_id),
                "sms_candidates": [],
            }

        data = dict(ai_res["data"])
        confidence = float(ai_res.get("confidence") or 0.85)
        data["confidence"] = confidence
        data["items"] = self._apply_learned_aliases_to_preview(data.get("items") or [])
        reconcile = reconcile_receipt_financials(data)

        duplicates = self.detect_duplicate_receipt(
            content_hash=media["content_hash"],
            merchant=data.get("merchant"),
            receipt_number=data.get("receipt_number"),
            invoice_date=data.get("invoice_date"),
            grand_total=data.get("bill_total"),
            exclude_receipt_id=receipt_id,
        )
        if duplicates:
            reconcile["flags"].append(duplicates[0]["reason"])
            reconcile["review_required"] = True
        for pw in media.get("page_warnings") or []:
            reconcile["flags"].append(pw)
            reconcile["review_required"] = True

        status = "REVIEW_REQUIRED" if reconcile["review_required"] else "EXTRACTED_PREVIEW"

        rec = ReceiptRecord(
            receipt_id=receipt_id,
            status=status,
            file_paths=json.dumps(media["stored_paths"]),
            original_filename=media["primary_filename"],
            mime_type=media["primary_mime"],
            content_hash=media["content_hash"],
            raw_extracted_text=data.get("raw_text") or media.get("raw_extracted_text"),
            original_ai_json=json.dumps(data),
            merchant_name=data.get("merchant"),
            merchant_address=data.get("merchant_address"),
            receipt_number=data.get("receipt_number"),
            invoice_date=data.get("invoice_date"),
            invoice_time=data.get("invoice_time"),
            gstin=data.get("gstin"),
            payment_method=data.get("payment_method"),
            linked_account_or_card=data.get("linked_account_or_card"),
            transaction_category=data.get("category") or "Misc",
            subtotal=data.get("subtotal"),
            total_discount=data.get("total_discount"),
            taxable_amount=data.get("taxable_amount"),
            cgst=data.get("cgst"),
            sgst=data.get("sgst"),
            igst=data.get("igst"),
            other_taxes=data.get("other_taxes"),
            tax_inclusive=1 if reconcile["tax_inclusive"] else 0,
            delivery_charge=data.get("delivery_charge"),
            handling_charge=data.get("handling_charge"),
            packaging_charge=data.get("packaging_charge"),
            platform_fee=data.get("platform_fee"),
            other_charges=data.get("other_charges"),
            round_off=data.get("round_off"),
            grand_total=data.get("bill_total"),
            amount_paid=data.get("amount_paid"),
            balance_due=data.get("balance_due"),
            discount_breakdown_json=json.dumps(data.get("discounts") or []),
            item_discounts_total=reconcile["item_discounts_total"],
            receipt_discounts_total=reconcile["receipt_discounts_total"],
            computed_expected_total=reconcile["computed_expected_total"],
            reconciliation_diff=reconcile["reconciliation_diff"],
            reconciliation_ok=1 if reconcile["reconciliation_ok"] else 0,
            ai_confidence=confidence,
            review_required=1 if reconcile["review_required"] else 0,
            flags_json=json.dumps(reconcile["flags"]),
            ocr_status=media.get("ocr_status"),
            ocr_json=ocr_json_str,
            field_sources_json=json.dumps(data.get("field_sources") or {}),
            reconciliation_details_json=json.dumps(reconcile.get("contributing_fields") or []),
            created_at=now_iso,
            updated_at=now_iso,
        )
        self.db.add(rec)
        self.db.commit()

        sms_candidates = self.find_matching_transactions(
            merchant=data.get("merchant") or "",
            amount=data.get("bill_total") or reconcile["computed_expected_total"],
            receipt_date=data.get("invoice_date"),
        )

        return {
            "ok": True,
            "extraction_ok": True,
            "receipt_id": receipt_id,
            "status": status,
            "receipt": self._build_preview_payload(rec, data, reconcile),
            "duplicates": duplicates,
            "sms_candidates": sms_candidates,
        }

    def _build_preview_payload(
        self,
        rec: ReceiptRecord,
        data: Dict[str, Any],
        reconcile: Dict[str, Any],
    ) -> Dict[str, Any]:
        file_paths = json.loads(rec.file_paths) if rec.file_paths else []
        return {
            "receipt_id": rec.receipt_id,
            "status": rec.status,
            "original_filename": rec.original_filename,
            "mime_type": rec.mime_type,
            "file_count": len(file_paths),
            "file_url": f"/api/v1/receipts/{rec.receipt_id}/file",
            "file_urls": [f"/api/v1/receipts/{rec.receipt_id}/file?page={i}" for i in range(len(file_paths))],
            "ocr_status": getattr(rec, "ocr_status", None),
            "field_sources": data.get("field_sources") or {},
            "vision_used": data.get("vision_used", True),
            "vision_reasons": data.get("vision_reasons") or [],
            "merchant_name": data.get("merchant") or rec.merchant_name or "Unknown Merchant",
            "merchant_address": data.get("merchant_address"),
            "receipt_number": data.get("receipt_number"),
            "invoice_date": data.get("invoice_date"),
            "invoice_time": data.get("invoice_time"),
            "gstin": data.get("gstin"),
            "payment_method": data.get("payment_method"),
            "linked_account_or_card": data.get("linked_account_or_card"),
            "category": data.get("category") or rec.transaction_category or "Misc",
            "subtotal": data.get("subtotal"),
            "total_discount": data.get("total_discount"),
            "taxable_amount": data.get("taxable_amount"),
            "cgst": data.get("cgst"),
            "sgst": data.get("sgst"),
            "igst": data.get("igst"),
            "other_taxes": data.get("other_taxes"),
            "tax_inclusive": reconcile["tax_inclusive"],
            "delivery_charge": data.get("delivery_charge"),
            "handling_charge": data.get("handling_charge"),
            "packaging_charge": data.get("packaging_charge"),
            "platform_fee": data.get("platform_fee"),
            "other_charges": data.get("other_charges"),
            "round_off": data.get("round_off"),
            "grand_total": data.get("bill_total") if data.get("bill_total") is not None else rec.grand_total,
            "amount_paid": data.get("amount_paid"),
            "balance_due": data.get("balance_due"),
            "items": data.get("items") or [],
            "discounts": data.get("discounts") or [],
            "raw_extracted_text": rec.raw_extracted_text,
            "ai_confidence": rec.ai_confidence,
            "reconciliation": reconcile,
        }

    def confirm_receipt(
        self,
        receipt_id: str,
        payload: Dict[str, Any],
        target_txn_id: Optional[str] = None,
        approve_now: bool = True,
    ) -> Dict[str, Any]:
        """
        Step 2 of Receipt Intelligence:
        Persist user-reviewed & corrected receipt data while preserving `original_ai_json`.
        Creates a new transaction (APPROVED or PENDING_APPROVAL) or enriches `target_txn_id`.
        """
        rec = self.db.query(ReceiptRecord).filter(ReceiptRecord.receipt_id == receipt_id).first()
        if not rec:
            raise ValueError(f"Receipt '{receipt_id}' not found.")

        raw_cat = payload.get("category")
        validated_cat: Optional[str] = (
            validate_category_strict(raw_cat, db_or_conn=self.db)
            if isinstance(raw_cat, str) and raw_cat.strip() and raw_cat.strip() != "__ignore__"
            else None
        )
        items_in = payload.get("items") or []
        validated_items: List[Dict[str, Any]] = []
        for itm in items_in:
            item_cat = validate_category_strict(itm.get("category") or "Misc", db_or_conn=self.db)
            price_val = float(itm.get("price") if itm.get("price") is not None else (itm.get("line_price") or 0.0))
            disc_val = round(max(0.0, float(itm.get("discount") or 0.0)), 2)
            orig_val = (
                round(float(itm["original_price"]), 2)
                if itm.get("original_price") is not None
                else round(price_val + disc_val, 2)
            )
            item_verified = (
                bool(itm.get("verified_by_user"))
                if itm.get("verified_by_user") is not None
                else True
            )
            validated_items.append({
                "name": str(itm.get("original_description") or itm.get("name") or "Item").strip(),
                "original_description": str(itm.get("original_description") or itm.get("name") or "Item").strip(),
                "normalized_name": str(itm.get("normalized_name") or itm.get("name") or "Item").strip(),
                "brand": (itm.get("brand") or "").strip() or None,
                "variant": (itm.get("variant") or "").strip() or None,
                "pack_size": itm.get("pack_size").strip() if isinstance(itm.get("pack_size"), str) else None,
                "category": item_cat,
                "qty": float(itm.get("qty") or 1.0),
                "unit": str(itm.get("unit") or "pcs").strip(),
                "unit_price": float(itm["unit_price"]) if itm.get("unit_price") is not None else None,
                "original_price": orig_val,
                "discount": disc_val,
                "tax": float(itm["tax"]) if itm.get("tax") is not None else None,
                "price": price_val,
                "item_type": str(itm.get("item_type") or "PRODUCT").upper(),
                "uncertain": False if item_verified else bool(itm.get("uncertain", False)),
                "verified_by_user": item_verified,
                "extraction_source": "user_confirmed" if item_verified else (itm.get("extraction_source") or "ai_receipt"),
                "match_confidence": itm.get("match_confidence") or 1.0,
                "match_reason": itm.get("match_reason") or "User confirmed during receipt review",
            })

        reconcile_input = {**payload, "items": validated_items, "bill_total": payload.get("grand_total")}
        reconcile = reconcile_receipt_financials(reconcile_input)

        now_iso = datetime.now(timezone.utc).isoformat()
        merchant_clean = clean_merchant_name(str(payload.get("merchant_name") or "")) or str(payload.get("merchant_name") or "Unknown Merchant").strip()
        grand_total = payload.get("grand_total")
        final_payable = (
            float(payload["amount_paid"])
            if payload.get("amount_paid") is not None
            else (float(grand_total) if grand_total is not None else reconcile["computed_expected_total"])
        )
        file_paths = json.loads(rec.file_paths) if rec.file_paths else []
        primary_file_path = file_paths[0] if file_paths else None

        # Derive overall category from dominant product item category when user omitted bill category
        inferred_txn_cat = validated_cat
        if not inferred_txn_cat and validated_items:
            cat_spend: Dict[str, float] = {}
            for vi in validated_items:
                if vi.get("item_type") == "PRODUCT":
                    c = vi.get("category") or "Misc"
                    cat_spend[c] = cat_spend.get(c, 0.0) + float(vi.get("price") or 0.0)
            if cat_spend:
                inferred_txn_cat = max(cat_spend.items(), key=lambda kv: kv[1])[0]

        if target_txn_id:
            txn = self.db.query(Transaction).filter(Transaction.txn_id == target_txn_id).first()
            if not txn:
                raise ValueError(f"Target transaction '{target_txn_id}' not found.")
            txn.merchant = merchant_clean
            if validated_cat is not None:
                txn.category = validated_cat
            elif not txn.category:
                txn.category = inferred_txn_cat or "Misc"
            t_crec = resolve_category_record(txn.category, db_or_conn=self.db)
            txn.category_id = t_crec["category_id"] if t_crec else "cat_misc"
            txn.bill_amount = float(grand_total) if grand_total is not None else final_payable
            txn.receipt_id = receipt_id
            txn.receipt_number = payload.get("receipt_number") or txn.receipt_number
            txn.receipt_image_path = primary_file_path
            if payload.get("payment_method"):
                txn.payment_mode = payload["payment_method"]
            if payload.get("linked_account_or_card"):
                raw_acc = str(payload["linked_account_or_card"]).strip()
                norm_acc = normalize_masked_account(raw_acc)
                det_bank = _detect_bank(raw_acc)
                if det_bank and not txn.bank_name:
                    txn.bank_name = det_bank
                if norm_acc and not txn.masked_account:
                    txn.masked_account = norm_acc
            if approve_now and txn.status != "APPROVED":
                txn.status = "APPROVED"
                txn.approved_at = txn.approved_at or now_iso
                txn.is_spend = 1
                if not txn.final_amount:
                    txn.final_amount = final_payable
            txn.updated_at = now_iso
            txn_id = txn.txn_id
        else:
            txn_id = f"rcpt_{uuid.uuid4().hex[:10]}"
            dt_str = payload.get("invoice_date") or datetime.now().strftime("%Y-%m-%d")
            chosen_txn_cat = inferred_txn_cat or "Misc"
            t_crec = resolve_category_record(chosen_txn_cat, db_or_conn=self.db)
            txn = Transaction(
                txn_id=txn_id,
                sms_timestamp=now_iso,
                transaction_date=dt_str,
                raw_sms=f"Receipt upload: {merchant_clean}" + (f" (#{payload.get('receipt_number')})" if payload.get("receipt_number") else ""),
                payment_mode=payload.get("payment_method") or "UPI",
                bank_name=_detect_bank(str(payload.get("linked_account_or_card") or "")),
                masked_account=normalize_masked_account(payload.get("linked_account_or_card")),
                sms_amount=final_payable,
                final_amount=final_payable,
                merchant=merchant_clean,
                bill_amount=float(grand_total) if grand_total is not None else final_payable,
                category=chosen_txn_cat,
                category_id=t_crec["category_id"] if t_crec else "cat_misc",
                description=payload.get("summary") or f"Receipt from {merchant_clean}",
                user_note=payload.get("linked_account_or_card") or "",
                is_spend=1,
                parse_check="OK" if reconcile["reconciliation_ok"] else "MISMATCH",
                status="APPROVED" if approve_now else "PENDING_APPROVAL",
                source="receipt_upload",
                month_key=dt_str[:7],
                receipt_id=receipt_id,
                receipt_number=payload.get("receipt_number"),
                receipt_image_path=primary_file_path,
                created_at=now_iso,
                updated_at=now_iso,
                approved_at=now_iso if approve_now else None,
            )
            self.db.add(txn)
            self.db.flush()

        # Append generic TAX / FEE / DISCOUNT adjustment rows when not already passed
        extra_adj_items = build_generic_bill_adjustments(
            {**reconcile_input, "category": txn.category},
            reconcile=reconcile,
        )
        items_to_save = list(validated_items) + extra_adj_items

        # Persist line items + learn user corrections in aliases
        saved_items = self.product_svc.save_transaction_items(
            txn_id=txn_id,
            raw_items=items_to_save,
            printed_bill_total=float(grand_total) if grand_total is not None else final_payable,
            fees_total=None if extra_adj_items else reconcile["charges_total"],
            tax_total=None if extra_adj_items else (0.0 if reconcile["tax_inclusive"] else reconcile["taxes_total"]),
            discount_total=None if extra_adj_items else reconcile["receipt_discounts_total"],
            round_off=reconcile.get("round_off"),
            receipt_id=receipt_id,
            replace_existing=True,
        )

        # Save user corrections as high-priority aliases so future extractions reuse them
        for itm in validated_items:
            if itm["item_type"] == "PRODUCT" and itm["original_description"]:
                ak = clean_alias_key(itm["original_description"])
                al = self.db.query(ProductAlias).filter(ProductAlias.normalized_alias == ak).first()
                if al and al.product:
                    c_rec = resolve_category_record(itm["category"], db_or_conn=self.db)
                    c_id = c_rec["category_id"] if c_rec else "cat_misc"
                    al.product.canonical_name = itm["normalized_name"]
                    al.product.category = itm["category"]
                    al.product.category_id = c_id
                    if itm["variant"]:
                        al.product.variant = itm["variant"]
                    al.source = "user_correction"
                    al.category = itm["category"]
                    al.category_id = c_id
                    al.updated_at = now_iso

        # Update ReceiptRecord (preserving original_ai_json!)
        orig_ai = {}
        if rec.original_ai_json:
            try:
                orig_ai = json.loads(rec.original_ai_json)
            except Exception:
                orig_ai = {}
        field_sources = json.loads(rec.field_sources_json) if getattr(rec, "field_sources_json", None) else dict(orig_ai.get("field_sources") or {})
        if orig_ai:
            if (payload.get("merchant_name") or "") != (orig_ai.get("merchant") or ""):
                field_sources["merchant_name"] = "user_corrected"
            if payload.get("grand_total") != orig_ai.get("bill_total"):
                field_sources["grand_total"] = "user_corrected"
            if payload.get("invoice_date") != orig_ai.get("invoice_date"):
                field_sources["invoice_date"] = "user_corrected"
            if payload.get("payment_method") != orig_ai.get("payment_method"):
                field_sources["payment_method"] = "user_corrected"

        rec.txn_id = txn_id
        rec.status = "CONFIRMED"
        rec.confirmed_json = json.dumps(payload)
        rec.field_sources_json = json.dumps(field_sources)
        rec.reconciliation_details_json = json.dumps(reconcile.get("contributing_fields") or [])
        self.db.add(ApprovalHistory(
            txn_id=txn_id,
            previous_status="EXTRACTED_PREVIEW",
            new_status=txn.status,
            approval_action="RECEIPT_CONFIRMED",
            comments=f"User confirmed receipt {receipt_id} (Grand total: ₹{final_payable:.2f})",
            created_at=now_iso,
        ))
        rec.merchant_name = merchant_clean
        rec.merchant_address = payload.get("merchant_address")
        rec.receipt_number = payload.get("receipt_number")
        rec.invoice_date = payload.get("invoice_date")
        rec.invoice_time = payload.get("invoice_time")
        rec.gstin = payload.get("gstin")
        rec.payment_method = payload.get("payment_method")
        rec.linked_account_or_card = payload.get("linked_account_or_card")
        rec.transaction_category = validated_cat or txn.category
        rec.category_id = txn.category_id
        rec.subtotal = payload.get("subtotal")
        rec.total_discount = payload.get("total_discount")
        rec.taxable_amount = payload.get("taxable_amount")
        rec.cgst = payload.get("cgst")
        rec.sgst = payload.get("sgst")
        rec.igst = payload.get("igst")
        rec.other_taxes = payload.get("other_taxes")
        rec.tax_inclusive = 1 if reconcile["tax_inclusive"] else 0
        rec.delivery_charge = payload.get("delivery_charge")
        rec.handling_charge = payload.get("handling_charge")
        rec.packaging_charge = payload.get("packaging_charge")
        rec.platform_fee = payload.get("platform_fee")
        rec.other_charges = payload.get("other_charges")
        rec.round_off = payload.get("round_off")
        rec.grand_total = grand_total
        rec.amount_paid = final_payable
        rec.balance_due = payload.get("balance_due")
        rec.discount_breakdown_json = json.dumps(payload.get("discounts") or [])
        rec.item_discounts_total = reconcile["item_discounts_total"]
        rec.receipt_discounts_total = reconcile["receipt_discounts_total"]
        rec.computed_expected_total = reconcile["computed_expected_total"]
        rec.reconciliation_diff = reconcile["reconciliation_diff"]
        rec.reconciliation_ok = 1 if reconcile["reconciliation_ok"] else 0
        rec.review_required = 0
        rec.flags_json = json.dumps(reconcile["flags"])
        rec.confirmed_at = now_iso
        rec.updated_at = now_iso

        self.db.commit()
        return {
            "ok": True,
            "receipt_id": receipt_id,
            "txn_id": txn_id,
            "status": txn.status,
            "items_saved": len(saved_items["items"]),
            "reconciliation": reconcile,
        }

    def reject_receipt(self, receipt_id: str, reason: Optional[str] = None) -> Dict[str, Any]:
        rec = self.db.query(ReceiptRecord).filter(ReceiptRecord.receipt_id == receipt_id).first()
        if not rec:
            raise ValueError(f"Receipt '{receipt_id}' not found.")
        rec.status = "REJECTED"
        rec.updated_at = datetime.now(timezone.utc).isoformat()
        if reason:
            flags = json.loads(rec.flags_json) if rec.flags_json else []
            flags.append(f"Rejected by user: {reason}")
            rec.flags_json = json.dumps(flags)
        self.db.commit()
        return {"ok": True, "receipt_id": receipt_id, "status": "REJECTED"}

    def get_receipt_detail(self, receipt_id: str) -> Optional[Dict[str, Any]]:
        rec = self.db.query(ReceiptRecord).filter(ReceiptRecord.receipt_id == receipt_id).first()
        if not rec:
            return None
        file_paths = json.loads(rec.file_paths) if rec.file_paths else []
        original_ai = json.loads(rec.original_ai_json) if rec.original_ai_json else None
        confirmed = json.loads(rec.confirmed_json) if rec.confirmed_json else None
        discounts = json.loads(rec.discount_breakdown_json) if rec.discount_breakdown_json else []
        flags = json.loads(rec.flags_json) if rec.flags_json else []
        return {
            "receipt_id": rec.receipt_id,
            "txn_id": rec.txn_id,
            "status": rec.status,
            "original_filename": rec.original_filename,
            "mime_type": rec.mime_type,
            "file_count": len(file_paths),
            "file_urls": [f"/api/v1/receipts/{rec.receipt_id}/file?page={i}" for i in range(len(file_paths))],
            "raw_extracted_text": rec.raw_extracted_text,
            "original_ai_extraction": original_ai,
            "confirmed_data": confirmed,
            "merchant_name": rec.merchant_name,
            "merchant_address": rec.merchant_address,
            "receipt_number": rec.receipt_number,
            "invoice_date": rec.invoice_date,
            "invoice_time": rec.invoice_time,
            "gstin": rec.gstin,
            "payment_method": rec.payment_method,
            "linked_account_or_card": rec.linked_account_or_card,
            "transaction_category": rec.transaction_category,
            "subtotal": rec.subtotal,
            "total_discount": rec.total_discount,
            "taxable_amount": rec.taxable_amount,
            "cgst": rec.cgst,
            "sgst": rec.sgst,
            "igst": rec.igst,
            "other_taxes": rec.other_taxes,
            "tax_inclusive": bool(rec.tax_inclusive) if rec.tax_inclusive is not None else None,
            "delivery_charge": rec.delivery_charge,
            "handling_charge": rec.handling_charge,
            "packaging_charge": rec.packaging_charge,
            "platform_fee": rec.platform_fee,
            "other_charges": rec.other_charges,
            "round_off": rec.round_off,
            "grand_total": rec.grand_total,
            "amount_paid": rec.amount_paid,
            "balance_due": rec.balance_due,
            "discounts": discounts,
            "item_discounts_total": rec.item_discounts_total,
            "receipt_discounts_total": rec.receipt_discounts_total,
            "computed_expected_total": rec.computed_expected_total,
            "reconciliation_diff": rec.reconciliation_diff,
            "reconciliation_ok": bool(rec.reconciliation_ok),
            "ai_confidence": rec.ai_confidence,
            "review_required": bool(rec.review_required),
            "flags": flags,
            "ocr_status": getattr(rec, "ocr_status", None),
            "ocr_result": json.loads(rec.ocr_json) if getattr(rec, "ocr_json", None) else None,
            "field_sources": json.loads(rec.field_sources_json) if getattr(rec, "field_sources_json", None) else {},
            "reconciliation_details": json.loads(rec.reconciliation_details_json) if getattr(rec, "reconciliation_details_json", None) else [],
            "created_at": rec.created_at,
            "confirmed_at": rec.confirmed_at,
        }

    def get_receipt_file_path(self, receipt_id: str, page: int = 0) -> Optional[Path]:
        rec = self.db.query(ReceiptRecord).filter(ReceiptRecord.receipt_id == receipt_id).first()
        if not rec or not rec.file_paths:
            return None
        paths = json.loads(rec.file_paths)
        if page < 0 or page >= len(paths):
            return None
        p = Path(paths[page]).resolve()
        root = self.receipts_dir.resolve()
        if root not in p.parents or not p.is_file():
            return None
        return p

    # ── Existing direct attachment helpers preserved ────────────────────────
    def attach_receipt_to_transaction(
        self,
        txn_id: str,
        items: List[Dict[str, Any]],
        bill_total: Optional[float] = None,
        merchant: Optional[str] = None,
        category: Optional[str] = None,
        bill_link: Optional[str] = None,
        fees_total: Optional[float] = None,
        tax_total: Optional[float] = None,
        discount_total: Optional[float] = None,
        is_ai_category: bool = True,
    ) -> Dict[str, Any]:
        txn = self.db.query(Transaction).filter(Transaction.txn_id == txn_id).first()
        if not txn:
            raise ValueError(f"Transaction '{txn_id}' not found.")

        now_iso = datetime.now(timezone.utc).isoformat()
        if merchant and (not txn.merchant or txn.merchant.lower() in ("unknown", "unknown payee", "unknown merchant")):
            txn.merchant = clean_merchant_name(merchant) or merchant.strip()
        if bill_total is not None:
            txn.bill_amount = float(bill_total)
        if category and (not txn.category or txn.category == "Misc"):
            if is_ai_category:
                txn.category, _ = resolve_ai_category(category, db_or_conn=self.db)
            else:
                txn.category = validate_category_strict(category, db_or_conn=self.db)
            crec = resolve_category_record(txn.category, db_or_conn=self.db)
            txn.category_id = crec["category_id"] if crec else "cat_misc"
        if bill_link:
            txn.bill_link = bill_link

        ref_amt = txn.final_amount if txn.final_amount is not None else txn.sms_amount
        if bill_total is not None and ref_amt is not None:
            if abs(float(bill_total) - float(ref_amt)) > 1.0:
                txn.parse_check = "MISMATCH"
            elif txn.parse_check in (None, "", "OK (SMS Only)", "OK (From Note)"):
                txn.parse_check = "OK"

        txn.updated_at = now_iso
        self.db.flush()

        saved = self.product_svc.save_transaction_items(
            txn_id=txn_id,
            raw_items=items,
            bill_link=bill_link or txn.bill_link or "",
            printed_bill_total=bill_total,
            fees_total=fees_total,
            tax_total=tax_total,
            discount_total=discount_total,
            replace_existing=True,
        )

        return {
            "ok": True,
            "action": "LINKED_TO_EXISTING",
            "txn_id": txn.txn_id,
            "merchant": txn.merchant,
            "category": txn.category,
            "final_amount": txn.final_amount,
            "bill_amount": txn.bill_amount,
            "parse_check": txn.parse_check,
            "items_saved": len(saved["items"]),
            "reconciliation": saved["reconciliation"],
        }

    def ingest_receipt_payload(
        self,
        merchant: str,
        items: List[Dict[str, Any]],
        bill_total: Optional[float] = None,
        category: str = "Groceries",
        receipt_date: Optional[str] = None,
        user_note: str = "",
        target_txn_id: Optional[str] = None,
        auto_link: bool = True,
        create_if_unmatched: bool = True,
        approve_immediately: bool = False,
        fees_total: Optional[float] = None,
        tax_total: Optional[float] = None,
        discount_total: Optional[float] = None,
        is_ai_category: bool = False,
    ) -> Dict[str, Any]:
        if target_txn_id:
            return self.attach_receipt_to_transaction(
                txn_id=target_txn_id,
                items=items,
                bill_total=bill_total,
                merchant=merchant,
                category=category,
                fees_total=fees_total,
                tax_total=tax_total,
                discount_total=discount_total,
                is_ai_category=is_ai_category,
            )

        candidates = self.find_matching_transactions(
            merchant=merchant,
            amount=bill_total,
            receipt_date=receipt_date,
        )

        high_matches = [c for c in candidates if c["match_score"] >= 0.85 and not c["has_receipt"]]
        if auto_link and len(high_matches) == 1:
            return self.attach_receipt_to_transaction(
                txn_id=high_matches[0]["txn_id"],
                items=items,
                bill_total=bill_total,
                merchant=merchant,
                category=category,
                fees_total=fees_total,
                tax_total=tax_total,
                discount_total=discount_total,
                is_ai_category=is_ai_category,
            )

        if candidates and not create_if_unmatched:
            return {
                "ok": True,
                "action": "NEEDS_CONFIRMATION",
                "extracted": {
                    "merchant": merchant,
                    "bill_total": bill_total,
                    "category": category,
                    "date": receipt_date,
                    "items": items,
                },
                "candidates": candidates,
            }

        now_iso = datetime.now(timezone.utc).isoformat()
        txn_id = f"rcpt_{uuid.uuid4().hex[:10]}"
        dt_str = receipt_date or datetime.now().strftime("%Y-%m-%d")
        resolved_cat = (
            resolve_ai_category(category, db_or_conn=self.db)[0]
            if is_ai_category
            else validate_category_strict(category, db_or_conn=self.db)
        )
        t_crec = resolve_category_record(resolved_cat, db_or_conn=self.db)
        computed_sum = sum(float(i.get("price") or i.get("line_price") or 0.0) for i in items)
        final_amt = float(bill_total) if bill_total is not None else round(computed_sum, 2)

        txn = Transaction(
            txn_id=txn_id,
            sms_timestamp=now_iso,
            transaction_date=dt_str,
            raw_sms=user_note or f"Receipt upload: {merchant}",
            payment_mode="UPI",
            sms_amount=final_amt,
            final_amount=final_amt,
            merchant=clean_merchant_name(merchant) or merchant or "Unknown Merchant",
            bill_amount=bill_total if bill_total is not None else final_amt,
            category=resolved_cat,
            category_id=t_crec["category_id"] if t_crec else "cat_misc",
            description=user_note or f"Itemised receipt from {merchant}",
            user_note=user_note,
            is_spend=1,
            parse_check="OK",
            status="APPROVED" if approve_immediately else "PENDING_APPROVAL",
            source="receipt_upload",
            month_key=dt_str[:7],
            created_at=now_iso,
            updated_at=now_iso,
            approved_at=now_iso if approve_immediately else None,
        )
        self.db.add(txn)
        self.db.flush()

        saved = self.product_svc.save_transaction_items(
            txn_id=txn_id,
            raw_items=items,
            printed_bill_total=bill_total,
            fees_total=fees_total,
            tax_total=tax_total,
            discount_total=discount_total,
            replace_existing=True,
        )

        return {
            "ok": True,
            "action": "CREATED_NEW",
            "txn_id": txn_id,
            "merchant": txn.merchant,
            "category": txn.category,
            "final_amount": txn.final_amount,
            "bill_amount": txn.bill_amount,
            "status": txn.status,
            "items_saved": len(saved["items"]),
            "reconciliation": saved["reconciliation"],
            "possible_matches": candidates,
        }

    def ingest_receipt_image(
        self,
        image_bytes: bytes,
        filename: str = "receipt.jpg",
        user_note: str = "",
        receipt_date: Optional[str] = None,
        target_txn_id: Optional[str] = None,
        auto_link: bool = True,
        create_if_unmatched: bool = False,
        supervisor=None,
    ) -> Dict[str, Any]:
        sup = supervisor or agent_supervisor
        ai_res = sup.process_receipt(
            image_bytes=image_bytes,
            user_note=user_note,
            filename=filename,
        )
        if not ai_res.get("ok") or not isinstance(ai_res.get("data"), dict):
            return {
                "ok": False,
                "error": ai_res.get("error") or "Receipt image extraction failed.",
            }

        data = ai_res["data"]
        return self.ingest_receipt_payload(
            merchant=data.get("merchant") or "Unknown Merchant",
            items=data.get("items") or [],
            bill_total=data.get("bill_total"),
            category=data.get("category") or "Misc",
            receipt_date=receipt_date or data.get("invoice_date"),
            user_note=user_note or data.get("summary") or "",
            target_txn_id=target_txn_id,
            auto_link=auto_link,
            create_if_unmatched=create_if_unmatched,
            fees_total=data.get("fees_total"),
            tax_total=data.get("tax_total"),
            discount_total=data.get("discount_total"),
            is_ai_category=True,
        )
