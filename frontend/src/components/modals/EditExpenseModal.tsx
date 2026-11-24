import React, { useState, useEffect } from 'react';
import { X, Check } from 'lucide-react';
import { api } from '../../lib/api';
import { TransactionItem } from '../../types';

interface EditExpenseModalProps {
  isOpen: boolean;
  transaction: TransactionItem | null;
  onClose: () => void;
  onUpdated: () => void;
}

const CATEGORIES = [
  'Food', 'Groceries', 'Travel', 'Utilities', 'Shopping',
  'Health', 'Entertainment', 'Bills & Subscriptions',
  'Personal / Family', 'Misc'
];

const PAYMENT_MODES = ['UPI', 'Card', 'NetBanking', 'Cash'];

export const EditExpenseModal: React.FC<EditExpenseModalProps> = ({
  isOpen,
  transaction,
  onClose,
  onUpdated,
}) => {
  const [amount, setAmount] = useState<string>('');
  const [merchant, setMerchant] = useState<string>('');
  const [category, setCategory] = useState<string>('Groceries');
  const [paymentMode, setPaymentMode] = useState<string>('UPI');
  const [date, setDate] = useState<string>('');
  const [description, setDescription] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (transaction) {
      setAmount(String(transaction.amount));
      setMerchant(transaction.merchant || '');
      setCategory(transaction.category || 'Misc');
      setPaymentMode(transaction.payment_mode || 'UPI');
      setDate(transaction.date || '');
      setDescription(transaction.description || '');
      setError(null);
    }
  }, [transaction]);

  if (!isOpen || !transaction) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsedAmount = parseFloat(amount);
    if (!amount || isNaN(parsedAmount) || parsedAmount <= 0) {
      setError('Please enter a valid expense amount.');
      return;
    }
    if (!merchant.trim()) {
      setError('Merchant name cannot be empty.');
      return;
    }

    try {
      setLoading(true);
      setError(null);
      await api.updateTransaction(transaction.txn_id, {
        amount: parsedAmount,
        merchant: merchant.trim(),
        category,
        payment_mode: paymentMode,
        date: date || undefined,
        description: description.trim() || undefined,
      });
      onUpdated();
      onClose();
    } catch (err: any) {
      setError(err.message || 'Failed to update transaction.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-xs animate-in fade-in">
      <div className="bg-surface w-full max-w-md rounded-2xl border border-border shadow-2xl overflow-hidden flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between p-4 sm:p-5 border-b border-border bg-cream-50/50">
          <div>
            <h3 className="font-bold text-text-main text-base">Edit Transaction</h3>
            <p className="text-xs text-text-muted">ID: {transaction.txn_id}</p>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-text-soft hover:bg-cream-200 hover:text-text-main transition-colors"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Form */}
        <form onSubmit={handleSubmit} className="p-4 sm:p-6 space-y-4">
          {error && (
            <div className="p-3 rounded-xl bg-crimson-50 text-crimson-600 text-xs font-semibold border border-crimson-100">
              {error}
            </div>
          )}

          <div>
            <label className="block text-xs font-bold text-text-muted mb-1">Amount (₹) *</label>
            <div className="relative">
              <span className="absolute left-3.5 top-1/2 -translate-y-1/2 font-bold text-text-soft text-sm">₹</span>
              <input
                type="number"
                step="0.01"
                required
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                className="w-full pl-8 pr-3.5 py-2.5 rounded-xl border border-border bg-cream-50/40 text-sm font-bold text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs font-bold text-text-muted mb-1">Merchant / Payee *</label>
            <input
              type="text"
              required
              value={merchant}
              onChange={(e) => setMerchant(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-xl border border-border bg-cream-50/40 text-xs font-semibold text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-bold text-text-muted mb-1">Category</label>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full px-3 py-2.5 rounded-xl border border-border bg-cream-50/40 text-xs font-semibold text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500 cursor-pointer"
              >
                {CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-bold text-text-muted mb-1">Payment Mode</label>
              <select
                value={paymentMode}
                onChange={(e) => setPaymentMode(e.target.value)}
                className="w-full px-3 py-2.5 rounded-xl border border-border bg-cream-50/40 text-xs font-semibold text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500 cursor-pointer"
              >
                {PAYMENT_MODES.map((pm) => (
                  <option key={pm} value={pm}>
                    {pm}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs font-bold text-text-muted mb-1">Date</label>
            <input
              type="date"
              value={date}
              onChange={(e) => setDate(e.target.value)}
              className="w-full px-3.5 py-2.5 rounded-xl border border-border bg-cream-50/40 text-xs font-semibold text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500"
            />
          </div>

          <div>
            <label className="block text-xs font-bold text-text-muted mb-1">Note / Description</label>
            <input
              type="text"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional comment or context"
              className="w-full px-3.5 py-2.5 rounded-xl border border-border bg-cream-50/40 text-xs font-medium text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500"
            />
          </div>

          <div className="pt-2 flex justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2.5 rounded-xl border border-border text-xs font-bold text-text-muted hover:bg-cream-100 transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="flex items-center gap-1.5 px-5 py-2.5 rounded-xl bg-terracotta-500 hover:bg-terracotta-600 disabled:opacity-50 text-white text-xs font-bold shadow-card transition-all"
            >
              <Check className="w-4 h-4" />
              <span>{loading ? 'Saving...' : 'Update Expense'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
