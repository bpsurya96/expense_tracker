import React, { useState } from 'react';
import { X, Sparkles, Check, UploadCloud } from 'lucide-react';
import { api } from '../../lib/api';

interface AddExpenseModalProps {
  isOpen: boolean;
  onClose: () => void;
  onCreated: () => void;
}

const CATEGORIES = [
  'Food', 'Groceries', 'Travel', 'Utilities', 'Shopping',
  'Health', 'Entertainment', 'Bills & Subscriptions',
  'Personal / Family', 'Misc'
];

export const AddExpenseModal: React.FC<AddExpenseModalProps> = ({ isOpen, onClose, onCreated }) => {
  if (!isOpen) return null;

  const [amount, setAmount] = useState<string>('');
  const [merchant, setMerchant] = useState<string>('');
  const [category, setCategory] = useState<string>('Groceries');
  const [paymentMode, setPaymentMode] = useState<string>('UPI');
  const [date, setDate] = useState<string>(new Date().toISOString().split('T')[0]);
  const [description, setDescription] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!amount || parseFloat(amount) <= 0) {
      setError('Please enter a valid expense amount');
      return;
    }
    if (!merchant.trim()) {
      setError('Please specify the merchant or payee');
      return;
    }

    try {
      setLoading(true);
      setError(null);
      await api.createTransaction({
        amount: parseFloat(amount),
        merchant: merchant.trim(),
        category,
        payment_mode: paymentMode,
        date,
        description: description.trim() || undefined,
      });
      onCreated();
      onClose();
    } catch (err: any) {
      setError(err.message || 'Failed to save transaction');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-sm animate-in fade-in">
      <div className="bg-surface w-full max-w-lg rounded-2xl border border-border shadow-2xl p-6 relative">
        <button
          onClick={onClose}
          className="absolute top-4 right-4 text-text-soft hover:text-text-main p-1.5 rounded-lg hover:bg-cream-200 transition-colors"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="flex items-center gap-2 mb-4">
          <div className="w-8 h-8 rounded-lg bg-terracotta-100 flex items-center justify-center text-terracotta-600 font-bold">
            ₹
          </div>
          <h3 className="text-lg font-bold text-text-main">Record An Expense</h3>
        </div>

        {error && (
          <div className="mb-4 p-3 rounded-xl bg-crimson-50 text-crimson-600 text-xs font-semibold border border-crimson-100">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          {/* Amount Input */}
          <div>
            <label className="block text-xs font-bold text-text-muted mb-1">Amount (INR)</label>
            <div className="relative">
              <span className="absolute left-3.5 top-1/2 -translate-y-1/2 text-lg font-bold text-text-soft">₹</span>
              <input
                type="number"
                step="0.01"
                required
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                placeholder="0.00"
                className="w-full pl-9 pr-4 py-2.5 rounded-xl border border-border bg-cream-50 font-bold text-lg text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500"
              />
            </div>
          </div>

          {/* Merchant & Date */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-bold text-text-muted mb-1">Merchant / Shop</label>
              <input
                type="text"
                required
                value={merchant}
                onChange={(e) => setMerchant(e.target.value)}
                placeholder="e.g. Zepto, DMart, Starbucks"
                className="w-full px-3.5 py-2 rounded-xl border border-border bg-cream-50 text-sm text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500"
              />
            </div>
            <div>
              <label className="block text-xs font-bold text-text-muted mb-1">Date</label>
              <input
                type="date"
                required
                value={date}
                onChange={(e) => setDate(e.target.value)}
                className="w-full px-3.5 py-2 rounded-xl border border-border bg-cream-50 text-sm text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500"
              />
            </div>
          </div>

          {/* Category Selector */}
          <div>
            <label className="block text-xs font-bold text-text-muted mb-1">Category</label>
            <div className="flex flex-wrap gap-1.5 max-h-32 overflow-y-auto custom-scrollbar p-1">
              {CATEGORIES.map((cat) => (
                <button
                  type="button"
                  key={cat}
                  onClick={() => setCategory(cat)}
                  className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition-all ${
                    category === cat
                      ? 'bg-terracotta-500 text-white shadow-card'
                      : 'bg-cream-100 text-text-muted border border-border hover:bg-cream-200'
                  }`}
                >
                  {cat}
                </button>
              ))}
            </div>
          </div>

          {/* Payment Mode */}
          <div>
            <label className="block text-xs font-bold text-text-muted mb-1">Payment Mode</label>
            <div className="grid grid-cols-4 gap-2">
              {['UPI', 'Card', 'Cash', 'NetBanking'].map((mode) => (
                <button
                  type="button"
                  key={mode}
                  onClick={() => setPaymentMode(mode)}
                  className={`py-1.5 rounded-xl text-xs font-bold border transition-all ${
                    paymentMode === mode
                      ? 'bg-surface text-terracotta-600 border-terracotta-500 shadow-card'
                      : 'bg-cream-50 text-text-muted border-border hover:bg-cream-100'
                  }`}
                >
                  {mode}
                </button>
              ))}
            </div>
          </div>

          {/* Note / Description */}
          <div>
            <label className="block text-xs font-bold text-text-muted mb-1">Description / Note</label>
            <input
              type="text"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="e.g. Weekly grocery restock, vegetables, milk"
              className="w-full px-3.5 py-2 rounded-xl border border-border bg-cream-50 text-sm text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500"
            />
          </div>

          {/* Action Buttons */}
          <div className="flex justify-end gap-2.5 pt-2 border-t border-border mt-4">
            <button
              type="button"
              onClick={onClose}
              className="px-4 py-2 rounded-xl text-xs font-bold text-text-muted hover:bg-cream-200 transition-colors"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={loading}
              className="flex items-center gap-1.5 px-5 py-2 rounded-xl text-xs font-bold bg-terracotta-500 hover:bg-terracotta-600 text-white shadow-card transition-all disabled:opacity-50"
            >
              {loading ? 'Saving...' : 'Save Expense'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
};
