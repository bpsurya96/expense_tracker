import React, { useState } from 'react';
import { api } from '../../lib/api';
import { DEFAULT_CATEGORIES } from '../../lib/categories';
import { friendlyErrorMessage } from '../../lib/format';
import { Modal, Button, Input, useToast } from '../ui';

interface AddExpenseModalProps {
  isOpen: boolean;
  currency: string;
  categories?: string[];
  onClose: () => void;
  onCreated: () => void;
}

export const AddExpenseModal: React.FC<AddExpenseModalProps> = ({
  isOpen,
  currency,
  categories = DEFAULT_CATEGORIES,
  onClose,
  onCreated,
}) => {
  const { showToast } = useToast();
  const [amount, setAmount] = useState<string>('');
  const [merchant, setMerchant] = useState<string>('');
  const [category, setCategory] = useState<string>('Groceries');
  const [paymentMode, setPaymentMode] = useState<string>('UPI');
  const [bankName, setBankName] = useState<string>('');
  const [maskedAccount, setMaskedAccount] = useState<string>('');
  const [date, setDate] = useState<string>(() => new Date().toISOString().split('T')[0]);
  const [description, setDescription] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const resetForm = () => {
    setAmount('');
    setMerchant('');
    setCategory('Groceries');
    setPaymentMode('UPI');
    setBankName('');
    setMaskedAccount('');
    setDate(new Date().toISOString().split('T')[0]);
    setDescription('');
    setError(null);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const numAmt = parseFloat(amount);
    if (!amount || Number.isNaN(numAmt) || numAmt <= 0) {
      setError('Please enter a valid expense amount greater than 0.');
      return;
    }
    if (!merchant.trim()) {
      setError('Please enter the merchant or payee name.');
      return;
    }

    try {
      setLoading(true);
      setError(null);
      await api.createTransaction({
        amount: numAmt,
        merchant: merchant.trim(),
        category,
        payment_mode: paymentMode,
        bank_name: bankName.trim() || undefined,
        masked_account: maskedAccount.trim() || undefined,
        date,
        description: description.trim() || undefined,
      });
      showToast(`Added ${merchant.trim()} (${currency}${numAmt.toFixed(2)}) to your ledger.`, 'success');
      resetForm();
      onCreated();
      onClose();
    } catch (err) {
      setError(friendlyErrorMessage(err, 'Could not save this expense.'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Record Expense"
      subtitle="Manually add a verified spend to your ledger"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        {error && (
          <div className="p-3 rounded-xl bg-danger-bg text-danger text-xs font-semibold border border-danger-border">
            {error}
          </div>
        )}

        <Input
          label={`Amount (${currency})`}
          type="number"
          step="0.01"
          min="0.01"
          required
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          placeholder="0.00"
          leftAddon={<span className="font-bold text-sm">{currency}</span>}
          className="font-bold text-base tabular-nums"
        />

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Input
            label="Merchant / Payee"
            type="text"
            required
            value={merchant}
            onChange={(e) => setMerchant(e.target.value)}
            placeholder="e.g. Zepto, DMart, Swiggy"
          />
          <Input
            label="Date"
            type="date"
            required
            value={date}
            onChange={(e) => setDate(e.target.value)}
          />
        </div>

        <div className="space-y-1.5">
          <span className="block text-xs font-semibold text-ink">Category</span>
          <div className="flex flex-wrap gap-1.5">
            {categories.map((cat) => (
              <button
                type="button"
                key={cat}
                onClick={() => setCategory(cat)}
                className={`px-3 py-1.5 rounded-xl text-xs font-semibold border transition-colors ${
                  category === cat
                    ? 'bg-brand text-white border-brand'
                    : 'bg-surface-muted text-slate border-border hover:text-ink'
                }`}
              >
                {cat}
              </button>
            ))}
          </div>
        </div>

        <div className="space-y-1.5">
          <span className="block text-xs font-semibold text-ink">Payment Mode</span>
          <div className="grid grid-cols-4 gap-2">
            {['UPI', 'Card', 'Cash', 'NetBanking'].map((mode) => (
              <button
                type="button"
                key={mode}
                onClick={() => setPaymentMode(mode)}
                className={`py-2 rounded-xl text-xs font-semibold border transition-colors ${
                  paymentMode === mode
                    ? 'bg-action-subtle text-action border-action/40'
                    : 'bg-surface-muted text-slate border-border hover:text-ink'
                }`}
              >
                {mode}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Input
            label="Bank / Issuer (Optional)"
            type="text"
            value={bankName}
            onChange={(e) => setBankName(e.target.value)}
            placeholder="e.g. HDFC Bank, Axis Bank, ICICI Bank"
          />
          <Input
            label="Card / Account Last 4 (Optional)"
            type="text"
            value={maskedAccount}
            onChange={(e) => setMaskedAccount(e.target.value)}
            placeholder="e.g. 4725 or XX7785"
          />
        </div>

        <Input
          label="Note / Description (Optional)"
          type="text"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="e.g. Weekly grocery restock, milk and vegetables"
        />

        <div className="flex justify-end gap-2.5 pt-3 border-t border-border">
          <Button variant="outline" size="md" onClick={onClose} disabled={loading}>
            Cancel
          </Button>
          <Button type="submit" variant="primary" size="md" loading={loading}>
            Save Expense
          </Button>
        </div>
      </form>
    </Modal>
  );
};
