import React, { useState } from 'react';
import {
  Upload,
  Plus,
  Trash2,
  CheckCircle2,
  Check,
  AlertTriangle,
  Split,
  GitMerge,
  Eye,
  XCircle,
  FileText,
  Sparkles,
} from 'lucide-react';
import { api } from '../../lib/api';
import { DEFAULT_CATEGORIES } from '../../lib/categories';
import { formatCurrency, formatDate, friendlyErrorMessage } from '../../lib/format';
import { ReceiptMatchCandidate } from '../../types';
import { Modal, Button, Input, Select, Badge, useToast } from '../ui';

interface UploadReceiptModalProps {
  isOpen: boolean;
  currency: string;
  categories?: string[];
  onClose: () => void;
  onCompleted: () => void;
}

interface ReviewItem {
  temp_id: string;
  name: string;
  original_description: string;
  normalized_name: string;
  brand: string;
  variant: string;
  pack_size: string;
  category: string;
  qty: number;
  unit: string;
  unit_price: number | null;
  original_price: number;
  discount: number;
  tax: number | null;
  price: number;
  item_type: string;
  uncertain: boolean;
  verified?: boolean;
  user_corrected?: boolean;
  extraction_source?: string;
  match_confidence?: number | null;
  match_reason?: string | null;
  matching_candidates?: any[];
}

interface ReviewDiscount {
  type: string;
  label: string;
  amount: number;
  allocated_to_items: boolean;
}

const DISCOUNT_TYPES = [
  { value: 'coupon', label: 'Coupon Discount' },
  { value: 'promo', label: 'Promotional Discount' },
  { value: 'bogo', label: 'Buy-One-Get-One (BOGO)' },
  { value: 'loyalty', label: 'Loyalty / Membership' },
  { value: 'cashback', label: 'Cashback' },
  { value: 'bank_offer', label: 'Bank / Card Offer' },
  { value: 'platform', label: 'Platform Discount' },
  { value: 'delivery', label: 'Delivery Discount' },
  { value: 'invoice', label: 'Overall Invoice Discount' },
];

