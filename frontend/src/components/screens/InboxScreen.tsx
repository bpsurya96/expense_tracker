import React, { useState, useEffect } from 'react';
import { Check, X, AlertCircle, ShoppingBag, ExternalLink, Sparkles, Inbox } from 'lucide-react';
import { api } from '../../lib/api';
import { InboxItem } from '../../types';

interface InboxScreenProps {
  onInspectReceipt: (txnId: string) => void;
  onRefreshNeeded: () => void;
}

export const InboxScreen: React.FC<InboxScreenProps> = ({ onInspectReceipt, onRefreshNeeded }) => {
  const [items, setItems] = useState<InboxItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [processingId, setProcessingId] = useState<string | null>(null);

  const loadInbox = async () => {
    try {
      setLoading(true);
      const res = await api.getInbox();
      setItems(res.items);
    } catch (err) {
      console.error('Failed to load inbox items:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadInbox();
  }, []);

  const handleApprove = async (item: InboxItem) => {
    try {
      setProcessingId(item.txn_id);
      await api.approveTransaction(item.txn_id, {
        category: item.category,
        merchant: item.merchant,
        final_amount: item.sms_amount || item.bill_amount || 0,
      });
      // Optimistic update
      setItems((prev) => prev.filter((i) => i.txn_id !== item.txn_id));
      onRefreshNeeded();
    } catch (err: any) {
      alert(err.message || 'Failed to approve transaction');
    } finally {
      setProcessingId(null);
    }
  };

  const handleReject = async (item: InboxItem) => {
    if (confirm('Mark this transaction as ignored (not a personal spend)?')) {
      try {
        setProcessingId(item.txn_id);
        await api.rejectTransaction(item.txn_id, 'User marked as ignored in Inbox');
        setItems((prev) => prev.filter((i) => i.txn_id !== item.txn_id));
        onRefreshNeeded();
      } catch (err: any) {
        alert(err.message || 'Failed to reject transaction');
      } finally {
        setProcessingId(null);
      }
    }
  };

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-5xl mx-auto">
      {/* 1. Triage Summary Header */}
      <div className="bg-surface p-6 rounded-2xl border border-border shadow-card flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-lg font-bold text-text-main">Inbox & Approval Triage</h3>
            {items.length > 0 && (
              <span className="px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-500 text-white">
                {items.length} Pending
              </span>
            )}
          </div>
          <p className="text-xs text-text-muted mt-1">
            Review incoming bank debits, verify AI extracted categories, and approve expenses into your ledger.
          </p>
        </div>

        {items.length > 1 && (
          <button
            onClick={async () => {
              for (const itm of items) {
                await handleApprove(itm);
              }
            }}
            className="flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold bg-sage-600 hover:bg-sage-700 text-white shadow-card transition-colors"
          >
            <Check className="w-4 h-4" />
            <span>Approve All ({items.length})</span>
          </button>
        )}
      </div>

      {/* 2. Pending Cards List */}
      {loading ? (
        <div className="p-12 text-center text-xs text-text-muted">Loading pending queue...</div>
      ) : items.length > 0 ? (
        <div className="space-y-4">
          {items.map((item) => {
            const hasMismatch =
              item.bill_amount &&
              item.sms_amount &&
              Math.abs(item.bill_amount - item.sms_amount) > 1.0;

            return (
              <div
                key={item.txn_id}
                className="bg-surface rounded-2xl border border-border shadow-card p-5 sm:p-6 space-y-4 hover:border-terracotta-200 transition-colors"
              >
                {/* Top Info Bar */}
                <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-2">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-xl bg-terracotta-50 flex items-center justify-center text-terracotta-600 font-bold text-lg">
                      {item.category === 'Groceries' ? '🛒' : item.category === 'Food' ? '🍽️' : '💳'}
                    </div>
                    <div>
                      <h4 className="font-bold text-text-main text-base">{item.merchant}</h4>
                      <p className="text-xs text-text-muted">
                        {item.date || 'Today'} • {item.payment_mode} • Status:{' '}
                        <span className="font-semibold text-amber-600">{item.status}</span>
                      </p>
                    </div>
                  </div>

                  <div className="text-left sm:text-right">
                    <span className="text-2xl font-extrabold text-text-main">₹{item.sms_amount.toFixed(2)}</span>
                    <span className="block text-[11px] text-text-muted">Bank Debit Amount</span>
                  </div>
                </div>

                {/* Bank SMS Text */}
                {item.raw_sms && (
                  <div className="p-3 rounded-xl bg-cream-100 text-xs text-text-muted font-mono leading-relaxed border border-border-subtle">
                    {item.raw_sms}
                  </div>
                )}

                {/* Amount Discrepancy Alert */}
                {hasMismatch && (
                  <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 text-xs text-amber-800 flex items-start gap-2.5">
                    <AlertCircle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
                    <div>
                      <p className="font-bold">Amount Discrepancy Detected</p>
                      <p className="mt-0.5 text-amber-700">
                        Printed receipt total is <span className="font-bold">₹{item.bill_amount?.toFixed(2)}</span>, but your bank was debited <span className="font-bold">₹{item.sms_amount.toFixed(2)}</span> (likely due to coupons or delivery fees). Approving will record the actual bank debit of ₹{item.sms_amount.toFixed(2)}.
                      </p>
                    </div>
                  </div>
                )}

                {/* AI Suggestions & Line Items Badge */}
                <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-border-subtle">
                  <div className="flex items-center gap-2">
                    <span className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-terracotta-50 text-terracotta-600 text-xs font-bold border border-terracotta-200/50">
                      <Sparkles className="w-3.5 h-3.5" />
                      <span>{item.category}</span>
                    </span>

                    {item.line_items_count > 0 && (
                      <button
                        onClick={() => onInspectReceipt(item.txn_id)}
                        className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-cream-200 text-text-main text-xs font-bold hover:bg-cream-300 transition-colors"
                      >
                        <ShoppingBag className="w-3.5 h-3.5 text-text-muted" />
                        <span>{item.line_items_count} line items parsed</span>
                      </button>
                    )}

                    {item.bill_link && (
                      <a
                        href={item.bill_link}
                        target="_blank"
                        rel="noreferrer"
                        className="flex items-center gap-1 text-xs text-terracotta-600 font-semibold hover:underline"
                      >
                        <span>View Bill</span>
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>

                  {/* Action Buttons */}
                  <div className="flex items-center gap-2 w-full sm:w-auto justify-end">
                    <button
                      disabled={processingId === item.txn_id}
                      onClick={() => handleReject(item)}
                      className="px-3.5 py-2 rounded-xl text-xs font-bold text-text-muted hover:bg-crimson-50 hover:text-crimson-600 border border-border hover:border-crimson-200 transition-colors"
                    >
                      Ignore / Transfer
                    </button>
                    <button
                      disabled={processingId === item.txn_id}
                      onClick={() => handleApprove(item)}
                      className="flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold bg-sage-600 hover:bg-sage-700 text-white shadow-card transition-colors disabled:opacity-50"
                    >
                      <Check className="w-4 h-4" />
                      <span>{processingId === item.txn_id ? 'Approving...' : 'Approve Spend'}</span>
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="p-16 text-center bg-surface border border-dashed border-border rounded-2xl">
          <div className="w-12 h-12 rounded-2xl bg-sage-50 text-sage-600 flex items-center justify-center mx-auto mb-3">
            <Check className="w-6 h-6" />
          </div>
          <h4 className="font-bold text-text-main text-base">Inbox is All Clean!</h4>
          <p className="text-xs text-text-muted mt-1 max-w-sm mx-auto">
            All bank transactions have been reviewed and approved. When new bank SMS alerts arrive from your Android device, they will appear here.
          </p>
        </div>
      )}
    </div>
  );
};
