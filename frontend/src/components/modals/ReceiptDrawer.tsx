import React, { useEffect, useState } from 'react';
import {
  X,
  ExternalLink,
  Receipt,
  ShoppingBag,
  FileText,
  AlertTriangle,
  Edit3,
  Check,
  Plus,
  Trash2,
  CheckCircle2,
  Eye,
} from 'lucide-react';
import { api } from '../../lib/api';
import { DEFAULT_CATEGORIES } from '../../lib/categories';
import { LineItem, TransactionDetail } from '../../types';
import { formatCurrency, formatDate, friendlyErrorMessage } from '../../lib/format';
import { Badge, Button, useToast } from '../ui';

interface ReceiptDrawerProps {
  transaction: TransactionDetail | null;
  currency: string;
  categories?: string[];
  onClose: () => void;
  onUpdated?: (updatedTxn: TransactionDetail) => void;
}

export const ReceiptDrawer: React.FC<ReceiptDrawerProps> = ({
  transaction,
  currency,
  categories = DEFAULT_CATEGORIES,
  onClose,
  onUpdated,
}) => {
  const { showToast } = useToast();
  const [editingItemId, setEditingItemId] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState<{
    normalized_name: string;
    category: string;
    brand: string;
    variant: string;
    quantity: string;
    unit: string;
    line_price: string;
    save_alias: boolean;
  }>({
    normalized_name: '',
    category: 'Misc',
    brand: '',
    variant: '',
    quantity: '1',
    unit: 'pcs',
    line_price: '0',
    save_alias: true,
  });
  const [addingItem, setAddingItem] = useState<boolean>(false);
  const [newItem, setNewItem] = useState<{
    name: string;
    category: string;
    qty: string;
    unit: string;
    price: string;
    brand: string;
    variant: string;
  }>({
    name: '',
    category: 'Groceries',
    qty: '1',
    unit: 'pcs',
    price: '',
    brand: '',
    variant: '',
  });
  const [saving, setSaving] = useState<boolean>(false);
  const [receiptRecord, setReceiptRecord] = useState<any>(null);
  const [showOriginalFile, setShowOriginalFile] = useState<boolean>(false);

  useEffect(() => {
    setEditingItemId(null);
    setAddingItem(false);
    setShowOriginalFile(false);
    setReceiptRecord(null);
    if (!transaction) return;
    if (transaction.receipt_id) {
      void api.getReceiptRecordDetail(transaction.receipt_id).then(setReceiptRecord).catch(() => {});
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [transaction, onClose]);

  if (!transaction) return null;

  const statusTone =
    transaction.status === 'APPROVED'
      ? 'success'
      : transaction.status === 'IGNORED'
      ? 'neutral'
      : 'warning';

  const refreshDetail = async () => {
    const refreshed = await api.getTransactionDetail(transaction.txn_id);
    onUpdated?.(refreshed);
  };

  const startEditItem = (item: LineItem) => {
    if (!item.item_id) return;
    setEditingItemId(item.item_id);
    setEditDraft({
      normalized_name: item.normalized_name || item.item_name || item.name || '',
      category: item.category || 'Misc',
      brand: item.brand || '',
      variant: item.variant || '',
      quantity: String(item.quantity ?? 1),
      unit: item.unit || 'pcs',
      line_price: String(item.line_price ?? item.price ?? 0),
      save_alias: true,
    });
  };

  const handleSaveItem = async (itemId: string) => {
    try {
      setSaving(true);
      await api.updateReceiptItem(itemId, {
        normalized_name: editDraft.normalized_name.trim(),
        item_name: editDraft.normalized_name.trim(),
        category: editDraft.category,
        brand: editDraft.brand.trim(),
        variant: editDraft.variant.trim(),
        quantity: parseFloat(editDraft.quantity) || 1,
        unit: editDraft.unit.trim() || 'pcs',
        line_price: parseFloat(editDraft.line_price) || 0,
        verified_by_user: true,
        save_alias: editDraft.save_alias,
      });
      setEditingItemId(null);
      showToast('Item updated and saved for future classification.', 'success');
      await refreshDetail();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to update receipt item.'), 'danger');
    } finally {
      setSaving(false);
    }
  };

  const handleQuickApproveItem = async (item: LineItem) => {
    if (!item.item_id) return;
    try {
      setSaving(true);
      await api.updateReceiptItem(item.item_id, {
        verified_by_user: true,
        save_alias: true,
      });
      showToast(`Approved "${item.normalized_name || item.item_name || item.name}".`, 'success');
      await refreshDetail();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to approve item.'), 'danger');
    } finally {
      setSaving(false);
    }
  };

  const handleApproveAllDrawerItems = async () => {
    try {
      setSaving(true);
      await api.approveAllBillItems(transaction.txn_id);
      showToast('All line items approved.', 'success');
      await refreshDetail();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to approve all items.'), 'danger');
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteItem = async (itemId: string) => {
    try {
      setSaving(true);
      await api.deleteReceiptItem(itemId);
      showToast('Item removed from receipt.', 'success');
      await refreshDetail();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to delete item.'), 'danger');
    } finally {
      setSaving(false);
    }
  };

  const handleAddItem = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newItem.name.trim() || Number.isNaN(parseFloat(newItem.price))) {
      showToast('Enter an item name and valid price.', 'warning');
      return;
    }
    try {
      setSaving(true);
      await api.addTransactionItem(transaction.txn_id, {
        name: newItem.name.trim(),
        category: newItem.category,
        qty: parseFloat(newItem.qty) || 1,
        unit: newItem.unit.trim() || 'pcs',
        price: parseFloat(newItem.price) || 0,
        brand: newItem.brand.trim() || undefined,
        variant: newItem.variant.trim() || undefined,
      });
      setNewItem({
        name: '',
        category: categories[0] || 'Groceries',
        qty: '1',
        unit: 'pcs',
        price: '',
        brand: '',
        variant: '',
      });
      setAddingItem(false);
      showToast('Item added to receipt.', 'success');
      await refreshDetail();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to add item.'), 'danger');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 overflow-hidden bg-brand/40 backdrop-blur-xs flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-label="Receipt and Line Items"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-lg bg-surface h-full shadow-modal border-l border-border flex flex-col justify-between">
        <div className="flex flex-col min-h-0 flex-1">
          {/* Header */}
          <div className="flex items-center justify-between px-6 py-4 border-b border-border bg-surface-muted/70">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-lg bg-brand-subtle text-brand flex items-center justify-center">
                <Receipt className="w-4 h-4" />
              </div>
              <div>
                <h3 className="font-bold text-ink text-base">Receipt & Line Items</h3>
                <p className="text-[11px] text-slate">{transaction.txn_id}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={onClose}
              aria-label="Close receipt drawer"
              className="p-1.5 rounded-lg hover:bg-border-subtle text-slate hover:text-ink transition-colors"
            >
              <X className="w-4 h-4" />
            </button>
          </div>

          <div className="p-6 overflow-y-auto flex-1 custom-scrollbar space-y-5">
            {/* Summary Card */}
            <div className="p-4 rounded-2xl bg-surface-muted border border-border space-y-3">
              <div className="flex justify-between items-start gap-3">
                <div>
                  <h4 className="font-bold text-ink text-lg leading-snug">{transaction.merchant}</h4>
                  <p className="text-xs text-slate mt-0.5">
                    {formatDate(transaction.date)} • {transaction.category} • {transaction.payment_mode}
                  </p>
                </div>
                <div className="text-right shrink-0 space-y-1">
                  <div className="text-xl font-bold text-ink tabular-nums">
                    {formatCurrency(transaction.amount, currency)}
                  </div>
                  <Badge tone={statusTone}>{transaction.status}</Badge>
                </div>
              </div>

              {(transaction.sms_amount !== null ||
                transaction.bill_amount !== null ||
                transaction.receipt_items_total != null) && (
                <div className="grid grid-cols-3 gap-2 pt-3 border-t border-border-subtle text-xs">
                  <div>
                    <span className="text-slate block text-[11px]">SMS / Ledger</span>
                    <span className="font-semibold text-ink tabular-nums">
                      {transaction.sms_amount !== null
                        ? formatCurrency(transaction.sms_amount, currency)
                        : formatCurrency(transaction.amount, currency)}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate block text-[11px]">Bill Total</span>
                    <span className="font-semibold text-ink tabular-nums">
                      {transaction.bill_amount !== null
                        ? formatCurrency(transaction.bill_amount, currency)
                        : '—'}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate block text-[11px]">Items Sum</span>
                    <span className="font-semibold text-ink tabular-nums">
                      {transaction.receipt_items_total != null
                        ? formatCurrency(transaction.receipt_items_total, currency)
                        : '—'}
                    </span>
                  </div>
                </div>
              )}

              {transaction.receipt_mismatch_flag && (
                <div className="p-3 rounded-xl bg-warning-bg border border-warning-border text-xs text-warning flex items-start gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                  <div>
                    <p className="font-bold">Receipt Item Sum Discrepancy</p>
                    <p>
                      Difference of{' '}
                      <span className="font-bold tabular-nums">
                        {formatCurrency(Math.abs(transaction.receipt_mismatch_amount || 0), currency)}
                      </span>{' '}
                      between extracted items and bill total. Review items below or add missing fees/discounts.
                    </p>
                  </div>
                </div>
              )}

              {transaction.description && (
                <p className="text-xs text-slate pt-2 border-t border-border-subtle">
                  {transaction.description}
                </p>
              )}
            </div>

            {/* Stored Local Receipt Image / PDF & Audit Trail */}
            {transaction.receipt_id && (
              <div className="p-4 rounded-2xl bg-surface border border-border space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-bold text-ink">
                      Original Uploaded Receipt
                      {transaction.receipt_number ? ` (#${transaction.receipt_number})` : ''}
                    </p>
                    <p className="text-[11px] text-slate truncate">
                      {receiptRecord?.original_filename || 'Archived locally'} •{' '}
                      {receiptRecord?.ai_confidence != null
                        ? `AI Confidence ${(Number(receiptRecord.ai_confidence) * 100).toFixed(0)}%`
                        : 'Verified record'}
                    </p>
                  </div>
                  <Button
                    variant="outline"
                    size="sm"
                    icon={<Eye className="w-3.5 h-3.5" />}
                    onClick={() => setShowOriginalFile((v) => !v)}
                  >
                    {showOriginalFile ? 'Hide File' : 'View Original'}
                  </Button>
                </div>

                {receiptRecord && (
                  <div className="grid grid-cols-3 gap-2 pt-2 border-t border-border-subtle text-[11px]">
                    <div>
                      <span className="text-slate block">Taxes</span>
                      <span className="font-semibold text-ink tabular-nums">
                        {formatCurrency(
                          (receiptRecord.cgst || 0) +
                            (receiptRecord.sgst || 0) +
                            (receiptRecord.igst || 0) +
                            (receiptRecord.other_taxes || 0),
                          currency
                        )}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate block">Total Savings</span>
                      <span className="font-semibold text-success tabular-nums">
                        {formatCurrency(
                          (receiptRecord.item_discounts_total || 0) +
                            (receiptRecord.receipt_discounts_total || 0),
                          currency
                        )}
                      </span>
                    </div>
                    <div>
                      <span className="text-slate block">Audit</span>
                      <span className="font-semibold text-ink">
                        {receiptRecord.original_ai_extraction ? 'AI + Confirmed' : 'Confirmed'}
                      </span>
                    </div>
                  </div>
                )}

                {showOriginalFile && (
                  <div className="border border-border rounded-xl overflow-hidden bg-surface-muted p-2 space-y-2">
                    {(receiptRecord?.file_urls?.length ? receiptRecord.file_urls : [`/api/v1/receipts/${transaction.receipt_id}/file`]).map(
                      (fUrl: string, fIdx: number) =>
                        String(receiptRecord?.mime_type || '').includes('pdf') ? (
                          <iframe
                            key={fIdx}
                            src={fUrl}
                            title={`Original Receipt Page ${fIdx + 1}`}
                            className="w-full h-72 rounded-lg border border-border bg-white"
                          />
                        ) : (
                          <img
                            key={fIdx}
                            src={fUrl}
                            alt={`Original Receipt ${fIdx + 1}`}
                            className="w-full max-h-80 object-contain rounded-lg bg-white"
                          />
                        )
                    )}
                  </div>
                )}
              </div>
            )}

            {/* Drive Link */}
            {transaction.bill_link ? (
              <div className="p-4 rounded-2xl bg-surface border border-border flex items-center justify-between gap-3">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="w-9 h-9 rounded-xl bg-accent-subtle text-accent flex items-center justify-center shrink-0">
                    <FileText className="w-4 h-4" />
                  </div>
                  <div className="min-w-0">
                    <p className="text-xs font-bold text-ink truncate">Receipt Attachment</p>
                    <p className="text-[11px] text-slate truncate">Stored in Google Drive</p>
                  </div>
                </div>
                <a
                  href={transaction.bill_link}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 text-xs font-semibold text-action hover:text-action-hover bg-action-subtle px-3 py-1.5 rounded-xl border border-action/20 shrink-0"
                >
                  <span>Open</span>
                  <ExternalLink className="w-3.5 h-3.5" />
                </a>
              </div>
            ) : null}

            {/* Line Items */}
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ShoppingBag className="w-4 h-4 text-accent" />
                  <h4 className="font-bold text-sm text-ink">Receipt Line Items</h4>
                  <Badge tone="neutral">{transaction.line_items.length}</Badge>
                </div>
                <div className="flex items-center gap-1.5">
                  {transaction.line_items.some((li) => li.item_id && !li.verified_by_user) && (
                    <Button
                      variant="secondary"
                      size="sm"
                      loading={saving}
                      icon={<CheckCircle2 className="w-3.5 h-3.5" />}
                      onClick={handleApproveAllDrawerItems}
                    >
                      Approve All
                    </Button>
                  )}
                  <Button
                    variant="outline"
                    size="sm"
                    icon={<Plus className="w-3.5 h-3.5" />}
                    onClick={() => setAddingItem((v) => !v)}
                  >
                    Add Item
                  </Button>
                </div>
              </div>

              {addingItem && (
                <form
                  onSubmit={handleAddItem}
                  className="p-3.5 rounded-2xl bg-surface-muted border border-border space-y-2.5 text-xs"
                >
                  <p className="font-bold text-ink">Add Missing Receipt Item</p>
                  <div className="grid grid-cols-2 gap-2">
                    <input
                      type="text"
                      placeholder="Product name (e.g. Milk)"
                      value={newItem.name}
                      onChange={(e) => setNewItem({ ...newItem, name: e.target.value })}
                      className="px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink col-span-2"
                      required
                    />
                    <select
                      value={newItem.category}
                      onChange={(e) => setNewItem({ ...newItem, category: e.target.value })}
                      className="px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink"
                    >
                      {categories.map((cat) => (
                        <option key={cat} value={cat}>
                          {cat}
                        </option>
                      ))}
                    </select>
                    <input
                      type="number"
                      step="0.01"
                      placeholder={`Total Price (${currency})`}
                      value={newItem.price}
                      onChange={(e) => setNewItem({ ...newItem, price: e.target.value })}
                      className="px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink"
                      required
                    />
                    <input
                      type="number"
                      step="any"
                      placeholder="Qty"
                      value={newItem.qty}
                      onChange={(e) => setNewItem({ ...newItem, qty: e.target.value })}
                      className="px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink"
                    />
                    <input
                      type="text"
                      placeholder="Unit (L, kg, pcs)"
                      value={newItem.unit}
                      onChange={(e) => setNewItem({ ...newItem, unit: e.target.value })}
                      className="px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink"
                    />
                  </div>
                  <div className="flex justify-end gap-2 pt-1">
                    <Button variant="ghost" size="sm" onClick={() => setAddingItem(false)}>
                      Cancel
                    </Button>
                    <Button type="submit" variant="primary" size="sm" loading={saving}>
                      Save Item
                    </Button>
                  </div>
                </form>
              )}

              {transaction.line_items.length > 0 ? (
                <div className="divide-y divide-border border border-border rounded-2xl overflow-hidden bg-surface">
                  {transaction.line_items.map((item, idx) => {
                    const isEditing = Boolean(item.item_id && editingItemId === item.item_id);
                    const displayName = item.normalized_name || item.item_name || item.name || 'Item';
                    const origDesc = item.original_description || '';
                    const showOrig = Boolean(origDesc && origDesc.toLowerCase() !== displayName.toLowerCase());

                    if (isEditing && item.item_id) {
                      return (
                        <div key={item.item_id} className="p-3.5 bg-surface-muted/70 space-y-2 text-xs">
                          <div className="grid grid-cols-2 gap-2">
                            <input
                              type="text"
                              value={editDraft.normalized_name}
                              onChange={(e) =>
                                setEditDraft({ ...editDraft, normalized_name: e.target.value })
                              }
                              placeholder="Product Name"
                              className="col-span-2 px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink font-semibold"
                            />
                            <select
                              value={editDraft.category}
                              onChange={(e) =>
                                setEditDraft({ ...editDraft, category: e.target.value })
                              }
                              className="px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink"
                            >
                              {!categories.includes(editDraft.category) && (
                                <option value={editDraft.category}>{editDraft.category}</option>
                              )}
                              {categories.map((cat) => (
                                <option key={cat} value={cat}>
                                  {cat}
                                </option>
                              ))}
                            </select>
                            <input
                              type="number"
                              step="0.01"
                              value={editDraft.line_price}
                              onChange={(e) =>
                                setEditDraft({ ...editDraft, line_price: e.target.value })
                              }
                              placeholder="Price"
                              className="px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink tabular-nums"
                            />
                            <input
                              type="number"
                              step="any"
                              value={editDraft.quantity}
                              onChange={(e) => setEditDraft({ ...editDraft, quantity: e.target.value })}
                              placeholder="Qty"
                              className="px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink"
                            />
                            <input
                              type="text"
                              value={editDraft.unit}
                              onChange={(e) => setEditDraft({ ...editDraft, unit: e.target.value })}
                              placeholder="Unit"
                              className="px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink"
                            />
                            <input
                              type="text"
                              value={editDraft.brand}
                              onChange={(e) => setEditDraft({ ...editDraft, brand: e.target.value })}
                              placeholder="Brand (optional)"
                              className="px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink"
                            />
                            <input
                              type="text"
                              value={editDraft.variant}
                              onChange={(e) => setEditDraft({ ...editDraft, variant: e.target.value })}
                              placeholder="Variant (e.g. Toned)"
                              className="px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink"
                            />
                          </div>
                          <label className="flex items-center gap-1.5 text-[11px] text-slate pt-1">
                            <input
                              type="checkbox"
                              checked={editDraft.save_alias}
                              onChange={(e) => setEditDraft({ ...editDraft, save_alias: e.target.checked })}
                            />
                            <span>Remember this correction for future receipts</span>
                          </label>
                          <div className="flex justify-end gap-2">
                            <Button variant="ghost" size="sm" onClick={() => setEditingItemId(null)}>
                              Cancel
                            </Button>
                            <Button
                              variant="primary"
                              size="sm"
                              loading={saving}
                              icon={<Check className="w-3.5 h-3.5" />}
                              onClick={() => handleSaveItem(item.item_id!)}
                            >
                              Save
                            </Button>
                          </div>
                        </div>
                      );
                    }

                    const isDiscount = (item.item_type || '').toUpperCase() === 'DISCOUNT';
                    const isAdjustment = ['TAX', 'FEE', 'DISCOUNT', 'ADJUSTMENT'].includes(
                      (item.item_type || '').toUpperCase()
                    );

                    return (
                      <div
                        key={item.item_id || idx}
                        className="p-3.5 flex items-start justify-between gap-3 text-xs hover:bg-surface-muted transition-colors"
                      >
                        <div className="min-w-0 space-y-1">
                          <div className="flex items-center gap-1.5 flex-wrap">
                            <p className="font-semibold text-ink">{displayName}</p>
                            {isAdjustment && (
                              <Badge tone={isDiscount ? 'success' : 'neutral'}>
                                {item.item_type === 'TAX'
                                  ? 'GST / Tax'
                                  : item.item_type === 'FEE'
                                  ? 'Fee'
                                  : item.item_type === 'DISCOUNT'
                                  ? 'Discount'
                                  : item.item_type}
                              </Badge>
                            )}
                            {item.variant && (
                              <Badge tone="neutral">{item.variant}</Badge>
                            )}
                            {item.brand && (
                              <Badge tone="teal">{item.brand}</Badge>
                            )}
                            {item.verified_by_user ? (
                              <Badge tone="success">User Verified</Badge>
                            ) : item.uncertain_flag ? (
                              <Badge tone="warning">Uncertain</Badge>
                            ) : (
                              <Badge tone="neutral">{item.extraction_source === 'ocr' ? 'OCR' : 'AI Extracted'}</Badge>
                            )}
                          </div>
                          {showOrig && (
                            <p className="text-[11px] text-muted truncate">Printed on receipt: {origDesc}</p>
                          )}
                          <p className="text-[11px] text-slate">
                            {isAdjustment
                              ? 'Bill adjustment'
                              : `${item.quantity} ${item.unit} • ${item.category || 'Misc'}`}
                            {item.item_discount && item.item_discount > 0
                              ? ` • Saved ${formatCurrency(item.item_discount, currency)}`
                              : ''}
                            {!isAdjustment && item.unit_price != null && item.quantity && item.quantity > 1
                              ? ` • ${formatCurrency(item.unit_price, currency)}/${item.unit}`
                              : ''}
                          </p>
                        </div>

                        <div className="flex items-center gap-1.5 shrink-0">
                          <span
                            className={`font-bold tabular-nums mr-1 ${
                              isDiscount ? 'text-success' : 'text-ink'
                            }`}
                          >
                            {isDiscount ? '−' : ''}
                            {formatCurrency(Math.abs(Number(item.line_price ?? item.price ?? 0)), currency)}
                          </span>
                          {item.item_id && (
                            <>
                              {!item.verified_by_user && (
                                <button
                                  type="button"
                                  disabled={saving}
                                  onClick={() => handleQuickApproveItem(item)}
                                  title="Approve item"
                                  className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-brand-subtle text-brand hover:bg-brand hover:text-white text-[11px] font-semibold transition-colors"
                                >
                                  <Check className="w-3 h-3" />
                                  <span>Approve</span>
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() => startEditItem(item)}
                                title="Edit item"
                                className="p-1 rounded-lg text-slate hover:text-action hover:bg-action-subtle"
                              >
                                <Edit3 className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => handleDeleteItem(item.item_id!)}
                                title="Delete item"
                                className="p-1 rounded-lg text-slate hover:text-danger hover:bg-danger-bg"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div className="p-6 rounded-2xl bg-surface-muted border border-dashed border-border text-center">
                  <p className="text-xs font-semibold text-ink">Product information unavailable</p>
                  <p className="text-[11px] text-slate mt-1">
                    This transaction has no itemised receipt yet (for example, an SMS-only or legacy expense). Add items above or link a receipt.
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>

        <div className="px-6 py-4 border-t border-border bg-surface-muted/70 flex justify-end">
          <Button variant="outline" size="sm" onClick={onClose}>
            Close
          </Button>
        </div>
      </div>
    </div>
  );
};
