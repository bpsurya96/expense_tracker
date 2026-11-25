import React, { useState, useEffect, useCallback } from 'react';
import {
  Check,
  AlertCircle,
  ShoppingBag,
  ExternalLink,
  Clock,
  CheckCheck,
  Ban,
} from 'lucide-react';
import { api } from '../../lib/api';
import { formatCurrency, formatDate, friendlyErrorMessage } from '../../lib/format';
import { InboxItem } from '../../types';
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

interface InboxScreenProps {
  currency: string;
  onInspectReceipt: (txnId: string) => void;
  onRefreshNeeded: () => void;
}

const CATEGORIES = [
  'Food',
  'Groceries',
  'Travel',
  'Utilities',
  'Shopping',
  'Health',
  'Entertainment',
  'Bills & Subscriptions',
  'Personal / Family',
  'Misc',
];

interface DraftEdit {
  merchant: string;
  category: string;
  amount: string;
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
      incompleteReason: 'Automatic extraction could not read all details. Please verify merchant and category.',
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
  onInspectReceipt,
  onRefreshNeeded,
}) => {
  const { showToast } = useToast();
  const [items, setItems] = useState<InboxItem[]>([]);
  const [drafts, setDrafts] = useState<Record<string, DraftEdit>>({});
  const [loading, setLoading] = useState<boolean>(true);
  const [processingId, setProcessingId] = useState<string | null>(null);
  const [bulkConfirmOpen, setBulkConfirmOpen] = useState<boolean>(false);
  const [bulkLoading, setBulkLoading] = useState<boolean>(false);
  const [rejectTarget, setRejectTarget] = useState<InboxItem | null>(null);

  const loadInbox = useCallback(async () => {
    try {
      setLoading(true);
      const res = await api.getInbox();
      setItems(res.items);
      const nextDrafts: Record<string, DraftEdit> = {};
      res.items.forEach((itm) => {
        nextDrafts[itm.txn_id] = {
          merchant: itm.merchant || 'Unknown Merchant',
          category: itm.category || 'Misc',
          amount: String(itm.sms_amount || itm.bill_amount || 0),
        };
      });
      setDrafts(nextDrafts);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load inbox items.'), 'danger');
    } finally {
      setLoading(false);
    }
  }, [showToast]);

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

  const handleApprove = async (item: InboxItem, overrideAmount?: number) => {
    const draft = drafts[item.txn_id];
    const parsedAmt = overrideAmount ?? (parseFloat(draft?.amount || '') || item.sms_amount || item.bill_amount || 0);
    try {
      setProcessingId(item.txn_id);
      const res = await api.approveTransaction(item.txn_id, {
        category: draft?.category || item.category,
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
        const draft = drafts[itm.txn_id];
        await api.approveTransaction(itm.txn_id, {
          category: draft?.category || itm.category,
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
              <h3 className="text-base sm:text-lg font-bold text-ink">Pending Transactions</h3>
              {items.length > 0 && <Badge tone="warning">{items.length} awaiting review</Badge>}
            </div>
            <p className="text-xs text-slate mt-1">
              Verify merchant details, receipt totals, and categories before committing expenses to your ledger.
            </p>
          </div>

          {readyCleanItems.length > 1 && (
            <Button
              variant="primary"
              size="sm"
              icon={<CheckCheck className="w-4 h-4" />}
              onClick={() => setBulkConfirmOpen(true)}
            >
              Approve {readyCleanItems.length} Ready Items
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
            const draft = drafts[item.txn_id] || {
              merchant: item.merchant,
              category: item.category,
              amount: String(item.sms_amount || 0),
            };
            const hasMismatch =
              item.bill_amount !== null &&
              item.sms_amount > 0 &&
              Math.abs(item.bill_amount - item.sms_amount) > 1.0;

            return (
              <Card key={item.txn_id} className="space-y-4">
                {/* Header */}
                <div className="flex flex-col sm:flex-row justify-between items-start gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={meta.tone}>{meta.label}</Badge>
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

                {/* Editable Review Fields */}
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
                    <label className="block text-[11px] font-semibold text-slate mb-1">Category</label>
                    <select
                      value={draft.category}
                      onChange={(e) => updateDraft(item.txn_id, { category: e.target.value })}
                      className="w-full px-3 py-2 rounded-xl border border-border bg-surface text-xs font-semibold text-ink"
                    >
                      {CATEGORIES.map((c) => (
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

                {/* Supporting Chips + Actions */}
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
                      Approve Expense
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
        title="Approve Ready Expenses"
        description={`This will approve ${readyCleanItems.length} verified expense(s) without discrepancies into your permanent ledger and sync them to Google Sheets.`}
        confirmLabel={`Approve ${readyCleanItems.length} Expenses`}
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
