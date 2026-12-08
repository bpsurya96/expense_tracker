import React, { useState, useEffect, useCallback } from 'react';
import {
  Check,
  AlertCircle,
  ShoppingBag,
  ExternalLink,
  Clock,
  CheckCheck,
  Ban,
  ChevronDown,
  ChevronUp,
  Plus,
  Trash2,
} from 'lucide-react';
import { api } from '../../lib/api';
import { DEFAULT_CATEGORIES } from '../../lib/categories';
import { formatCurrency, formatDate, friendlyErrorMessage } from '../../lib/format';
import { InboxItem, LineItem } from '../../types';
import {
  Card,
  Badge,
  Button,
  EmptyState,
  ConfirmDialog,
  LoadingSkeleton,
  useToast,
} from '../ui';
import type { BadgeTone } from '../ui';

const IGNORE_BILL_CATEGORY = '__ignore__';

interface InboxScreenProps {
  currency: string;
  categories?: string[];
  onInspectReceipt: (txnId: string) => void;
  onRefreshNeeded: () => void;
}

interface DraftEdit {
  merchant: string;
  category: string;
  amount: string;
}

interface ItemDraftEdit {
  normalized_name: string;
  category: string;
  brand: string;
  variant: string;
  quantity: string;
  unit: string;
  line_price: string;
  dirty: boolean;
}

interface NewItemDraft {
  name: string;
  category: string;
  qty: string;
  unit: string;
  price: string;
}

function makeItemDraft(itm: LineItem): ItemDraftEdit {
  return {
    normalized_name: itm.normalized_name || itm.item_name || itm.name || '',
    category: itm.category || 'Misc',
    brand: itm.brand || '',
    variant: itm.variant || '',
    quantity: String(itm.quantity ?? 1),
    unit: itm.unit || 'pcs',
    line_price: String(itm.line_price ?? itm.price ?? 0),
    dirty: false,
  };
}

function getReviewStatusMeta(item: InboxItem): {
  label: string;
  tone: BadgeTone;
  readyForQuickApprove: boolean;
  incompleteReason?: string;
} {
  if (item.status === 'WAITING_INPUT') {
    return {
      label: 'Waiting for Details',
      tone: 'neutral',
      readyForQuickApprove: false,
      incompleteReason: 'Waiting for your note or receipt photo before AI processing.',
    };
  }
  if (item.status === 'READY_FOR_AI') {
    return {
      label: 'Queued for AI',
      tone: 'teal',
      readyForQuickApprove: false,
      incompleteReason: 'Queued for background categorization. You can still review manually.',
    };
  }
  if (item.status === 'PROCESSING') {
    return {
      label: 'Processing',
      tone: 'teal',
      readyForQuickApprove: false,
      incompleteReason: 'Background worker is currently extracting details.',
    };
  }
  if (item.parse_check === 'UNREADABLE_RECEIPT' || item.parse_check === 'EXTRACTION_FAILED') {
    return {
      label: 'Needs Manual Review',
      tone: 'danger',
      readyForQuickApprove: false,
      incompleteReason: 'Automatic extraction could not read all details. Please verify merchant and items.',
    };
  }
  const hasMismatch =
    item.bill_amount !== null &&
    item.sms_amount > 0 &&
    Math.abs(item.bill_amount - item.sms_amount) > 1.0;

  if (hasMismatch || item.parse_check === 'MISMATCH') {
    return {
      label: 'Amount Mismatch',
      tone: 'warning',
      readyForQuickApprove: false,
    };
  }
  return {
    label: 'Ready for Review',
    tone: 'success',
    readyForQuickApprove: true,
  };
}

