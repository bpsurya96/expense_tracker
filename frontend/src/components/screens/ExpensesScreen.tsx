import React, { useState, useEffect } from 'react';
import { Search, Filter, Receipt, ShoppingBag, Trash2, Edit3, Plus } from 'lucide-react';
import { api } from '../../lib/api';
import { TransactionItem } from '../../types';

interface ExpensesScreenProps {
  onOpenAddModal: () => void;
  onOpenEditModal: (txn: TransactionItem) => void;
  onInspectReceipt: (txnId: string) => void;
}

export const ExpensesScreen: React.FC<ExpensesScreenProps> = ({ onOpenAddModal, onOpenEditModal, onInspectReceipt }) => {
  const [transactions, setTransactions] = useState<TransactionItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [search, setSearch] = useState<string>('');
  const [selectedCategory, setSelectedCategory] = useState<string>('All Categories');
  const [page, setPage] = useState<number>(1);
  const [total, setTotal] = useState<number>(0);

  const loadData = async () => {
    try {
      setLoading(true);
      const res = await api.getTransactions({
        page,
        page_size: 50,
        search: search.trim() || undefined,
        category: selectedCategory !== 'All Categories' ? selectedCategory : undefined,
      });
      setTransactions(res.items);
      setTotal(res.total);
    } catch (err) {
      console.error('Failed to load transactions:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [page, selectedCategory]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    loadData();
  };

  const handleDelete = async (txnId: string) => {
    if (confirm('Are you sure you want to delete this transaction record?')) {
      try {
        await api.deleteTransaction(txnId);
        loadData();
      } catch (err: any) {
        alert(err.message || 'Failed to delete transaction');
      }
    }
  };

  // Group transactions by date
  const groupedByDate: { [dateStr: string]: TransactionItem[] } = {};
  transactions.forEach((txn) => {
    const key = txn.date || 'Unspecified Date';
    if (!groupedByDate[key]) groupedByDate[key] = [];
    groupedByDate[key].push(txn);
  });

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* 1. Header Toolbar */}
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 bg-surface p-4 rounded-2xl border border-border shadow-card">
        <div>
          <h3 className="text-lg font-bold text-text-main">Expenses Ledger</h3>
          <p className="text-xs text-text-muted">Total {total} approved transactions recorded</p>
        </div>

        <button
          onClick={onOpenAddModal}
          className="flex items-center gap-1.5 bg-terracotta-500 hover:bg-terracotta-600 text-white px-4 py-2 rounded-xl text-xs font-bold shadow-card transition-all"
        >
          <Plus className="w-4 h-4" />
          <span>Add Expense</span>
        </button>
      </div>

      {/* 2. Search & Category Filters */}
      <div className="flex flex-col sm:flex-row gap-3">
        <form onSubmit={handleSearchSubmit} className="flex-1 relative">
          <Search className="w-4 h-4 text-text-soft absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by merchant, note, or item name (e.g. Milk, Zepto)..."
            className="w-full pl-9 pr-20 py-2.5 rounded-xl border border-border bg-surface text-xs font-medium text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500 shadow-card"
          />
          <button
            type="submit"
            className="absolute right-2 top-1/2 -translate-y-1/2 px-3 py-1 rounded-lg bg-cream-200 hover:bg-cream-300 text-xs font-bold text-text-main transition-colors"
          >
            Search
          </button>
        </form>

        <div className="flex items-center gap-2">
          <Filter className="w-4 h-4 text-text-soft hidden sm:block" />
          <select
            value={selectedCategory}
            onChange={(e) => {
              setSelectedCategory(e.target.value);
              setPage(1);
            }}
            className="bg-surface border border-border px-3.5 py-2.5 rounded-xl text-xs font-bold text-text-main cursor-pointer shadow-card focus:outline-none focus:ring-2 focus:ring-terracotta-500/20"
          >
            <option value="All Categories">All Categories</option>
            <option value="Groceries">Groceries</option>
            <option value="Food">Food & Dining</option>
            <option value="Travel">Travel & Fuel</option>
            <option value="Utilities">Utilities</option>
            <option value="Shopping">Shopping</option>
            <option value="Health">Health</option>
            <option value="Bills & Subscriptions">Bills & Subscriptions</option>
            <option value="Misc">Misc</option>
          </select>
        </div>
      </div>

      {/* 3. Date-Grouped Transaction Ledger */}
      {loading ? (
        <div className="p-12 text-center text-xs text-text-muted">Loading transactions...</div>
      ) : transactions.length > 0 ? (
        <div className="space-y-6">
          {Object.entries(groupedByDate).map(([dateStr, items]) => {
            const dayTotal = items.reduce((sum, item) => sum + item.amount, 0);
            return (
              <div key={dateStr} className="space-y-2">
                {/* Date Header Pill */}
                <div className="flex justify-between items-center px-2 text-xs font-bold text-text-muted">
                  <span>📅 {dateStr}</span>
                  <span>Day Total: ₹{dayTotal.toFixed(2)}</span>
                </div>

                <div className="bg-surface border border-border rounded-2xl shadow-card overflow-hidden divide-y divide-border">
                  {items.map((txn) => (
                    <div
                      key={txn.txn_id}
                      className="p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 hover:bg-cream-50/60 transition-colors"
                    >
                      <div className="flex items-center gap-3">
                        <div className="w-10 h-10 rounded-xl bg-cream-200/80 flex items-center justify-center text-text-main font-bold shrink-0">
                          {txn.category === 'Groceries' ? '🛒' : txn.category === 'Food' ? '🍽️' : '💳'}
                        </div>
                        <div>
                          <div className="flex items-center gap-2">
                            <h4 className="font-bold text-text-main text-sm">{txn.merchant}</h4>
                            <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-cream-200 text-text-muted">
                              {txn.category}
                            </span>
                            <span className="text-[10px] font-bold text-text-soft">{txn.payment_mode}</span>
                          </div>
                          {txn.description && (
                            <p className="text-xs text-text-muted mt-0.5">{txn.description}</p>
                          )}
                        </div>
                      </div>

                      <div className="flex items-center justify-between sm:justify-end gap-3 w-full sm:w-auto mt-2 sm:mt-0 pt-2 sm:pt-0 border-t sm:border-0 border-border-subtle">
                        <span className="font-extrabold text-text-main text-base">₹{txn.amount.toFixed(2)}</span>

                        <div className="flex items-center gap-1.5">
                          {txn.has_receipt && (
                            <button
                              onClick={() => onInspectReceipt(txn.txn_id)}
                              className="p-1.5 rounded-lg bg-cream-100 hover:bg-terracotta-100 text-terracotta-600 transition-colors"
                              title="Inspect Receipt and Line Items"
                            >
                              <ShoppingBag className="w-4 h-4" />
                            </button>
                          )}
                          <button
                            onClick={() => onOpenEditModal(txn)}
                            className="p-1.5 rounded-lg text-text-soft hover:bg-cream-200 hover:text-text-main transition-colors"
                            title="Edit Transaction"
                          >
                            <Edit3 className="w-4 h-4" />
                          </button>
                          <button
                            onClick={() => handleDelete(txn.txn_id)}
                            className="p-1.5 rounded-lg text-text-soft hover:bg-crimson-50 hover:text-crimson-600 transition-colors"
                            title="Delete Transaction"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="p-12 text-center bg-surface border border-dashed border-border rounded-2xl">
          <Receipt className="w-8 h-8 text-text-soft mx-auto mb-2" />
          <h4 className="font-bold text-text-main text-sm">No expenses found</h4>
          <p className="text-xs text-text-muted mt-1">Try modifying your search or add a new transaction.</p>
        </div>
      )}
    </div>
  );
};
