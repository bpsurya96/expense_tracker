import React, { useState } from 'react';
import { Check } from 'lucide-react';
import { api } from '../../lib/api';
import { DEFAULT_CATEGORIES } from '../../lib/categories';
import { friendlyErrorMessage } from '../../lib/format';
import { TransactionItem } from '../../types';
import { Modal, Button, Input, Select, useToast } from '../ui';

interface EditExpenseModalProps {
  isOpen: boolean;
  currency: string;
  categories?: string[];
  transaction: TransactionItem | null;
  onClose: () => void;
  onUpdated: () => void;
}

const PAYMENT_MODES = ['UPI', 'Card', 'NetBanking', 'Cash'];

export const EditExpenseModal: React.FC<EditExpenseModalProps> = ({
  isOpen,
  currency,
  categories = DEFAULT_CATEGORIES,
  transaction,
  onClose,
  onUpdated,
}) => {
  const { showToast } = useToast();
  const [amount, setAmount] = useState<string>(() => (transaction ? String(transaction.amount) : ''));
  const [merchant, setMerchant] = useState<string>(() => transaction?.merchant || '');
  const [category, setCategory] = useState<string>(() => transaction?.category || 'Misc');
  const [paymentMode, setPaymentMode] = useState<string>(() => transaction?.payment_mode || 'UPI');
  const [bankName, setBankName] = useState<string>(() => transaction?.bank_name || '');
  const [maskedAccount, setMaskedAccount] = useState<string>(() => transaction?.masked_account || '');
  const [date, setDate] = useState<string>(() => transaction?.date || '');
  const [description, setDescription] = useState<string>(() => transaction?.description || '');
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  if (!isOpen || !transaction) return null;

  const isLegacyCategory = Boolean(category && !categories.includes(category));
  const categoryChanged = category !== (transaction.category || 'Misc');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const parsedAmount = parseFloat(amount);
    if (!amount || Number.isNaN(parsedAmount) || parsedAmount <= 0) {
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
        ...(categoryChanged || !isLegacyCategory ? { category } : {}),
        payment_mode: paymentMode,
        bank_name: bankName.trim() || '',
        masked_account: maskedAccount.trim() || '',
        date: date || undefined,
        description: description.trim() || undefined,
      });
      showToast('Transaction updated successfully.', 'success');
      onUpdated();
      onClose();
    } catch (err) {
      setError(friendlyErrorMessage(err, 'Failed to update transaction.'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="Edit Transaction"
      subtitle={`Reference ID: ${transaction.txn_id}`}
      maxWidthClass="max-w-md"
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
          leftAddon={<span className="font-bold text-sm">{currency}</span>}
          className="font-bold tabular-nums"
        />

        <Input
          label="Merchant / Payee"
          type="text"
          required
          value={merchant}
          onChange={(e) => setMerchant(e.target.value)}
        />

        <div className="grid grid-cols-2 gap-3">
          <Select
            label="Category"
            value={category}
            onChange={(e) => setCategory(e.target.value)}
          >
            {isLegacyCategory && (
              <option value={category} disabled>
                {category} (Legacy)
              </option>
            )}
            {categories.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </Select>

          <Select
            label="Payment Mode"
            value={paymentMode}
            onChange={(e) => setPaymentMode(e.target.value)}
          >
            {PAYMENT_MODES.map((pm) => (
              <option key={pm} value={pm}>
                {pm}
              </option>
            ))}
          </Select>
        </div>

        <div className="grid grid-cols-2 gap-3">
          <Input
            label="Bank / Issuer"
            type="text"
            value={bankName}
            onChange={(e) => setBankName(e.target.value)}
            placeholder="e.g. HDFC Bank"
          />
          <Input
            label="Card / Account Last 4"
            type="text"
            value={maskedAccount}
            onChange={(e) => setMaskedAccount(e.target.value)}
            placeholder="e.g. XX4725"
          />
        </div>

        <Input
          label="Date"
          type="date"
          value={date}
          onChange={(e) => setDate(e.target.value)}
        />

        <Input
          label="Note / Description"
          type="text"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="Optional note or context"
        />

        <div className="pt-3 border-t border-border flex justify-end gap-2.5">
          <Button variant="outline" size="md" onClick={onClose} disabled={loading}>
            Cancel
          </Button>
          <Button
            type="submit"
            variant="primary"
            size="md"
            loading={loading}
            icon={<Check className="w-4 h-4" />}
          >
            Update Expense
          </Button>
        </div>
      </form>
    </Modal>
  );
};