export const UploadReceiptModal: React.FC<UploadReceiptModalProps> = ({
  isOpen,
  currency,
  categories = DEFAULT_CATEGORIES,
  onClose,
  onCompleted,
}) => {
  const { showToast } = useToast();

  // Mode: upload (step 1) -> review (step 2) or manual entry
  const [step, setStep] = useState<'upload' | 'review'>('upload');
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [uploadNote, setUploadNote] = useState<string>('');
  const [extracting, setExtracting] = useState<boolean>(false);

  // Extracted Receipt Preview State
  const [receiptId, setReceiptId] = useState<string | null>(null);
  const [fileUrl, setFileUrl] = useState<string | null>(null);
  const [fileUrls, setFileUrls] = useState<string[]>([]);
  const [mimeType, setMimeType] = useState<string>('');
  const [showOriginalPreview, setShowOriginalPreview] = useState<boolean>(false);
  const [aiConfidence, setAiConfidence] = useState<number | null>(null);
  const [ocrStatus, setOcrStatus] = useState<string | null>(null);
  const [fieldSources, setFieldSources] = useState<Record<string, string>>({});
  const [contributingFields, setContributingFields] = useState<any[]>([]);
  const [duplicates, setDuplicates] = useState<any[]>([]);
  const [smsCandidates, setSmsCandidates] = useState<ReceiptMatchCandidate[]>([]);
  const [selectedSmsTxnId, setSelectedSmsTxnId] = useState<string>('');

  // Section A: Receipt Details
  const [merchantName, setMerchantName] = useState<string>('');
  const [merchantAddress, setMerchantAddress] = useState<string>('');
  const [receiptNumber, setReceiptNumber] = useState<string>('');
  const [invoiceDate, setInvoiceDate] = useState<string>(() => new Date().toISOString().split('T')[0]);
  const [invoiceTime, setInvoiceTime] = useState<string>('');
  const [gstin, setGstin] = useState<string>('');
  const [paymentMethod, setPaymentMethod] = useState<string>('UPI');
  const [linkedAccount, setLinkedAccount] = useState<string>('');

  // Section B: Purchased Products
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [selectedForMerge, setSelectedForMerge] = useState<string[]>([]);

  // Section C: Discounts & Charges
  const [discounts, setDiscounts] = useState<ReviewDiscount[]>([]);
  const [cgst, setCgst] = useState<string>('');
  const [sgst, setSgst] = useState<string>('');
  const [igst, setIgst] = useState<string>('');
  const [otherTaxes, setOtherTaxes] = useState<string>('');
  const [taxInclusive, setTaxInclusive] = useState<boolean>(false);
  const [deliveryCharge, setDeliveryCharge] = useState<string>('');
  const [handlingCharge, setHandlingCharge] = useState<string>('');
  const [packagingCharge, setPackagingCharge] = useState<string>('');
  const [platformFee, setPlatformFee] = useState<string>('');
  const [otherCharges, setOtherCharges] = useState<string>('');
  const [roundOff, setRoundOff] = useState<string>('');

  // Section D & E: Payment Summary & Classification
  const [subtotal, setSubtotal] = useState<string>('');
  const [grandTotal, setGrandTotal] = useState<string>('');
  const [amountPaid, setAmountPaid] = useState<string>('');
  const [balanceDue, setBalanceDue] = useState<string>('');
  const [category, setCategory] = useState<string>('Groceries');
  const [summary, setSummary] = useState<string>('');
  const [approveNow, setApproveNow] = useState<boolean>(true);

  const [flags, setFlags] = useState<string[]>([]);
  const [saving, setSaving] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const resetAll = () => {
    setStep('upload');
    setSelectedFiles([]);
    setUploadNote('');
    setReceiptId(null);
    setFileUrl(null);
    setFileUrls([]);
    setMimeType('');
    setShowOriginalPreview(false);
    setAiConfidence(null);
    setOcrStatus(null);
    setFieldSources({});
    setContributingFields([]);
    setDuplicates([]);
    setSmsCandidates([]);
    setSelectedSmsTxnId('');
    setMerchantName('');
    setMerchantAddress('');
    setReceiptNumber('');
    setInvoiceDate(new Date().toISOString().split('T')[0]);
    setInvoiceTime('');
    setGstin('');
    setPaymentMethod('UPI');
    setLinkedAccount('');
    setItems([]);
    setSelectedForMerge([]);
    setDiscounts([]);
    setCgst('');
    setSgst('');
    setIgst('');
    setOtherTaxes('');
    setTaxInclusive(false);
    setDeliveryCharge('');
    setHandlingCharge('');
    setPackagingCharge('');
    setPlatformFee('');
    setOtherCharges('');
    setRoundOff('');
    setSubtotal('');
    setGrandTotal('');
    setAmountPaid('');
    setBalanceDue('');
    setCategory('Groceries');
    setSummary('');
    setApproveNow(true);
    setFlags([]);
    setError(null);
  };

  const handleClose = () => {
    resetAll();
    onClose();
  };

  const numOrNull = (val: string): number | null => {
    if (!val.trim()) return null;
    const n = parseFloat(val);
    return Number.isFinite(n) ? n : null;
  };

  const handleExtractUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (selectedFiles.length === 0) {
      setError('Please select one or more receipt images (JPG, PNG) or a PDF.');
      return;
    }
    try {
      setExtracting(true);
      setError(null);
      const fd = new FormData();
      selectedFiles.forEach((f) => fd.append('files', f));
      fd.append('user_note', uploadNote.trim());

      const res = await api.extractReceiptPreview(fd);
      const r = res.receipt;

      setReceiptId(res.receipt_id);
      setFileUrl(r.file_url || null);
      setFileUrls(r.file_urls || (r.file_url ? [r.file_url] : []));
      setMimeType(r.mime_type || '');
      setAiConfidence(r.ai_confidence ?? null);
      setOcrStatus(r.ocr_status || null);
      setFieldSources(r.field_sources || {});
      setContributingFields(r.reconciliation?.contributing_fields || []);
      setDuplicates(res.duplicates || []);
      setSmsCandidates(res.sms_candidates || []);
      setSelectedSmsTxnId('');

      setMerchantName(r.merchant_name || '');
      setMerchantAddress(r.merchant_address || '');
      setReceiptNumber(r.receipt_number || '');
      setInvoiceDate(r.invoice_date || new Date().toISOString().split('T')[0]);
      setInvoiceTime(r.invoice_time || '');
      setGstin(r.gstin || '');
      setPaymentMethod(r.payment_method || 'UPI');
      setLinkedAccount(r.linked_account_or_card || '');
      setCategory((r.items || []).length > 0 ? '__ignore__' : (categories.includes(r.category) ? r.category : 'Misc'));

      setItems(
        (r.items || []).map((itm: any, idx: number) => ({
          temp_id: itm.temp_id || `item_${idx}`,
          name: itm.name || itm.normalized_name || 'Item',
          original_description: itm.original_description || itm.name || 'Item',
          normalized_name: itm.normalized_name || itm.name || 'Item',
          brand: itm.brand || '',
          variant: itm.variant || '',
          pack_size: itm.pack_size || '',
          category: categories.includes(itm.category) ? itm.category : (itm.category || 'Misc'),
          qty: Number(itm.qty || 1),
          unit: itm.unit || 'pcs',
          unit_price: itm.unit_price ?? null,
          original_price: Number(itm.original_price ?? itm.price ?? 0),
          discount: Number(itm.discount || 0),
          tax: itm.tax ?? null,
          price: Number(itm.price ?? 0),
          item_type: itm.item_type || 'PRODUCT',
          uncertain: Boolean(itm.uncertain),
          verified: false,
          user_corrected: false,
          extraction_source: itm.extraction_source || 'ai_vision',
          match_confidence: itm.match_confidence ?? null,
          match_reason: itm.match_reason ?? null,
          matching_candidates: itm.matching_candidates || [],
        }))
      );
      setDiscounts(
        (r.discounts || []).map((d: any) => ({
          type: d.type || 'invoice',
          label: d.label || 'Discount',
          amount: Number(d.amount || 0),
          allocated_to_items: Boolean(d.allocated_to_items),
        }))
      );

      setCgst(r.cgst != null ? String(r.cgst) : '');
      setSgst(r.sgst != null ? String(r.sgst) : '');
      setIgst(r.igst != null ? String(r.igst) : '');
      setOtherTaxes(r.other_taxes != null ? String(r.other_taxes) : '');
      setTaxInclusive(Boolean(r.tax_inclusive));
      setDeliveryCharge(r.delivery_charge != null ? String(r.delivery_charge) : '');
      setHandlingCharge(r.handling_charge != null ? String(r.handling_charge) : '');
      setPackagingCharge(r.packaging_charge != null ? String(r.packaging_charge) : '');
      setPlatformFee(r.platform_fee != null ? String(r.platform_fee) : '');
      setOtherCharges(r.other_charges != null ? String(r.other_charges) : '');
      setRoundOff(r.round_off != null ? String(r.round_off) : '');
      setSubtotal(r.subtotal != null ? String(r.subtotal) : '');
      setGrandTotal(r.grand_total != null ? String(r.grand_total) : '');
      setAmountPaid(r.amount_paid != null ? String(r.amount_paid) : '');
      setBalanceDue(r.balance_due != null ? String(r.balance_due) : '');
      setFlags(r.reconciliation?.flags || []);
      setStep('review');

      if (!res.extraction_ok) {
        showToast('AI could not read all fields cleanly — please review and enter missing items.', 'warning');
      } else if ((res.duplicates || []).length > 0) {
        showToast('Possible duplicate receipt detected! Review warnings before saving.', 'warning');
      }
    } catch (err) {
      setError(friendlyErrorMessage(err, 'Failed to process receipt upload.'));
    } finally {
      setExtracting(false);
    }
  };

  const startManualReview = () => {
    setReceiptId(null);
    setItems([
      {
        temp_id: `item_${Date.now()}`,
        name: '',
        original_description: '',
        normalized_name: '',
        brand: '',
        variant: '',
        pack_size: '',
        category: categories.includes('Groceries') ? 'Groceries' : (categories[0] || 'Misc'),
        qty: 1,
        unit: 'L',
        unit_price: null,
        original_price: 0,
        discount: 0,
        tax: null,
        price: 0,
        item_type: 'PRODUCT',
        uncertain: false,
        user_corrected: true,
        extraction_source: 'user_manual',
      },
    ]);
    setStep('review');
  };

  // Live financial calculations for Section D
  const itemFinalSum = items
    .filter((i) => i.item_type === 'PRODUCT')
    .reduce((acc, i) => acc + (Number(i.price) || 0), 0);
  const itemDiscountsSum = items
    .filter((i) => i.item_type === 'PRODUCT')
    .reduce((acc, i) => acc + (Number(i.discount) || 0), 0);
  const unallocatedReceiptDiscounts = discounts
    .filter((d) => !d.allocated_to_items && d.type !== 'cashback')
    .reduce((acc, d) => acc + (Number(d.amount) || 0), 0);
  const cashbackTotal = discounts
    .filter((d) => d.type === 'cashback')
    .reduce((acc, d) => acc + (Number(d.amount) || 0), 0);
  const taxesSum =
    (numOrNull(cgst) || 0) +
    (numOrNull(sgst) || 0) +
    (numOrNull(igst) || 0) +
    (numOrNull(otherTaxes) || 0);
  const chargesSum =
    (numOrNull(deliveryCharge) || 0) +
    (numOrNull(handlingCharge) || 0) +
    (numOrNull(packagingCharge) || 0) +
    (numOrNull(platformFee) || 0) +
    (numOrNull(otherCharges) || 0);
  const roundOffVal = numOrNull(roundOff) || 0;
  const expectedTotal =
    itemFinalSum - unallocatedReceiptDiscounts + chargesSum + (taxInclusive ? 0 : taxesSum) + roundOffVal;
  const grandTotalNum = numOrNull(grandTotal);
  const reconciliationDiff = grandTotalNum != null ? grandTotalNum - expectedTotal : 0;
  const isReconciled = grandTotalNum == null || Math.abs(reconciliationDiff) <= 1.0;

  const effectiveRateMultiplier = (qty: number, unit: string): number => {
    const u = (unit || '').toLowerCase();
    return u === 'g' || u === 'ml' ? qty / 1000 : qty;
  };

  const rateUnitLabel = (unit: string): string => {
    const u = (unit || 'pcs').toLowerCase();
    if (u === 'g' || u === 'kg') return 'kg';
    if (u === 'ml' || u === 'l') return 'L';
    return u;
  };

  const updateItemField = (tempId: string, patch: Partial<ReviewItem>) => {
    setItems((prev) =>
      prev.map((itm) => {
        if (itm.temp_id !== tempId) return itm;
        const next = { ...itm, ...patch, user_corrected: true, uncertain: patch.uncertain ?? false };
        if (
          ('qty' in patch || 'unit_price' in patch || 'unit' in patch) &&
          next.unit_price != null &&
          !('original_price' in patch) &&
          !('price' in patch)
        ) {
          const calcOrig = Math.max(
            0,
            Number((effectiveRateMultiplier(next.qty || 0, next.unit) * next.unit_price).toFixed(2))
          );
          next.original_price = calcOrig;
          next.price = Math.max(0, Number((calcOrig - (next.discount || 0)).toFixed(2)));
        } else if ('original_price' in patch || 'discount' in patch) {
          if (!('price' in patch)) {
            next.price = Math.max(0, Number(((next.original_price || 0) - (next.discount || 0)).toFixed(2)));
          }
        }
        return next;
      })
    );
  };

  const handleSplitItem = (tempId: string) => {
    const idx = items.findIndex((i) => i.temp_id === tempId);
    if (idx === -1) return;
    const src = items[idx];
    const halfQty = Number((src.qty / 2).toFixed(3)) || 1;
    const halfOrig = Number((src.original_price / 2).toFixed(2));
    const halfDisc = Number((src.discount / 2).toFixed(2));
    const halfPrice = Number((src.price / 2).toFixed(2));
    const first: ReviewItem = { ...src, qty: halfQty, original_price: halfOrig, discount: halfDisc, price: halfPrice };
    const second: ReviewItem = {
      ...src,
      temp_id: `split_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      qty: Number((src.qty - halfQty).toFixed(3)) || 1,
      original_price: Number((src.original_price - halfOrig).toFixed(2)),
      discount: Number((src.discount - halfDisc).toFixed(2)),
      price: Number((src.price - halfPrice).toFixed(2)),
    };
    const next = [...items];
    next.splice(idx, 1, first, second);
    setItems(next);
  };

  const handleMergeSelectedItems = () => {
    if (selectedForMerge.length < 2) return;
    const targets = items.filter((i) => selectedForMerge.includes(i.temp_id));
    if (targets.length < 2) return;
    const base = targets[0];
    const merged: ReviewItem = {
      ...base,
      qty: Number(targets.reduce((a, b) => a + b.qty, 0).toFixed(3)),
      original_price: Number(targets.reduce((a, b) => a + b.original_price, 0).toFixed(2)),
      discount: Number(targets.reduce((a, b) => a + b.discount, 0).toFixed(2)),
      price: Number(targets.reduce((a, b) => a + b.price, 0).toFixed(2)),
    };
    const remaining = items.filter((i) => !selectedForMerge.includes(i.temp_id));
    setItems([merged, ...remaining]);
    setSelectedForMerge([]);
    showToast(`Merged ${targets.length} line items.`, 'success');
  };

  const handleConfirmSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!merchantName.trim()) {
      setError('Merchant name is required.');
      return;
    }
    const validItems = items.filter((i) => (i.normalized_name || i.name).trim());
    if (validItems.length === 0) {
      setError('Add at least one item before confirming.');
      return;
    }

    try {
      setSaving(true);
      setError(null);

      if (receiptId) {
        const res = await api.confirmReceipt(receiptId, {
          merchant_name: merchantName.trim(),
          merchant_address: merchantAddress.trim() || null,
          receipt_number: receiptNumber.trim() || null,
          invoice_date: invoiceDate || null,
          invoice_time: invoiceTime.trim() || null,
          gstin: gstin.trim() || null,
          payment_method: paymentMethod || 'UPI',
          linked_account_or_card: linkedAccount.trim() || null,
          category: category === '__ignore__' ? null : category,
          summary: summary.trim() || `Receipt from ${merchantName.trim()}`,
          subtotal: numOrNull(subtotal),
          total_discount: Number((itemDiscountsSum + unallocatedReceiptDiscounts).toFixed(2)),
          cgst: numOrNull(cgst),
          sgst: numOrNull(sgst),
          igst: numOrNull(igst),
          other_taxes: numOrNull(otherTaxes),
          tax_inclusive: taxInclusive,
          delivery_charge: numOrNull(deliveryCharge),
          handling_charge: numOrNull(handlingCharge),
          packaging_charge: numOrNull(packagingCharge),
          platform_fee: numOrNull(platformFee),
          other_charges: numOrNull(otherCharges),
          round_off: numOrNull(roundOff),
          grand_total: grandTotalNum ?? Number(expectedTotal.toFixed(2)),
          amount_paid: numOrNull(amountPaid),
          balance_due: numOrNull(balanceDue),
          items: validItems.map((i) => ({
            name: i.original_description || i.normalized_name || i.name,
            original_description: i.original_description || i.name || i.normalized_name,
            normalized_name: i.normalized_name || i.name,
            brand: i.brand || null,
            variant: i.variant || null,
            pack_size: i.pack_size || null,
            category: i.category,
            qty: i.qty || 1,
            unit: i.unit || 'pcs',
            unit_price: i.unit_price,
            original_price: i.original_price,
            discount: i.discount,
            tax: i.tax,
            price: i.price,
            item_type: i.item_type,
            verified_by_user: Boolean(i.verified),
            match_confidence: i.match_confidence ?? null,
            match_reason: i.match_reason ?? null,
          })),
          discounts,
          target_txn_id: selectedSmsTxnId || null,
          approve_now: approveNow,
        });
        showToast(
          approveNow
            ? `Receipt confirmed and approved (${res.items_saved} items saved).`
            : `Receipt saved to Inbox for final approval (${res.items_saved} items).`,
          'success'
        );
      } else {
        // Fallback manual entry path
        const res = await api.ingestReceipt({
          merchant: merchantName.trim(),
          category: category === '__ignore__' ? 'Misc' : category,
          bill_total: grandTotalNum ?? Number(expectedTotal.toFixed(2)),
          receipt_date: invoiceDate || undefined,
          user_note: summary.trim() || undefined,
          target_txn_id: selectedSmsTxnId || undefined,
          auto_link: false,
          create_if_unmatched: true,
          approve_immediately: approveNow,
          items: validItems.map((i) => ({
            name: i.normalized_name || i.name,
            category: i.category,
            qty: i.qty || 1,
            unit: i.unit || 'pcs',
            price: i.price,
            brand: i.brand || undefined,
            variant: i.variant || undefined,
            item_type: i.item_type,
          })),
        });
        showToast(`Saved receipt (${res.items_saved} items).`, 'success');
      }

      onCompleted();
      handleClose();
    } catch (err) {
      setError(friendlyErrorMessage(err, 'Could not confirm receipt.'));
    } finally {
      setSaving(false);
    }
  };

  const handleReject = async () => {
    if (receiptId) {
      try {
        setSaving(true);
        await api.rejectReceipt(receiptId, 'Discarded during review');
        showToast('Receipt discarded without affecting reports.', 'warning');
      } catch {
        // ignore
      } finally {
        setSaving(false);
      }
    }
    handleClose();
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={handleClose}
      title={step === 'upload' ? 'Upload Bill Photo or PDF' : 'Review & Confirm Extracted Receipt'}
      subtitle={
        step === 'upload'
          ? 'Supports JPG, JPEG, PNG, and PDF (single or multi-page). AI extracts items, discounts, taxes & totals.'
          : 'Inspect extracted details, fix any uncertain values, and confirm before committing to your ledger.'
      }
      maxWidthClass={step === 'review' ? 'max-w-5xl' : 'max-w-xl'}
    >
      {error && (
        <div className="mb-4 p-3 rounded-xl bg-danger-bg text-danger text-xs font-semibold border border-danger-border">
          {error}
        </div>
      )}

      {step === 'upload' ? (
        <form onSubmit={handleExtractUpload} className="space-y-4">
          <label className="block p-7 rounded-2xl border-2 border-dashed border-border bg-surface-muted text-center cursor-pointer hover:border-action transition-colors">
            <Upload className="w-7 h-7 text-action mx-auto mb-2" />
            <p className="text-sm font-bold text-ink">
              {selectedFiles.length > 0
                ? `${selectedFiles.length} file(s) selected: ${selectedFiles.map((f) => f.name).join(', ')}`
                : 'Choose bill photo(s) or PDF invoice'}
            </p>
            <p className="text-xs text-slate mt-1">
              JPG, JPEG, PNG, WebP, or PDF • Select multiple photos for multi-page physical bills
            </p>
            <input
              type="file"
              accept=".jpg,.jpeg,.png,.webp,.pdf,image/jpeg,image/png,image/webp,application/pdf"
              multiple
              className="hidden"
              onChange={(e) => setSelectedFiles(Array.from(e.target.files || []))}
            />
          </label>

          <Input
            label="Context Note (Optional)"
            value={uploadNote}
            onChange={(e) => setUploadNote(e.target.value)}
            placeholder="e.g. Zepto groceries, Dinner with family, Medical bill"
          />

          <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-border">
            <button
              type="button"
              onClick={startManualReview}
              className="text-xs font-semibold text-action hover:underline"
            >
              Or enter receipt items manually without an image
            </button>
            <div className="flex gap-2">
              <Button variant="outline" size="md" onClick={handleClose}>
                Cancel
              </Button>
              <Button
                type="submit"
                variant="primary"
                size="md"
                loading={extracting}
                icon={<Sparkles className="w-4 h-4" />}
              >
                {extracting ? 'Extracting Receipt...' : 'Extract Receipt with AI'}
              </Button>
            </div>
          </div>
        </form>
      ) : (
        <form onSubmit={handleConfirmSave} className="space-y-5 max-h-[75vh] overflow-y-auto pr-1 custom-scrollbar">
          {/* Status / Warnings / Original File Toggle */}
          <div className="flex flex-wrap items-center justify-between gap-2 p-3 rounded-xl bg-surface-muted border border-border text-xs">
            <div className="flex flex-wrap items-center gap-2">
              {aiConfidence != null && (
                <Badge tone={aiConfidence >= 0.75 ? 'success' : 'warning'}>
                  AI Confidence: {(aiConfidence * 100).toFixed(0)}%
                </Badge>
              )}
              {ocrStatus && (
                <Badge tone={ocrStatus === 'Ready' || ocrStatus === 'PDFTextFallback' ? 'teal' : 'neutral'}>
                  OCR: {ocrStatus}
                </Badge>
              )}
              <Badge tone={isReconciled ? 'success' : 'warning'}>
                {isReconciled
                  ? 'Reconciled'
                  : `Mismatch: ${formatCurrency(Math.abs(reconciliationDiff), currency)}`}
              </Badge>
              {items.some((i) => i.user_corrected) && <Badge tone="teal">User Corrected</Badge>}
              {items.some((i) => i.uncertain) && <Badge tone="warning">Uncertain Items</Badge>}
              {duplicates.length > 0 && <Badge tone="danger">Possible Duplicate Receipt</Badge>}
            </div>

            {fileUrl && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                icon={<Eye className="w-3.5 h-3.5" />}
                onClick={() => setShowOriginalPreview((v) => !v)}
              >
                {showOriginalPreview ? 'Hide Original Receipt' : 'Inspect Original Receipt'}
              </Button>
            )}
          </div>

          {duplicates.length > 0 && (
            <div className="p-3.5 rounded-xl bg-danger-bg border border-danger-border text-xs text-danger space-y-1">
              <p className="font-bold flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4" />
                Duplicate Receipt Warning
              </p>
              {duplicates.map((d, i) => (
                <p key={i}>{d.reason}</p>
              ))}
            </div>
          )}

          {(flags.length > 0 || contributingFields.length > 0) && (
            <div className="p-3.5 rounded-xl bg-warning-bg border border-warning-border text-xs text-warning space-y-2">
              <p className="font-bold flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4" />
                Financial Validation & Review Notes
              </p>
              {flags.length > 0 && (
                <ul className="list-disc pl-4 space-y-0.5">
                  {flags.map((f, idx) => (
                    <li key={idx}>{f}</li>
                  ))}
                </ul>
              )}
              {contributingFields.length > 0 && (
                <div className="pt-1.5 border-t border-warning-border/40 grid grid-cols-1 sm:grid-cols-2 gap-1.5 text-[11px]">
                  {contributingFields.map((cf, i) => (
                    <div key={i} className="flex justify-between gap-2 bg-surface/60 px-2 py-1 rounded">
                      <span>{cf.label}</span>
                      <span className="font-bold tabular-nums">
                        {cf.difference != null
                          ? `Diff ${formatCurrency(cf.difference, currency)}`
                          : formatCurrency(Number(cf.amount || 0), currency)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}

          {showOriginalPreview && (fileUrls.length > 0 || fileUrl) && (
            <div className="p-3 rounded-2xl border border-border bg-surface-muted space-y-2">
              {(fileUrls.length > 0 ? fileUrls : [fileUrl!]).map((url, pageIdx) =>
                mimeType.includes('pdf') ? (
                  <iframe
                    key={pageIdx}
                    src={url}
                    title={`Original PDF Receipt Page ${pageIdx + 1}`}
                    className="w-full h-72 rounded-xl bg-white"
                  />
                ) : (
                  <img
                    key={pageIdx}
                    src={url}
                    alt={`Original Receipt Page ${pageIdx + 1}`}
                    className="max-h-80 mx-auto object-contain rounded-xl bg-white"
                  />
                )
              )}
            </div>
          )}

          {/* Section A: Receipt Details */}
          <div className="p-4 rounded-2xl border border-border bg-surface space-y-3">
            <h4 className="text-xs font-bold uppercase tracking-wider text-slate">A. Receipt Details</h4>
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3">
              <Input
                label={`Merchant${fieldSources.merchant_name ? ` (${fieldSources.merchant_name})` : ''}`}
                value={merchantName}
                onChange={(e) => {
                  setMerchantName(e.target.value);
                  setFieldSources((prev) => ({ ...prev, merchant_name: 'user_corrected' }));
                }}
                required
              />
              <Input
                label="Invoice Date"
                type="date"
                value={invoiceDate}
                onChange={(e) => setInvoiceDate(e.target.value)}
              />
              <Input
                label="Invoice Time"
                value={invoiceTime}
                onChange={(e) => setInvoiceTime(e.target.value)}
                placeholder="HH:MM"
              />
              <Input
                label="Receipt / Invoice #"
                value={receiptNumber}
                onChange={(e) => setReceiptNumber(e.target.value)}
                placeholder="Optional"
              />
              <Input
                label="Merchant Address"
                value={merchantAddress}
                onChange={(e) => setMerchantAddress(e.target.value)}
                placeholder="Optional"
                className="sm:col-span-2"
              />
              <Input
                label="GSTIN"
                value={gstin}
                onChange={(e) => setGstin(e.target.value)}
                placeholder="Optional"
              />
              <Select
                label="Payment Method"
                value={paymentMethod}
                onChange={(e) => setPaymentMethod(e.target.value)}
              >
                {['UPI', 'Card', 'Cash', 'NetBanking'].map((m) => (
                  <option key={m} value={m}>
                    {m}
                  </option>
                ))}
              </Select>
            </div>
          </div>

          {/* Section B: Purchased Products */}
          <div className="p-4 rounded-2xl border border-border bg-surface space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate">
                B. Purchased Products ({items.filter((i) => i.verified).length}/{items.length} approved)
              </h4>
              <div className="flex flex-wrap gap-2">
                {items.some((i) => !i.verified) && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    icon={<Check className="w-3.5 h-3.5" />}
                    onClick={() =>
                      setItems((prev) => prev.map((itm) => ({ ...itm, verified: true, uncertain: false })))
                    }
                  >
                    Approve All Items
                  </Button>
                )}
                {selectedForMerge.length >= 2 && (
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    icon={<GitMerge className="w-3.5 h-3.5" />}
                    onClick={handleMergeSelectedItems}
                  >
                    Merge ({selectedForMerge.length})
                  </Button>
                )}
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  icon={<Plus className="w-3.5 h-3.5" />}
                  onClick={() =>
                    setItems([
                      ...items,
                      {
                        temp_id: `new_${Date.now()}`,
                        name: '',
                        original_description: '',
                        normalized_name: '',
                        brand: '',
                        variant: '',
                        pack_size: '',
                        category: 'Misc',
                        qty: 1,
                        unit: 'pcs',
                        unit_price: null,
                        original_price: 0,
                        discount: 0,
                        tax: null,
                        price: 0,
                        item_type: 'PRODUCT',
                        uncertain: false,
                        user_corrected: true,
                        extraction_source: 'user_manual',
                      },
                    ])
                  }
                >
                  Add Product
                </Button>
              </div>
            </div>

            <div className="space-y-2">
              {items.map((itm) => (
                <div
                  key={itm.temp_id}
                  className={`p-2.5 rounded-xl border text-xs grid grid-cols-12 gap-2 items-center ${itm.uncertain ? 'border-warning bg-warning-bg/30' : 'border-border bg-surface-muted/40'
                    }`}
                >
                  <div className="col-span-1 flex items-center justify-center">
                    <input
                      type="checkbox"
                      checked={selectedForMerge.includes(itm.temp_id)}
                      title="Select to merge items"
                      onChange={(e) =>
                        setSelectedForMerge((prev) =>
                          e.target.checked ? [...prev, itm.temp_id] : prev.filter((id) => id !== itm.temp_id)
                        )
                      }
                    />
                  </div>
                  <div className="col-span-11 sm:col-span-5 space-y-1">
                    <div className="flex items-center gap-1 flex-wrap">
                      {itm.verified ? (
                        <Badge tone="success">Item Approved</Badge>
                      ) : itm.user_corrected ? (
                        <Badge tone="teal">User Corrected</Badge>
                      ) : itm.uncertain ? (
                        <Badge tone="warning">Uncertain</Badge>
                      ) : (
                        <Badge tone="neutral">{itm.extraction_source === 'ocr' ? 'OCR' : 'AI Extracted'}</Badge>
                      )}
                      {itm.pack_size && <span className="text-[10px] text-slate">{itm.pack_size}</span>}
                    </div>
                    <input
                      type="text"
                      value={itm.normalized_name}
                      placeholder="Product Name"
                      onChange={(e) =>
                        updateItemField(itm.temp_id, {
                          normalized_name: e.target.value,
                          name: itm.original_description || e.target.value,
                        })
                      }
                      className="w-full px-2 py-1.5 rounded-lg border border-border bg-surface font-semibold text-ink"
                    />
                    <div className="grid grid-cols-4 gap-1">
                      <input
                        type="text"
                        value={itm.brand}
                        placeholder="Brand"
                        onChange={(e) => updateItemField(itm.temp_id, { brand: e.target.value })}
                        className="w-full px-2 py-1 rounded border border-border bg-surface text-[11px] text-ink"
                      />
                      <input
                        type="text"
                        value={itm.variant}
                        placeholder="Variant"
                        onChange={(e) => updateItemField(itm.temp_id, { variant: e.target.value })}
                        className="w-full px-2 py-1 rounded border border-border bg-surface text-[11px] text-ink"
                      />
                      <input
                        type="text"
                        value={itm.pack_size}
                        placeholder="Pack (e.g. 500 g)"
                        title="Fixed package size (leave blank for loose weight items like kg)"
                        onChange={(e) => updateItemField(itm.temp_id, { pack_size: e.target.value })}
                        className="w-full px-2 py-1 rounded border border-border bg-surface text-[11px] text-ink"
                      />
                      <select
                        value={itm.category}
                        onChange={(e) => updateItemField(itm.temp_id, { category: e.target.value, uncertain: false })}
                        className="w-full px-1.5 py-1 rounded border border-border bg-surface text-[11px] text-ink"
                      >
                        {!categories.includes(itm.category) && (
                          <option value={itm.category}>{itm.category}</option>
                        )}
                        {categories.map((cat) => (
                          <option key={cat} value={cat}>
                            {cat}
                          </option>
                        ))}
                      </select>
                    </div>
                    {itm.original_description &&
                      itm.original_description.toLowerCase() !== itm.normalized_name.toLowerCase() && (
                        <p className="text-[10px] text-slate truncate">Printed: {itm.original_description}</p>
                      )}
                    {itm.matching_candidates && itm.matching_candidates.length > 0 && (
                      <select
                        value=""
                        onChange={(e) => {
                          const picked = itm.matching_candidates?.find((c) => c.product_id === e.target.value);
                          if (picked) {
                            updateItemField(itm.temp_id, {
                              normalized_name: picked.canonical_name,
                              brand: picked.brand || itm.brand,
                              variant: picked.variant || itm.variant,
                              match_reason: `User selected candidate: ${picked.canonical_name}`,
                            });
                          }
                        }}
                        className="w-full px-1.5 py-1 rounded border border-warning bg-surface text-[10px] text-ink"
                      >
                        <option value="">Choose matching product ({itm.matching_candidates.length})...</option>
                        {itm.matching_candidates.map((c: any) => (
                          <option key={c.product_id} value={c.product_id}>
                            {c.brand ? `${c.brand} ` : ''}{c.canonical_name}{c.variant ? ` (${c.variant})` : ''}{c.pack_size ? ` ${c.pack_size}` : ''} — {Math.round((c.score || 0) * 100)}%
                          </option>
                        ))}
                      </select>
                    )}
                  </div>
                  <div className="col-span-12 sm:col-span-5 grid grid-cols-6 gap-1.5 items-end">
                    <label className="space-y-0.5">
                      <span className="block text-[10px] text-slate">Qty</span>
                      <input
                        type="number"
                        step="0.001"
                        value={itm.qty}
                        onChange={(e) => updateItemField(itm.temp_id, { qty: parseFloat(e.target.value) || 0 })}
                        placeholder="Qty"
                        className="w-full px-1.5 py-1.5 rounded-lg border border-border bg-surface text-ink tabular-nums"
                      />
                    </label>
                    <label className="space-y-0.5">
                      <span className="block text-[10px] text-slate">Unit</span>
                      <select
                        value={itm.unit}
                        onChange={(e) => updateItemField(itm.temp_id, { unit: e.target.value })}
                        title="Purchase unit (pcs/pack for count, kg/g/L/ml for weight/volume)"
                        className="w-full px-1 py-1.5 rounded-lg border border-border bg-surface text-ink"
                      >
                        {['pcs', 'kg', 'g', 'L', 'ml', 'pack', 'dozen'].includes(itm.unit) ? null : (
                          <option value={itm.unit}>{itm.unit}</option>
                        )}
                        <option value="pcs">pcs</option>
                        <option value="kg">kg</option>
                        <option value="g">g</option>
                        <option value="L">L</option>
                        <option value="ml">ml</option>
                        <option value="pack">pack</option>
                        <option value="dozen">dozen</option>
                      </select>
                    </label>
                    <label className="space-y-0.5">
                      <span className="block text-[10px] text-slate">Rate/{rateUnitLabel(itm.unit)}</span>
                      <input
                        type="number"
                        step="0.01"
                        value={itm.unit_price ?? ''}
                        onChange={(e) =>
                          updateItemField(itm.temp_id, {
                            unit_price: e.target.value === '' ? null : parseFloat(e.target.value) || 0,
                          })
                        }
                        title={`Rate per ${rateUnitLabel(itm.unit)} (Qty × Rate = Amount)`}
                        placeholder={`/${rateUnitLabel(itm.unit)}`}
                        className="w-full px-1.5 py-1.5 rounded-lg border border-border bg-surface text-ink tabular-nums"
                      />
                    </label>
                    <label className="space-y-0.5">
                      <span className="block text-[10px] text-slate">Orig</span>
                      <input
                        type="number"
                        step="0.01"
                        value={itm.original_price}
                        onChange={(e) =>
                          updateItemField(itm.temp_id, { original_price: parseFloat(e.target.value) || 0 })
                        }
                        title="Original Price"
                        placeholder="Orig"
                        className="w-full px-1.5 py-1.5 rounded-lg border border-border bg-surface text-ink tabular-nums"
                      />
                    </label>
                    <label className="space-y-0.5">
                      <span className="block text-[10px] text-slate">Disc</span>
                      <input
                        type="number"
                        step="0.01"
                        value={itm.discount}
                        onChange={(e) => updateItemField(itm.temp_id, { discount: parseFloat(e.target.value) || 0 })}
                        title="Item Discount"
                        placeholder="Disc"
                        className="w-full px-1.5 py-1.5 rounded-lg border border-border bg-surface text-success tabular-nums"
                      />
                    </label>
                    <label className="space-y-0.5">
                      <span className="block text-[10px] text-slate">Final</span>
                      <input
                        type="number"
                        step="0.01"
                        value={itm.price}
                        onChange={(e) => updateItemField(itm.temp_id, { price: parseFloat(e.target.value) || 0 })}
                        title="Final Item Price"
                        placeholder="Final"
                        className="w-full px-1.5 py-1.5 rounded-lg border border-border bg-surface font-bold text-ink tabular-nums"
                      />
                    </label>
                  </div>
                  <div className="col-span-12 sm:col-span-1 flex justify-end gap-1">
                    <button
                      type="button"
                      onClick={() =>
                        setItems((prev) =>
                          prev.map((x) =>
                            x.temp_id === itm.temp_id
                              ? { ...x, verified: !x.verified, uncertain: false }
                              : x
                          )
                        )
                      }
                      title={itm.verified ? 'Item approved (click to unapprove)' : 'Approve item'}
                      className={`p-1 rounded-lg transition-colors ${
                        itm.verified
                          ? 'text-success bg-success/10'
                          : 'text-slate hover:text-brand hover:bg-brand-subtle'
                      }`}
                    >
                      <Check className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleSplitItem(itm.temp_id)}
                      title="Split item"
                      className="p-1 text-slate hover:text-action"
                    >
                      <Split className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setItems(items.filter((x) => x.temp_id !== itm.temp_id))}
                      title="Remove item"
                      className="p-1 text-slate hover:text-danger"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Section C: Discounts & Charges */}
          <div className="p-4 rounded-2xl border border-border bg-surface space-y-4">
            <div className="flex items-center justify-between">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate">
                C. Discounts, Taxes & Additional Charges
              </h4>
              <Button
                type="button"
                variant="outline"
                size="sm"
                icon={<Plus className="w-3.5 h-3.5" />}
                onClick={() =>
                  setDiscounts([
                    ...discounts,
                    { type: 'coupon', label: 'Coupon Discount', amount: 0, allocated_to_items: false },
                  ])
                }
              >
                Add Offer / Discount
              </Button>
            </div>

            {discounts.length > 0 && (
              <div className="space-y-2">
                {discounts.map((d, idx) => (
                  <div key={idx} className="grid grid-cols-12 gap-2 items-center text-xs">
                    <select
                      value={d.type}
                      onChange={(e) => {
                        const next = [...discounts];
                        next[idx].type = e.target.value;
                        setDiscounts(next);
                      }}
                      className="col-span-4 px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink"
                    >
                      {DISCOUNT_TYPES.map((dt) => (
                        <option key={dt.value} value={dt.value}>
                          {dt.label}
                        </option>
                      ))}
                    </select>
                    <input
                      type="text"
                      value={d.label}
                      onChange={(e) => {
                        const next = [...discounts];
                        next[idx].label = e.target.value;
                        setDiscounts(next);
                      }}
                      placeholder="Offer / Coupon name"
                      className="col-span-4 px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink"
                    />
                    <input
                      type="number"
                      step="0.01"
                      value={d.amount}
                      onChange={(e) => {
                        const next = [...discounts];
                        next[idx].amount = parseFloat(e.target.value) || 0;
                        setDiscounts(next);
                      }}
                      className="col-span-3 px-2.5 py-1.5 rounded-lg border border-border bg-surface text-success font-semibold tabular-nums"
                    />
                    <button
                      type="button"
                      onClick={() => setDiscounts(discounts.filter((_, i) => i !== idx))}
                      className="col-span-1 p-1 text-slate hover:text-danger"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 text-xs">
              <Input label="CGST" type="number" step="0.01" value={cgst} onChange={(e) => setCgst(e.target.value)} />
              <Input label="SGST" type="number" step="0.01" value={sgst} onChange={(e) => setSgst(e.target.value)} />
              <Input label="IGST" type="number" step="0.01" value={igst} onChange={(e) => setIgst(e.target.value)} />
              <Input
                label="Other Tax"
                type="number"
                step="0.01"
                value={otherTaxes}
                onChange={(e) => setOtherTaxes(e.target.value)}
              />
              <label className="flex items-center gap-2 pt-5 font-semibold text-ink cursor-pointer">
                <input
                  type="checkbox"
                  checked={taxInclusive}
                  onChange={(e) => setTaxInclusive(e.target.checked)}
                />
                <span>Taxes included in item prices</span>
              </label>

              <Input
                label="Delivery Charge"
                type="number"
                step="0.01"
                value={deliveryCharge}
                onChange={(e) => setDeliveryCharge(e.target.value)}
              />
              <Input
                label="Handling Charge"
                type="number"
                step="0.01"
                value={handlingCharge}
                onChange={(e) => setHandlingCharge(e.target.value)}
              />
              <Input
                label="Packaging Charge"
                type="number"
                step="0.01"
                value={packagingCharge}
                onChange={(e) => setPackagingCharge(e.target.value)}
              />
              <Input
                label="Platform Fee"
                type="number"
                step="0.01"
                value={platformFee}
                onChange={(e) => setPlatformFee(e.target.value)}
              />
              <Input
                label="Other / Round-off"
                type="number"
                step="0.01"
                value={roundOff}
                onChange={(e) => setRoundOff(e.target.value)}
                placeholder="e.g. -0.40"
              />
            </div>
          </div>

          {/* Section D & E: Payment Summary + Transaction Classification */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="p-4 rounded-2xl border border-border bg-surface-muted/60 space-y-3 text-xs">
              <h4 className="font-bold uppercase tracking-wider text-slate">D. Payment Summary</h4>
              <div className="space-y-1.5">
                <div className="flex justify-between">
                  <span className="text-slate">Items Total (after item discounts)</span>
                  <span className="font-semibold text-ink tabular-nums">{formatCurrency(itemFinalSum, currency)}</span>
                </div>
                <div className="flex justify-between text-success">
                  <span>Total Savings (Items + Offers{cashbackTotal > 0 ? ' + Cashback' : ''})</span>
                  <span className="font-semibold tabular-nums">
                    -{formatCurrency(itemDiscountsSum + unallocatedReceiptDiscounts + cashbackTotal, currency)}
                  </span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate">Taxes {taxInclusive ? '(Inclusive)' : ''}</span>
                  <span className="font-semibold text-ink tabular-nums">{formatCurrency(taxesSum, currency)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-slate">Delivery & Other Charges</span>
                  <span className="font-semibold text-ink tabular-nums">{formatCurrency(chargesSum, currency)}</span>
                </div>
                <div className="flex justify-between pt-2 border-t border-border font-bold text-ink">
                  <span>Computed Expected Total</span>
                  <span className="tabular-nums">{formatCurrency(expectedTotal, currency)}</span>
                </div>
              </div>

              <div className="grid grid-cols-3 gap-2 pt-2">
                <Input
                  label="Grand Total"
                  type="number"
                  step="0.01"
                  value={grandTotal}
                  onChange={(e) => setGrandTotal(e.target.value)}
                />
                <Input
                  label="Amount Paid"
                  type="number"
                  step="0.01"
                  value={amountPaid}
                  onChange={(e) => setAmountPaid(e.target.value)}
                />
                <Input
                  label="Balance Due"
                  type="number"
                  step="0.01"
                  value={balanceDue}
                  onChange={(e) => setBalanceDue(e.target.value)}
                />
              </div>
            </div>

            <div className="p-4 rounded-2xl border border-border bg-surface space-y-3 text-xs">
              <h4 className="font-bold uppercase tracking-wider text-slate">E. Transaction Classification</h4>
              <Select
                label={items.length > 0 ? 'Overall Bill Category (Optional — auto-derived from items)' : 'Transaction Category'}
                value={category}
                onChange={(e) => setCategory(e.target.value)}
              >
                {items.length > 0 && (
                  <option value="__ignore__">Auto (use dominant item category)</option>
                )}
                {categories.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </Select>
              <Input
                label="Linked Account / Card (Optional)"
                value={linkedAccount}
                onChange={(e) => setLinkedAccount(e.target.value)}
                placeholder="e.g. Axis Credit Card xx1234"
              />
              <Input
                label="Summary / Note"
                value={summary}
                onChange={(e) => setSummary(e.target.value)}
                placeholder="Brief summary for ledger"
              />

              {smsCandidates.length > 0 && (
                <div className="p-2.5 rounded-xl bg-surface-muted border border-border space-y-1.5">
                  <p className="font-bold text-ink">Link to Existing SMS Transaction:</p>
                  {smsCandidates.map((c) => (
                    <label key={c.txn_id} className="flex items-center justify-between gap-2 cursor-pointer">
                      <span className="flex items-center gap-1.5">
                        <input
                          type="radio"
                          name="sms_link"
                          checked={selectedSmsTxnId === c.txn_id}
                          onChange={() => setSelectedSmsTxnId(c.txn_id)}
                        />
                        <span className="font-semibold">{c.merchant}</span>
                        <span className="text-slate">
                          {formatDate(c.date)} • {formatCurrency(c.amount, currency)}
                        </span>
                      </span>
                      <Badge tone="teal">{(c.match_score * 100).toFixed(0)}%</Badge>
                    </label>
                  ))}
                  <label className="flex items-center gap-1.5 text-slate cursor-pointer">
                    <input
                      type="radio"
                      name="sms_link"
                      checked={selectedSmsTxnId === ''}
                      onChange={() => setSelectedSmsTxnId('')}
                    />
                    <span>Create standalone transaction</span>
                  </label>
                </div>
              )}

              <label className="flex items-center gap-2 font-semibold text-ink cursor-pointer pt-1">
                <input
                  type="checkbox"
                  checked={approveNow}
                  onChange={(e) => setApproveNow(e.target.checked)}
                />
                <span>Approve immediately into expense ledger (uncheck to send to Inbox)</span>
              </label>
            </div>
          </div>

          {/* Actions */}
          <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-border">
            <Button
              type="button"
              variant="outline"
              size="md"
              onClick={handleReject}
              disabled={saving}
              icon={<XCircle className="w-4 h-4 text-danger" />}
            >
              Reject Receipt
            </Button>
            <div className="flex gap-2">
              <Button type="button" variant="ghost" size="md" onClick={() => setStep('upload')} disabled={saving}>
                <FileText className="w-4 h-4 mr-1" /> Re-upload
              </Button>
              <Button type="submit" variant="primary" size="md" loading={saving} icon={<CheckCircle2 className="w-4 h-4" />}>
                {selectedSmsTxnId ? 'Confirm & Enrich SMS Transaction' : 'Confirm & Save Receipt'}
              </Button>
            </div>
          </div>
        </form>
      )}
    </Modal>
  );
};
