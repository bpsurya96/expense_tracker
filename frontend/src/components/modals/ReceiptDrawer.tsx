import React, { useEffect } from 'react';
import { X, ExternalLink, Receipt, ShoppingBag, FileText } from 'lucide-react';
import { TransactionDetail } from '../../types';
import { formatCurrency, formatDate } from '../../lib/format';
import { Badge, Button } from '../ui';

interface ReceiptDrawerProps {
  transaction: TransactionDetail | null;
  currency: string;
  onClose: () => void;
}

export const ReceiptDrawer: React.FC<ReceiptDrawerProps> = ({
  transaction,
  currency,
  onClose,
}) => {
  useEffect(() => {
    if (!transaction) return;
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
      <div className="w-full max-w-md bg-surface h-full shadow-modal border-l border-border flex flex-col justify-between">
        <div className="flex flex-col min-h-0 flex-1">
          {/* Header */}
          <div className="flex items-center justify-between px-6 py-4 border-b border-border bg-surface-muted/70">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-lg bg-brand-subtle text-brand flex items-center justify-center">
                <Receipt className="w-4 h-4" />
              </div>
              <div>
                <h3 className="font-bold text-ink text-base">Receipt & Details</h3>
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

              {(transaction.sms_amount !== null || transaction.bill_amount !== null) && (
                <div className="grid grid-cols-2 gap-2 pt-3 border-t border-border-subtle text-xs">
                  <div>
                    <span className="text-slate block text-[11px]">Bank SMS Amount</span>
                    <span className="font-semibold text-ink tabular-nums">
                      {transaction.sms_amount !== null
                        ? formatCurrency(transaction.sms_amount, currency)
                        : '—'}
                    </span>
                  </div>
                  <div>
                    <span className="text-slate block text-[11px]">Printed Bill Total</span>
                    <span className="font-semibold text-ink tabular-nums">
                      {transaction.bill_amount !== null
                        ? formatCurrency(transaction.bill_amount, currency)
                        : '—'}
                    </span>
                  </div>
                </div>
              )}

              {transaction.description && (
                <p className="text-xs text-slate pt-2 border-t border-border-subtle">
                  {transaction.description}
                </p>
              )}
            </div>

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
            ) : (
              <div className="p-4 rounded-2xl bg-surface-muted border border-border-subtle text-xs text-slate text-center">
                No receipt photo attached to this transaction.
              </div>
            )}

            {/* Line Items */}
            <div className="space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <ShoppingBag className="w-4 h-4 text-accent" />
                  <h4 className="font-bold text-sm text-ink">Extracted Line Items</h4>
                </div>
                <Badge tone="neutral">{transaction.line_items.length} items</Badge>
              </div>

              {transaction.line_items.length > 0 ? (
                <div className="divide-y divide-border border border-border rounded-2xl overflow-hidden bg-surface">
                  {transaction.line_items.map((item, idx) => (
                    <div
                      key={item.item_id || idx}
                      className="p-3.5 flex items-center justify-between gap-3 text-xs hover:bg-surface-muted transition-colors"
                    >
                      <div className="min-w-0">
                        <p className="font-semibold text-ink truncate">{item.item_name || item.name}</p>
                        <p className="text-[11px] text-slate mt-0.5">
                          {item.quantity} {item.unit} • {item.micro_category || item.category || 'Misc'}
                        </p>
                      </div>
                      <span className="font-bold text-ink tabular-nums shrink-0">
                        {formatCurrency(Number(item.line_price ?? item.price ?? 0), currency)}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="p-6 rounded-2xl bg-surface-muted border border-dashed border-border text-center">
                  <p className="text-xs font-semibold text-ink">No line items recorded</p>
                  <p className="text-[11px] text-slate mt-1">
                    Line items appear automatically when a receipt photo is processed by the receipt extractor.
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