export const InboxScreen: React.FC<InboxScreenProps> = ({
  currency,
  categories = DEFAULT_CATEGORIES,
  onInspectReceipt,
  onRefreshNeeded,
}) => {
  const { showToast } = useToast();
  const [items, setItems] = useState<InboxItem[]>([]);
  const [drafts, setDrafts] = useState<Record<string, DraftEdit>>({});
  const [itemDrafts, setItemDrafts] = useState<Record<string, ItemDraftEdit>>({});
  const [collapsedItems, setCollapsedItems] = useState<Record<string, boolean>>({});
  const [addingItemTxnId, setAddingItemTxnId] = useState<string | null>(null);
  const [newItemDraft, setNewItemDraft] = useState<NewItemDraft>({
    name: '',
    category: categories[0] || 'Misc',
    qty: '1',
    unit: 'pcs',
    price: '',
  });
  const [itemBusyId, setItemBusyId] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [processingId, setProcessingId] = useState<string | null>(null);
  const [bulkConfirmOpen, setBulkConfirmOpen] = useState<boolean>(false);
  const [bulkLoading, setBulkLoading] = useState<boolean>(false);
  const [rejectTarget, setRejectTarget] = useState<InboxItem | null>(null);

  const hydrateStateFromInbox = useCallback((inboxItems: InboxItem[]) => {
    setItems(inboxItems);
    const nextDrafts: Record<string, DraftEdit> = {};
    const nextItemDrafts: Record<string, ItemDraftEdit> = {};
    inboxItems.forEach((itm) => {
      const hasLineItems = (itm.line_items?.length || 0) > 0;
      nextDrafts[itm.txn_id] = {
        merchant: itm.merchant || 'Unknown Merchant',
        category: hasLineItems ? IGNORE_BILL_CATEGORY : (itm.category || 'Misc'),
        amount: String(itm.sms_amount || itm.bill_amount || 0),
      };
      (itm.line_items || []).forEach((li) => {
        if (li.item_id) {
          nextItemDrafts[li.item_id] = makeItemDraft(li);
        }
      });
    });
    setDrafts(nextDrafts);
    setItemDrafts(nextItemDrafts);
  }, []);

  const loadInbox = useCallback(async () => {
    try {
      setLoading(true);
      const res = await api.getInbox();
      hydrateStateFromInbox(res.items);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load inbox items.'), 'danger');
    } finally {
      setLoading(false);
    }
  }, [hydrateStateFromInbox, showToast]);

  useEffect(() => {
    void loadInbox();
  }, [loadInbox]);

  const updateDraft = (txnId: string, patch: Partial<DraftEdit>) => {
    setDrafts((prev) => ({
      ...prev,
      [txnId]: {
        ...(prev[txnId] || { merchant: '', category: 'Misc', amount: '0' }),
        ...patch,
      },
    }));
  };

  const updateItemDraft = (itemId: string, baseItem: LineItem, patch: Partial<ItemDraftEdit>) => {
    setItemDrafts((prev) => ({
      ...prev,
      [itemId]: {
        ...(prev[itemId] || makeItemDraft(baseItem)),
        ...patch,
        dirty: true,
      },
    }));
  };

  const persistSingleItem = async (txnId: string, li: LineItem, verifyNow: boolean) => {
    if (!li.item_id) return;
    const iDraft = itemDrafts[li.item_id] || makeItemDraft(li);
    const updatedName = iDraft.normalized_name.trim() || li.normalized_name || li.item_name || li.name || 'Item';
    const res = await api.updateReceiptItem(li.item_id, {
      normalized_name: updatedName,
      item_name: updatedName,
      category: iDraft.category,
      brand: iDraft.brand.trim(),
      variant: iDraft.variant.trim(),
      quantity: parseFloat(iDraft.quantity) || 1,
      unit: iDraft.unit.trim() || 'pcs',
      line_price: parseFloat(iDraft.line_price) || 0,
      verified_by_user: verifyNow,
      save_alias: true,
    });
    const saved = res.item;
    setItems((prev) =>
      prev.map((bill) => {
        if (bill.txn_id !== txnId) return bill;
        const nextLines = bill.line_items.map((x) =>
          x.item_id === li.item_id
            ? {
                ...x,
                item_name: saved.item_name,
                normalized_name: saved.normalized_name,
                category: saved.category,
                brand: saved.brand,
                variant: saved.variant,
                quantity: saved.quantity,
                unit: saved.unit,
                unit_price: saved.unit_price,
                line_price: saved.line_price,
                price: saved.line_price,
                verified_by_user: Boolean(saved.verified_by_user),
                uncertain_flag: false,
              }
            : x
        );
        return {
          ...bill,
          line_items: nextLines,
          receipt_items_total: saved.reconciliation?.items_sum ?? bill.receipt_items_total,
          receipt_mismatch_flag: saved.reconciliation?.mismatch_flag ?? bill.receipt_mismatch_flag,
        };
      })
    );
    setItemDrafts((prev) => ({
      ...prev,
      [li.item_id!]: {
        normalized_name: saved.normalized_name || saved.item_name || updatedName,
        category: saved.category || iDraft.category,
        brand: saved.brand || '',
        variant: saved.variant || '',
        quantity: String(saved.quantity ?? 1),
        unit: saved.unit || 'pcs',
        line_price: String(saved.line_price ?? 0),
        dirty: false,
      },
    }));
  };

  const handleApproveSingleItem = async (txnId: string, li: LineItem) => {
    if (!li.item_id) return;
    try {
      setItemBusyId(li.item_id);
      await persistSingleItem(txnId, li, true);
      showToast(`Approved item "${itemDrafts[li.item_id]?.normalized_name || li.normalized_name || li.name}".`, 'success');
      onRefreshNeeded();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Could not approve line item.'), 'danger');
    } finally {
      setItemBusyId(null);
    }
  };

  const handleApproveAllItems = async (bill: InboxItem) => {
    try {
      setProcessingId(bill.txn_id);
      for (const li of bill.line_items || []) {
        if (li.item_id && itemDrafts[li.item_id]?.dirty) {
          await persistSingleItem(bill.txn_id, li, true);
        }
      }
      await api.approveAllBillItems(bill.txn_id);
      setItems((prev) =>
        prev.map((b) =>
          b.txn_id !== bill.txn_id
            ? b
            : {
                ...b,
                line_items: b.line_items.map((li) => ({
                  ...li,
                  verified_by_user: true,
                  uncertain_flag: false,
                })),
              }
        )
      );
      showToast(`Approved all ${bill.line_items.length} item(s) for ${bill.merchant}.`, 'success');
      onRefreshNeeded();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Could not approve all items.'), 'danger');
    } finally {
      setProcessingId(null);
    }
  };

  const handleDeleteLineItem = async (txnId: string, li: LineItem) => {
    if (!li.item_id) return;
    try {
      setItemBusyId(li.item_id);
      await api.deleteReceiptItem(li.item_id);
      setItems((prev) =>
        prev.map((bill) => {
          if (bill.txn_id !== txnId) return bill;
          const nextLines = bill.line_items.filter((x) => x.item_id !== li.item_id);
          return {
            ...bill,
            line_items: nextLines,
            line_items_count: nextLines.length,
          };
        })
      );
      showToast('Removed item from bill.', 'success');
      onRefreshNeeded();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Could not delete item.'), 'danger');
    } finally {
      setItemBusyId(null);
    }
  };

  const handleParseNoteItems = async (item: InboxItem) => {
    try {
      setProcessingId(item.txn_id);
      const res = await api.parseNoteItems(item.txn_id);
      if (res.created_count > 0) {
        showToast(`Extracted ${res.created_count} item(s) from your note.`, 'success');
      } else {
        showToast('Could not detect items in note — you can still click Add Item manually.', 'warning');
      }
      await loadInbox();
      onRefreshNeeded();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to parse items from note.'), 'danger');
    } finally {
      setProcessingId(null);
    }
  };

  const handleAddInlineItem = async (e: React.FormEvent, txnId: string) => {
    e.preventDefault();
    const priceNum = parseFloat(newItemDraft.price);
    if (!newItemDraft.name.trim() || Number.isNaN(priceNum)) {
      showToast('Enter an item name and valid price.', 'warning');
      return;
    }
    try {
      setProcessingId(txnId);
      await api.addTransactionItem(txnId, {
        name: newItemDraft.name.trim(),
        category: newItemDraft.category,
        qty: parseFloat(newItemDraft.qty) || 1,
        unit: newItemDraft.unit.trim() || 'pcs',
        price: priceNum,
      });
      setAddingItemTxnId(null);
      setNewItemDraft({
        name: '',
        category: categories[0] || 'Misc',
        qty: '1',
        unit: 'pcs',
        price: '',
      });
      showToast('Item added to bill.', 'success');
      await loadInbox();
      onRefreshNeeded();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to add item to bill.'), 'danger');
    } finally {
      setProcessingId(null);
    }
  };

  const flushDirtyItemsForBill = async (item: InboxItem) => {
    for (const li of item.line_items || []) {
      if (li.item_id && itemDrafts[li.item_id]?.dirty) {
        await persistSingleItem(item.txn_id, li, true);
      }
    }
  };

  const handleApprove = async (item: InboxItem, overrideAmount?: number) => {
    const draft = drafts[item.txn_id];
    const parsedAmt = overrideAmount ?? (parseFloat(draft?.amount || '') || item.sms_amount || item.bill_amount || 0);
    const chosenCat = draft?.category;
    const categoryPayload =
      chosenCat && chosenCat !== IGNORE_BILL_CATEGORY ? chosenCat : undefined;
    try {
      setProcessingId(item.txn_id);
      await flushDirtyItemsForBill(item);
      const res = await api.approveTransaction(item.txn_id, {
        category: categoryPayload,
        merchant: (draft?.merchant || item.merchant).trim(),
        final_amount: parsedAmt,
      });
      setItems((prev) => prev.filter((i) => i.txn_id !== item.txn_id));
      if (res.transaction?.sync_status === 'FAILED') {
        showToast(
          'Approved in local database. Google Sheets sync failed and will retry later.',
          'warning'
        );
      } else {
        showToast(`Approved "${draft?.merchant || item.merchant}" to ledger.`, 'success');
      }
      onRefreshNeeded();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Could not approve transaction.'), 'danger');
    } finally {
      setProcessingId(null);
    }
  };

  const handleConfirmReject = async () => {
    if (!rejectTarget) return;
    try {
      setProcessingId(rejectTarget.txn_id);
      await api.rejectTransaction(rejectTarget.txn_id, 'User marked as ignored / transfer in Inbox');
      setItems((prev) => prev.filter((i) => i.txn_id !== rejectTarget.txn_id));
      showToast(`Marked "${rejectTarget.merchant}" as ignored.`, 'success');
      setRejectTarget(null);
      onRefreshNeeded();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Could not ignore transaction.'), 'danger');
    } finally {
      setProcessingId(null);
    }
  };

  const readyCleanItems = items.filter((itm) => getReviewStatusMeta(itm).readyForQuickApprove);

  const handleBulkApproveClean = async () => {
    try {
      setBulkLoading(true);
      let approvedCount = 0;
      for (const itm of readyCleanItems) {
        await flushDirtyItemsForBill(itm);
        const draft = drafts[itm.txn_id];
        const chosenCat = draft?.category;
        await api.approveTransaction(itm.txn_id, {
          category: chosenCat && chosenCat !== IGNORE_BILL_CATEGORY ? chosenCat : undefined,
          merchant: (draft?.merchant || itm.merchant).trim(),
          final_amount: parseFloat(draft?.amount || '') || itm.sms_amount || itm.bill_amount || 0,
        });
        approvedCount += 1;
      }
      setBulkConfirmOpen(false);
      showToast(`Approved ${approvedCount} verified transaction(s).`, 'success');
      onRefreshNeeded();
      void loadInbox();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Bulk approval encountered an error.'), 'danger');
    } finally {
      setBulkLoading(false);
    }
  };

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-5 max-w-5xl mx-auto">
      {/* 1. Summary Header */}
      <Card>
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
          <div>
            <div className="flex items-center gap-2.5">
              <h3 className="text-base sm:text-lg font-bold text-ink">Pending Transactions & Bill Items</h3>
              {items.length > 0 && <Badge tone="warning">{items.length} awaiting review</Badge>}
            </div>
            <p className="text-xs text-slate mt-1">
              Review parsed line items, fix wrong product names or item categories, approve individual items, and approve the overall bill. Overall bill category can auto-derive from item categories.
            </p>
          </div>

          {readyCleanItems.length > 1 && (
            <Button
              variant="primary"
              size="sm"
              icon={<CheckCheck className="w-4 h-4" />}
              onClick={() => setBulkConfirmOpen(true)}
            >
              Approve {readyCleanItems.length} Ready Bills
            </Button>
          )}
        </div>
      </Card>

      {/* 2. Review Cards */}
      {loading ? (
        <div className="space-y-4">
          <LoadingSkeleton className="h-44" />
          <LoadingSkeleton className="h-44" />
        </div>
      ) : items.length > 0 ? (
        <div className="space-y-4">
          {items.map((item) => {
            const meta = getReviewStatusMeta(item);
            const hasLineItems = (item.line_items?.length || 0) > 0;
            const draft = drafts[item.txn_id] || {
              merchant: item.merchant,
              category: hasLineItems ? IGNORE_BILL_CATEGORY : item.category,
              amount: String(item.sms_amount || 0),
            };
            const hasMismatch =
              item.bill_amount !== null &&
              item.sms_amount > 0 &&
              Math.abs(item.bill_amount - item.sms_amount) > 1.0;

            const approvedItemCount = (item.line_items || []).filter((li) => li.verified_by_user).length;
            const totalItemCount = item.line_items?.length || 0;
            const isExpanded = !collapsedItems[item.txn_id];

            return (
              <Card key={item.txn_id} className="space-y-4">
                {/* Header */}
                <div className="flex flex-col sm:flex-row justify-between items-start gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={meta.tone}>{meta.label}</Badge>
                      {hasLineItems && (
                        <Badge tone={approvedItemCount === totalItemCount ? 'success' : 'warning'}>
                          {approvedItemCount}/{totalItemCount} items approved
                        </Badge>
                      )}
                      <span className="text-xs text-slate">
                        {formatDate(item.date)} • {item.payment_mode}
                      </span>
                    </div>
                    <h4 className="text-base font-bold text-ink">{draft.merchant || item.merchant}</h4>
                  </div>

                  <div className="text-left sm:text-right shrink-0">
                    <div className="text-xl font-bold text-ink tabular-nums">
                      {formatCurrency(item.sms_amount, currency)}
                    </div>
                    <span className="text-[11px] text-slate">Bank Debit Amount</span>
                    {item.bill_amount !== null && (
                      <div className="text-xs text-slate mt-0.5 tabular-nums">
                        Receipt Total: <span className="font-semibold text-ink">{formatCurrency(item.bill_amount, currency)}</span>
                      </div>
                    )}
                  </div>
                </div>

                {/* Incomplete AI warning if waiting/processing */}
                {meta.incompleteReason && (
                  <div className="p-3 rounded-xl bg-surface-muted border border-border text-xs text-slate flex items-center gap-2">
                    <Clock className="w-4 h-4 text-accent shrink-0" />
                    <span>{meta.incompleteReason}</span>
                  </div>
                )}

                {/* Bank SMS & User Note */}
                {item.raw_sms && (
                  <div className="p-3 rounded-xl bg-surface-muted text-xs text-slate font-mono leading-relaxed border border-border-subtle">
                    {item.raw_sms}
                  </div>
                )}
                {item.user_note && (
                  <div className="p-3 rounded-xl bg-surface border border-border-subtle text-xs text-ink whitespace-pre-wrap">
                    <span className="font-semibold text-slate mr-1.5">Your Note:</span>
                    {item.user_note}
                  </div>
                )}

                {/* Discrepancy Alert */}
                {hasMismatch && (
                  <div className="p-3.5 rounded-xl bg-warning-bg border border-warning-border text-xs text-warning flex items-start gap-2.5">
                    <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                    <div className="space-y-1">
                      <p className="font-bold">Amount Discrepancy Detected</p>
                      <p>
                        Printed receipt total is{' '}
                        <span className="font-bold">{formatCurrency(item.bill_amount, currency)}</span>, while
                        your bank was debited{' '}
                        <span className="font-bold">{formatCurrency(item.sms_amount, currency)}</span>. Choose
                        which amount to record below.
                      </p>
                    </div>
                  </div>
                )}

                {item.receipt_mismatch_flag && Math.abs(item.receipt_mismatch_amount || 0) > 1.0 && (
                  <div className="p-3.5 rounded-xl bg-warning-bg border border-warning-border text-xs text-warning flex items-start gap-2.5">
                    <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
                    <div className="space-y-1">
                      <p className="font-bold">Itemized Sum Mismatch</p>
                      <p>
                        Parsed line items total{' '}
                        <span className="font-bold">
                          {formatCurrency(item.receipt_items_total || 0, currency)}
                        </span>
                        , which differs from the bill total by{' '}
                        <span className="font-bold">
                          {formatCurrency(Math.abs(item.receipt_mismatch_amount || 0), currency)}
                        </span>
                        . Please verify item quantities and line prices below.
                      </p>
                    </div>
                  </div>
                )}

                {/* Editable Bill-Level Fields */}
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2 border-t border-border-subtle">
                  <div>
                    <label className="block text-[11px] font-semibold text-slate mb-1">Merchant</label>
                    <input
                      type="text"
                      value={draft.merchant}
                      onChange={(e) => updateDraft(item.txn_id, { merchant: e.target.value })}
                      className="w-full px-3 py-2 rounded-xl border border-border bg-surface text-xs font-semibold text-ink"
                    />
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-slate mb-1">
                      {hasLineItems ? 'Overall Bill Category (Optional)' : 'Category'}
                    </label>
                    <select
                      value={draft.category}
                      onChange={(e) => updateDraft(item.txn_id, { category: e.target.value })}
                      className={`w-full px-3 py-2 rounded-xl border border-border bg-surface text-xs font-semibold ${
                        hasLineItems && draft.category === IGNORE_BILL_CATEGORY ? 'text-slate' : 'text-ink'
                      }`}
                    >
                      {hasLineItems && (
                        <option value={IGNORE_BILL_CATEGORY}>
                          Auto (use dominant item category)
                        </option>
                      )}
                      {categories.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-[11px] font-semibold text-slate mb-1">
                      Final Amount ({currency})
                    </label>
                    <input
                      type="number"
                      step="0.01"
                      value={draft.amount}
                      onChange={(e) => updateDraft(item.txn_id, { amount: e.target.value })}
                      className="w-full px-3 py-2 rounded-xl border border-border bg-surface text-xs font-bold text-ink tabular-nums"
                    />
                  </div>
                </div>

                {/* Inline Parsed Line Items for Individual Review & Approval */}
                <div className="rounded-2xl border border-border bg-surface-muted/50 p-3.5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        setCollapsedItems((prev) => ({ ...prev, [item.txn_id]: !prev[item.txn_id] }))
                      }
                      className="inline-flex items-center gap-2 text-xs font-bold text-ink hover:text-brand"
                    >
                      <ShoppingBag className="w-3.5 h-3.5 text-accent" />
                      <span>Parsed Bill Items ({totalItemCount})</span>
                      {totalItemCount > 0 &&
                        (isExpanded ? (
                          <ChevronUp className="w-3.5 h-3.5 text-slate" />
                        ) : (
                          <ChevronDown className="w-3.5 h-3.5 text-slate" />
                        ))}
                    </button>

                    <div className="flex flex-wrap items-center gap-2">
                      {totalItemCount === 0 && Boolean(item.user_note) && (
                        <Button
                          variant="outline"
                          size="sm"
                          loading={processingId === item.txn_id}
                          onClick={() => handleParseNoteItems(item)}
                        >
                          Parse Items from Note
                        </Button>
                      )}
                      <Button
                        variant="outline"
                        size="sm"
                        icon={<Plus className="w-3.5 h-3.5" />}
                        onClick={() =>
                          setAddingItemTxnId((prev) => (prev === item.txn_id ? null : item.txn_id))
                        }
                      >
                        Add Item
                      </Button>
                      {totalItemCount > 0 && approvedItemCount < totalItemCount && (
                        <Button
                          variant="secondary"
                          size="sm"
                          loading={processingId === item.txn_id}
                          icon={<CheckCheck className="w-3.5 h-3.5" />}
                          onClick={() => handleApproveAllItems(item)}
                        >
                          Approve All Items ({totalItemCount - approvedItemCount})
                        </Button>
                      )}
                    </div>
                  </div>

                  {addingItemTxnId === item.txn_id && (
                    <form
                      onSubmit={(e) => handleAddInlineItem(e, item.txn_id)}
                      className="p-3 rounded-xl bg-surface border border-border grid grid-cols-1 sm:grid-cols-12 gap-2 items-end text-xs"
                    >
                      <div className="sm:col-span-4">
                        <label className="block text-[10px] font-semibold text-slate mb-0.5">Item Name</label>
                        <input
                          type="text"
                          required
                          placeholder="e.g. Amul Taaza Milk"
                          value={newItemDraft.name}
                          onChange={(e) => setNewItemDraft({ ...newItemDraft, name: e.target.value })}
                          className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-surface text-ink"
                        />
                      </div>
                      <div className="sm:col-span-3">
                        <label className="block text-[10px] font-semibold text-slate mb-0.5">Category</label>
                        <select
                          value={newItemDraft.category}
                          onChange={(e) =>
                            setNewItemDraft({ ...newItemDraft, category: e.target.value })
                          }
                          className="w-full px-2 py-1.5 rounded-lg border border-border bg-surface text-ink"
                        >
                          {categories.map((cat) => (
                            <option key={cat} value={cat}>
                              {cat}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="sm:col-span-1">
                        <label className="block text-[10px] font-semibold text-slate mb-0.5">Qty</label>
                        <input
                          type="number"
                          step="any"
                          value={newItemDraft.qty}
                          onChange={(e) => setNewItemDraft({ ...newItemDraft, qty: e.target.value })}
                          className="w-full px-2 py-1.5 rounded-lg border border-border bg-surface text-ink tabular-nums"
                        />
                      </div>
                      <div className="sm:col-span-1">
                        <label className="block text-[10px] font-semibold text-slate mb-0.5">Unit</label>
                        <input
                          type="text"
                          value={newItemDraft.unit}
                          onChange={(e) => setNewItemDraft({ ...newItemDraft, unit: e.target.value })}
                          className="w-full px-2 py-1.5 rounded-lg border border-border bg-surface text-ink"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <label className="block text-[10px] font-semibold text-slate mb-0.5">Price ({currency})</label>
                        <input
                          type="number"
                          step="0.01"
                          required
                          value={newItemDraft.price}
                          onChange={(e) => setNewItemDraft({ ...newItemDraft, price: e.target.value })}
                          className="w-full px-2 py-1.5 rounded-lg border border-border bg-surface text-ink tabular-nums"
                        />
                      </div>
                      <div className="sm:col-span-1 flex justify-end">
                        <Button type="submit" variant="primary" size="sm" loading={processingId === item.txn_id}>
                          Save
                        </Button>
                      </div>
                    </form>
                  )}

                  {isExpanded && totalItemCount > 0 && (
                    <div className="space-y-2">
                      {item.line_items.map((li, idx) => {
                        const keyId = li.item_id || `${item.txn_id}_li_${idx}`;
                        const iDraft = (li.item_id && itemDrafts[li.item_id]) || makeItemDraft(li);
                        const isVerified = Boolean(li.verified_by_user) && !iDraft.dirty;
                        const origDesc = li.original_description || '';
                        const showOrig =
                          origDesc && origDesc.toLowerCase() !== iDraft.normalized_name.toLowerCase();

                        return (
                          <div
                            key={keyId}
                            className={`p-3 rounded-xl border bg-surface text-xs space-y-2 ${
                              isVerified
                                ? 'border-border'
                                : li.uncertain_flag
                                ? 'border-warning bg-warning-bg/20'
                                : 'border-accent/40'
                            }`}
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <div className="flex items-center gap-1.5 flex-wrap">
                                {isVerified ? (
                                  <Badge tone="success">Item Approved</Badge>
                                ) : iDraft.dirty ? (
                                  <Badge tone="teal">Edited</Badge>
                                ) : li.uncertain_flag ? (
                                  <Badge tone="warning">Uncertain</Badge>
                                ) : (
                                  <Badge tone="warning">Needs Item Review</Badge>
                                )}
                                {li.item_type && li.item_type !== 'PRODUCT' && (
                                  <Badge tone="neutral">{li.item_type}</Badge>
                                )}
                                {showOrig && (
                                  <span className="text-[11px] text-slate truncate max-w-xs">
                                    Printed: {origDesc}
                                  </span>
                                )}
                              </div>

                              {li.item_id && (
                                <div className="flex items-center gap-1.5">
                                  <Button
                                    type="button"
                                    variant={isVerified ? 'outline' : 'primary'}
                                    size="sm"
                                    loading={itemBusyId === li.item_id}
                                    icon={<Check className="w-3.5 h-3.5" />}
                                    onClick={() => handleApproveSingleItem(item.txn_id, li)}
                                  >
                                    {isVerified ? 'Approved' : iDraft.dirty ? 'Save & Approve Item' : 'Approve Item'}
                                  </Button>
                                  <button
                                    type="button"
                                    disabled={itemBusyId === li.item_id}
                                    onClick={() => handleDeleteLineItem(item.txn_id, li)}
                                    title="Remove wrong item"
                                    className="p-1.5 rounded-lg text-slate hover:text-danger hover:bg-danger-bg transition-colors"
                                  >
                                    <Trash2 className="w-3.5 h-3.5" />
                                  </button>
                                </div>
                              )}
                            </div>

                            <div className="grid grid-cols-1 sm:grid-cols-12 gap-2 items-end">
                              <div className="sm:col-span-4">
                                <label className="block text-[10px] font-semibold text-slate mb-0.5">
                                  Product / Item Name
                                </label>
                                <input
                                  type="text"
                                  aria-label={`Item name for ${iDraft.normalized_name}`}
                                  value={iDraft.normalized_name}
                                  disabled={!li.item_id}
                                  onChange={(e) =>
                                    li.item_id &&
                                    updateItemDraft(li.item_id, li, { normalized_name: e.target.value })
                                  }
                                  className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-surface font-semibold text-ink"
                                />
                              </div>
                              <div className="sm:col-span-3">
                                <label className="block text-[10px] font-semibold text-slate mb-0.5">
                                  Category
                                </label>
                                <select
                                  aria-label={`Category for ${iDraft.normalized_name}`}
                                  value={iDraft.category}
                                  disabled={!li.item_id}
                                  onChange={(e) =>
                                    li.item_id &&
                                    updateItemDraft(li.item_id, li, { category: e.target.value })
                                  }
                                  className="w-full px-2 py-1.5 rounded-lg border border-border bg-surface font-semibold text-ink"
                                >
                                  {!categories.includes(iDraft.category) && (
                                    <option value={iDraft.category}>{iDraft.category}</option>
                                  )}
                                  {categories.map((cat) => (
                                    <option key={cat} value={cat}>
                                      {cat}
                                    </option>
                                  ))}
                                </select>
                              </div>
                              <div className="sm:col-span-1">
                                <label className="block text-[10px] font-semibold text-slate mb-0.5">Qty</label>
                                <input
                                  type="number"
                                  step="any"
                                  value={iDraft.quantity}
                                  disabled={!li.item_id}
                                  onChange={(e) =>
                                    li.item_id &&
                                    updateItemDraft(li.item_id, li, { quantity: e.target.value })
                                  }
                                  className="w-full px-2 py-1.5 rounded-lg border border-border bg-surface text-ink tabular-nums"
                                />
                              </div>
                              <div className="sm:col-span-2">
                                <label className="block text-[10px] font-semibold text-slate mb-0.5">Unit</label>
                                <input
                                  type="text"
                                  value={iDraft.unit}
                                  disabled={!li.item_id}
                                  onChange={(e) =>
                                    li.item_id && updateItemDraft(li.item_id, li, { unit: e.target.value })
                                  }
                                  className="w-full px-2 py-1.5 rounded-lg border border-border bg-surface text-ink"
                                />
                              </div>
                              <div className="sm:col-span-2">
                                <label className="block text-[10px] font-semibold text-slate mb-0.5">
                                  Price ({currency})
                                </label>
                                <input
                                  type="number"
                                  step="0.01"
                                  value={iDraft.line_price}
                                  disabled={!li.item_id}
                                  onChange={(e) =>
                                    li.item_id &&
                                    updateItemDraft(li.item_id, li, { line_price: e.target.value })
                                  }
                                  className="w-full px-2 py-1.5 rounded-lg border border-border bg-surface font-bold text-ink tabular-nums"
                                />
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}

                  {isExpanded && totalItemCount === 0 && addingItemTxnId !== item.txn_id && (
                    <p className="text-[11px] text-slate">
                      No line items added yet. {item.user_note ? 'Click "Parse Items from Note" or "Add Item".' : 'Click "Add Item" to add individual items.'}
                    </p>
                  )}
                </div>

                {/* Supporting Chips + Overall Bill Actions */}
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 border-t border-border-subtle">
                  <div className="flex flex-wrap items-center gap-2">
                    {item.has_receipt && (
                      <Button
                        variant="outline"
                        size="sm"
                        icon={<ShoppingBag className="w-3.5 h-3.5" />}
                        onClick={() => onInspectReceipt(item.txn_id)}
                      >
                        {item.line_items_count > 0
                          ? `View Receipt (${item.line_items_count} items)`
                          : 'View Receipt'}
                      </Button>
                    )}

                    {item.bill_link && (
                      <a
                        href={item.bill_link}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-xs font-semibold text-accent hover:underline px-2 py-1"
                      >
                        <span>Drive File</span>
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>

                  <div className="flex flex-wrap items-center justify-end gap-2">
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={processingId === item.txn_id}
                      icon={<Ban className="w-3.5 h-3.5 text-danger" />}
                      onClick={() => setRejectTarget(item)}
                    >
                      Ignore / Transfer
                    </Button>

                    {hasMismatch && item.bill_amount !== null && (
                      <Button
                        variant="secondary"
                        size="sm"
                        loading={processingId === item.txn_id}
                        onClick={() => handleApprove(item, item.bill_amount || undefined)}
                      >
                        Approve Receipt ({formatCurrency(item.bill_amount, currency)})
                      </Button>
                    )}

                    <Button
                      variant="primary"
                      size="sm"
                      loading={processingId === item.txn_id}
                      disabled={item.status === 'PROCESSING'}
                      icon={<Check className="w-4 h-4" />}
                      onClick={() => handleApprove(item)}
                    >
                      {hasLineItems ? 'Approve Overall Bill' : 'Approve Expense'}
                    </Button>
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      ) : (
        <EmptyState
          icon={<Check className="w-6 h-6 text-success" />}
          title="Inbox is All Clear"
          description="All incoming transactions have been reviewed. New bank alerts and receipts will appear here for approval."
        />
      )}

      {/* Bulk Approve Confirm */}
      <ConfirmDialog
        isOpen={bulkConfirmOpen}
        title="Approve Ready Bills"
        description={`This will approve ${readyCleanItems.length} verified bill(s) without discrepancies into your permanent ledger and sync them to Google Sheets.`}
        confirmLabel={`Approve ${readyCleanItems.length} Bills`}
        loading={bulkLoading}
        onConfirm={handleBulkApproveClean}
        onCancel={() => setBulkConfirmOpen(false)}
      />

      {/* Reject Confirm */}
      <ConfirmDialog
        isOpen={Boolean(rejectTarget)}
        title="Ignore Transaction"
        description={
          rejectTarget
            ? `Mark "${rejectTarget.merchant}" (${formatCurrency(
                rejectTarget.sms_amount,
                currency
              )}) as not a personal expense (for example, a self-transfer or credit card bill)?`
            : ''
        }
        confirmLabel="Mark as Ignored"
        destructive
        loading={Boolean(rejectTarget && processingId === rejectTarget.txn_id)}
        onConfirm={handleConfirmReject}
        onCancel={() => setRejectTarget(null)}
      />
    </div>
  );
};
