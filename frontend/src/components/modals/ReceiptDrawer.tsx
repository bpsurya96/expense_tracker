import React from 'react';
import { X, ExternalLink, Receipt, ShoppingBag } from 'lucide-react';
import { TransactionDetail } from '../../types';

interface ReceiptDrawerProps {
  transaction: TransactionDetail | null;
  onClose: () => void;
}

export const ReceiptDrawer: React.FC<ReceiptDrawerProps> = ({ transaction, onClose }) => {
  if (!transaction) return null;

  return (
    <div className="fixed inset-0 z-50 overflow-hidden bg-black/30 backdrop-blur-xs flex justify-end animate-in fade-in">
      <div className="w-full max-w-md bg-surface h-full shadow-2xl border-l border-border flex flex-col justify-between animate-in slide-in-from-right duration-200">
        <div>
          {/* Header */}
          <div className="flex items-center justify-between px-6 py-4 border-b border-border bg-cream-100/60">
            <div className="flex items-center gap-2">
              <Receipt className="w-5 h-5 text-terracotta-500" />
              <h3 className="font-bold text-text-main text-base">Receipt & Line Items</h3>
            </div>
            <button
              onClick={onClose}
              className="p-1 rounded-lg hover:bg-cream-200 text-text-soft hover:text-text-main transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>

          <div className="p-6 overflow-y-auto max-h-[calc(100vh-140px)] custom-scrollbar space-y-6">
            {/* Top Summary Card */}
            <div className="p-4 rounded-xl bg-cream-50 border border-border">
              <div className="flex justify-between items-start mb-2">
                <div>
                  <h4 className="font-bold text-text-main text-lg">{transaction.merchant}</h4>
                  <p className="text-xs text-text-muted">{transaction.date || 'No Date'}</p>
                </div>
                <div className="text-right">
                  <span className="text-xl font-bold text-terracotta-600">₹{transaction.amount.toFixed(2)}</span>
                  <p className="text-[10px] font-bold text-sage-600 bg-sage-50 px-2 py-0.5 rounded-full mt-0.5">
                    {transaction.status}
                  </p>
                </div>
              </div>

              {transaction.description && (
                <p className="text-xs text-text-muted mt-2 border-t border-border-subtle pt-2 italic">
                  "{transaction.description}"
                </p>
              )}
            </div>

            {/* Receipt Link / View in Drive */}
            {transaction.bill_link ? (
              <div className="p-3.5 rounded-xl bg-surface border border-border flex items-center justify-between">
                <div className="flex items-center gap-2.5">
                  <div className="w-8 h-8 rounded-lg bg-terracotta-100 flex items-center justify-center text-terracotta-600">
                    📸
                  </div>
                  <div>
                    <p className="text-xs font-bold text-text-main">Receipt Photo</p>
                    <p className="text-[11px] text-text-soft">Archived in Google Drive</p>
                  </div>
                </div>
                <a
                  href={transaction.bill_link}
                  target="_blank"
                  rel="noreferrer"
                  className="flex items-center gap-1 text-xs font-bold text-terracotta-600 hover:text-terracotta-700 bg-terracotta-50 px-3 py-1.5 rounded-lg border border-terracotta-200 transition-colors"
                >
                  <span>Open</span>
                  <ExternalLink className="w-3.5 h-3.5" />
                </a>
              </div>
            ) : (
              <p className="text-xs text-text-soft italic text-center py-2">No photo attachment on this transaction</p>
            )}

            {/* Line Items Section */}
            <div>
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-1.5">
                  <ShoppingBag className="w-4 h-4 text-terracotta-500" />
                  <h4 className="font-bold text-sm text-text-main">Extracted Line Items</h4>
                </div>
                <span className="text-xs font-bold px-2 py-0.5 rounded-full bg-cream-200 text-text-muted">
                  {transaction.line_items.length} items
                </span>
              </div>

              {transaction.line_items.length > 0 ? (
                <div className="divide-y divide-border border border-border rounded-xl overflow-hidden bg-surface">
                  {transaction.line_items.map((item, idx) => (
                    <div key={idx} className="p-3 flex items-center justify-between text-xs hover:bg-cream-50 transition-colors">
                      <div>
                        <p className="font-bold text-text-main">{item.item_name || item.name}</p>
                        <p className="text-[11px] text-text-soft">
                          {item.quantity} {item.unit} • {item.micro_category || item.category || 'Misc'}
                        </p>
                      </div>
                      <span className="font-bold text-text-main">₹{Number(item.line_price || item.price || 0).toFixed(2)}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="p-6 rounded-xl bg-cream-50/70 border border-dashed border-border text-center">
                  <p className="text-xs text-text-muted">No individual line items parsed.</p>
                  <p className="text-[11px] text-text-soft mt-1">
                    Line items are parsed automatically when receipt photos are scanned with Ollama.
                  </p>
                </div>
              )}
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="p-4 border-t border-border bg-cream-100/60 flex justify-end">
          <button
            onClick={onClose}
            className="px-4 py-2 rounded-xl text-xs font-bold bg-surface border border-border hover:bg-cream-200 text-text-main transition-colors"
          >
            Close
          </button>
        </div>
      </div>
    </div>
  );
};
