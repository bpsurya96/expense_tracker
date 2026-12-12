import React, { useState, useEffect, useCallback } from 'react';
import {
  Search,
  Receipt,
  FileText,
  Trash2,
  Edit3,
  Plus,
  ChevronLeft,
  ChevronRight,
  X,
} from 'lucide-react';
import { api } from '../../lib/api';
import { DEFAULT_CATEGORIES } from '../../lib/categories';
import { formatCurrency, formatDate, friendlyErrorMessage } from '../../lib/format';
import { TransactionItem } from '../../types';
import {
  Card,
  Badge,
  Button,
  EmptyState,
  ConfirmDialog,
  LoadingSkeleton,
  useToast,
} from '../ui';

interface ExpensesScreenProps {
  currency: string;
  categories?: string[];
  currentMonth: string;
  refreshTrigger: number;
  onOpenAddModal: () => void;
  onOpenReceiptModal: () => void;
  onOpenEditModal: (txn: TransactionItem) => void;
  onInspectReceipt: (txnId: string) => void;
  onMutated: () => void;
}

export const ExpensesScreen: React.FC<ExpensesScreenProps> = ({
  currency,
  categories = DEFAULT_CATEGORIES,
  currentMonth,
  refreshTrigger,
  onOpenAddModal,
  onOpenReceiptModal,
  onOpenEditModal,
  onInspectReceipt,
  onMutated,
}) => {
  const categoryOptions = ['All Categories', ...categories];
  const { showToast } = useToast();
  const [transactions, setTransactions] = useState<TransactionItem[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [searchInput, setSearchInput] = useState<string>('');
  const [appliedSearch, setAppliedSearch] = useState<string>('');
  const [selectedCategory, setSelectedCategory] = useState<string>('All Categories');
  const [selectedStatus, setSelectedStatus] = useState<string>('APPROVED');
  const [selectedMode, setSelectedMode] = useState<string>('All Modes');
  const [selectedAccount, setSelectedAccount] = useState<string>('All Accounts');
  const [accountOptions, setAccountOptions] = useState<{ account_key: string; label: string; payment_mode: string }[]>([]);
  const [scopeMonth, setScopeMonth] = useState<boolean>(false);
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');
  const [page, setPage] = useState<number>(1);
  const [total, setTotal] = useState<number>(0);
  const [totalAmount, setTotalAmount] = useState<number>(0);
  const [totalPages, setTotalPages] = useState<number>(1);

  const [deleteTarget, setDeleteTarget] = useState<TransactionItem | null>(null);
  const [deleting, setDeleting] = useState<boolean>(false);

  const loadData = useCallback(async () => {
    try {
      setLoading(true);
      const res = await api.getTransactions({
        page,
        page_size: 25,
        status: selectedStatus,
        category: selectedCategory !== 'All Categories' ? selectedCategory : undefined,
        month: scopeMonth ? currentMonth : undefined,
        search: appliedSearch.trim() || undefined,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
        payment_mode: selectedMode !== 'All Modes' ? selectedMode : undefined,
        account: selectedAccount !== 'All Accounts' ? selectedAccount : undefined,
      });
      setTransactions(res.items);
      setTotal(res.total);
      setTotalAmount(res.total_amount ?? 0);
      setTotalPages(res.total_pages || 1);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load expenses.'), 'danger');
    } finally {
      setLoading(false);
    }
  }, [
    page,
    selectedStatus,
    selectedCategory,
    scopeMonth,
    currentMonth,
    appliedSearch,
    startDate,
    endDate,
    selectedMode,
    selectedAccount,
    showToast,
  ]);

  useEffect(() => {
    void loadData();
  }, [loadData, refreshTrigger]);

  useEffect(() => {
    void api
      .getPaymentAnalytics({ status: selectedStatus === 'PENDING' ? 'PENDING' : 'APPROVED' })
      .then((res) => setAccountOptions(res?.filter_options?.accounts || []))
      .catch(() => {});
  }, [refreshTrigger, selectedStatus]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    setAppliedSearch(searchInput.trim());
  };

  const handleClearFilters = () => {
    setSearchInput('');
    setAppliedSearch('');
    setSelectedCategory('All Categories');
    setSelectedStatus('APPROVED');
    setSelectedMode('All Modes');
    setSelectedAccount('All Accounts');
    setScopeMonth(false);
    setStartDate('');
    setEndDate('');
    setPage(1);
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    try {
      setDeleting(true);
      await api.deleteTransaction(deleteTarget.txn_id);
      showToast(`Deleted "${deleteTarget.merchant}" from ledger.`, 'success');
      setDeleteTarget(null);
      onMutated();
      void loadData();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Could not delete transaction.'), 'danger');
    } finally {
      setDeleting(false);
    }
  };

  const groupedByDate: Record<string, TransactionItem[]> = {};
  transactions.forEach((txn) => {
    const key = txn.date || 'Unspecified Date';
    if (!groupedByDate[key]) groupedByDate[key] = [];
    groupedByDate[key].push(txn);
  });

  const hasActiveFilters =
    Boolean(appliedSearch) ||
    selectedCategory !== 'All Categories' ||
    selectedStatus !== 'APPROVED' ||
    selectedMode !== 'All Modes' ||
    selectedAccount !== 'All Accounts' ||
    scopeMonth ||
    Boolean(startDate) ||
    Boolean(endDate);

  const getStatusBadge = (st: string) => {
    if (st === 'APPROVED') return <Badge tone="success">Approved</Badge>;
    if (st === 'IGNORED') return <Badge tone="neutral">Ignored</Badge>;
    if (st === 'PENDING_APPROVAL') return <Badge tone="warning">Pending Review</Badge>;
    return <Badge tone="warning">{st}</Badge>;
  };

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-5 max-w-7xl mx-auto">
      {/* 1. Ledger Summary Header */}
      <Card padding="sm">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
          <div className="flex flex-wrap items-center gap-4">
            <div>
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate block">
                Matching Records
              </span>
              <span className="text-lg font-bold text-ink tabular-nums">{total}</span>
            </div>
            <div className="h-8 w-px bg-border hidden sm:block" />
            <div>
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate block">
                {selectedStatus === 'ALL'
                  ? 'Approved Spend Total'
                  : selectedStatus === 'IGNORED'
                  ? 'Ignored Total'
                  : 'Total Amount'}
              </span>
              <span className="text-lg font-bold text-ink tabular-nums">
                {formatCurrency(totalAmount, currency)}
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              icon={<Receipt className="w-4 h-4" />}
              onClick={onOpenReceiptModal}
            >
              Add / Link Receipt
            </Button>
            <Button
              variant="primary"
              size="sm"
              icon={<Plus className="w-4 h-4" />}
              onClick={onOpenAddModal}
            >
              Add Expense
            </Button>
          </div>
        </div>
      </Card>

      {/* 2. Search & Filter Bar */}
      <Card padding="sm" className="space-y-3">
        <form onSubmit={handleSearchSubmit} className="flex flex-col sm:flex-row gap-2.5">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-slate absolute left-3.5 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search merchant, category, note, or receipt items (e.g. Milk, Zepto)..."
              className="w-full pl-10 pr-24 py-2.5 rounded-xl border border-border bg-surface text-xs sm:text-sm text-ink placeholder:text-muted focus:outline-none focus:ring-2 focus:ring-accent/20 focus:border-accent"
            />
            {searchInput && (
              <button
                type="button"
                onClick={() => {
                  setSearchInput('');
                  setAppliedSearch('');
                  setPage(1);
                }}
                aria-label="Clear search"
                className="absolute right-20 top-1/2 -translate-y-1/2 p-1 text-slate hover:text-ink"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
            <button
              type="submit"
              className="absolute right-1.5 top-1/2 -translate-y-1/2 px-3 py-1.5 rounded-lg bg-brand text-white text-xs font-semibold hover:bg-brand-hover transition-colors"
            >
              Search
            </button>
          </div>
        </form>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
          <select
            aria-label="Filter by status"
            value={selectedStatus}
            onChange={(e) => {
              setSelectedStatus(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink"
          >
            <option value="APPROVED">Approved Expenses</option>
            <option value="PENDING">Pending Review</option>
            <option value="IGNORED">Ignored / Transfers</option>
            <option value="ALL">All Statuses</option>
          </select>

          <select
            aria-label="Filter by category"
            value={selectedCategory}
            onChange={(e) => {
              setSelectedCategory(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink"
          >
            {categoryOptions.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by payment mode"
            value={selectedMode}
            onChange={(e) => {
              setSelectedMode(e.target.value);
              setSelectedAccount('All Accounts');
              setPage(1);
            }}
            className="rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink"
          >
            <option value="All Modes">All Modes (Card / UPI)</option>
            <option value="Card">Card</option>
            <option value="UPI">UPI</option>
            <option value="NetBanking">NetBanking</option>
            <option value="Cash">Cash</option>
          </select>

          <select
            aria-label="Filter by card or account"
            value={selectedAccount}
            onChange={(e) => {
              setSelectedAccount(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink"
          >
            <option value="All Accounts">All Cards & Accounts</option>
            {accountOptions
              .filter((a) => selectedMode === 'All Modes' || a.payment_mode === selectedMode)
              .map((a) => (
                <option key={a.account_key} value={a.account_key}>
                  {a.label}
                </option>
              ))}
          </select>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <select
            aria-label="Month scope"
            value={scopeMonth ? 'month' : 'all'}
            onChange={(e) => {
              setScopeMonth(e.target.value === 'month');
              setPage(1);
            }}
            className="rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink"
          >
            <option value="all">All Months</option>
            <option value="month">Selected Month ({currentMonth})</option>
          </select>

          <input
            type="date"
            aria-label="Start date"
            value={startDate}
            onChange={(e) => {
              setStartDate(e.target.value);
              setPage(1);
            }}
            className="rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink"
          />

          <div className="flex gap-2">
            <input
              type="date"
              aria-label="End date"
              value={endDate}
              onChange={(e) => {
                setEndDate(e.target.value);
                setPage(1);
              }}
              className="flex-1 rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink min-w-0"
            />
            {hasActiveFilters && (
              <Button variant="ghost" size="sm" onClick={handleClearFilters}>
                Reset
              </Button>
            )}
          </div>
        </div>
      </Card>

      {/* 3. Date-Grouped Ledger */}
      {loading ? (
        <div className="space-y-4">
          <LoadingSkeleton className="h-28" />
          <LoadingSkeleton className="h-28" />
        </div>
      ) : transactions.length > 0 ? (
        <div className="space-y-5">
          {Object.entries(groupedByDate).map(([dateStr, items]) => {
            const approvedDayTotal = items
              .filter((t) => t.status === 'APPROVED' && t.is_spend)
              .reduce((sum, item) => sum + item.amount, 0);

            return (
              <div key={dateStr} className="space-y-2">
                <div className="flex justify-between items-center px-1 text-xs font-semibold text-slate">
                  <span>{formatDate(dateStr)}</span>
                  <span className="tabular-nums">
                    Approved Day Total: {formatCurrency(approvedDayTotal, currency)}
                  </span>
                </div>

                <Card padding="none" className="overflow-hidden divide-y divide-border-subtle">
                  {items.map((txn) => (
                    <div
                      key={txn.txn_id}
                      className="p-4 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 hover:bg-surface-muted/60 transition-colors"
                    >
                      <div className="flex items-start gap-3 min-w-0">
                        <div className="w-10 h-10 rounded-xl bg-brand-subtle text-brand flex items-center justify-center shrink-0">
                          <Receipt className="w-4 h-4" />
                        </div>
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <h4 className="font-bold text-ink text-sm truncate">{txn.merchant}</h4>
                            <Badge tone="brand">{txn.category}</Badge>
                            <Badge tone={txn.payment_mode === 'Card' ? 'teal' : 'neutral'}>
                              {txn.account_label || txn.payment_mode}
                            </Badge>
                            {Number(txn.receipt_discount_total || 0) > 0 && (
                              <Badge tone="success">
                                Saved {formatCurrency(Number(txn.receipt_discount_total), currency)}
                              </Badge>
                            )}
                            {Number(txn.receipt_fees_total || 0) > 0 && (
                              <Badge tone="neutral">
                                Tax/Fees {formatCurrency(Number(txn.receipt_fees_total), currency)}
                              </Badge>
                            )}
                            {selectedStatus !== 'APPROVED' && getStatusBadge(txn.status)}
                          </div>
                          {txn.description && (
                            <p className="text-xs text-slate mt-1 line-clamp-2">{txn.description}</p>
                          )}
                        </div>
                      </div>

                      <div className="flex items-center justify-between sm:justify-end gap-3 w-full sm:w-auto pt-2 sm:pt-0 border-t sm:border-0 border-border-subtle shrink-0">
                        <span className="font-bold text-ink text-base tabular-nums">
                          {formatCurrency(txn.amount, currency)}
                        </span>

                        <div className="flex items-center gap-1">
                          {txn.has_receipt && (
                            <button
                              type="button"
                              onClick={() => onInspectReceipt(txn.txn_id)}
                              className="p-2 rounded-lg bg-accent-subtle text-accent hover:opacity-85 transition-opacity"
                              title="View Receipt and Line Items"
                              aria-label={`View receipt for ${txn.merchant}`}
                            >
                              <FileText className="w-4 h-4" />
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => onOpenEditModal(txn)}
                            className="p-2 rounded-lg text-slate hover:bg-surface-muted hover:text-ink transition-colors"
                            title="Edit Transaction"
                            aria-label={`Edit ${txn.merchant}`}
                          >
                            <Edit3 className="w-4 h-4" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setDeleteTarget(txn)}
                            className="p-2 rounded-lg text-slate hover:bg-danger-bg hover:text-danger transition-colors"
                            title="Delete Transaction"
                            aria-label={`Delete ${txn.merchant}`}
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </div>
                    </div>
                  ))}
                </Card>
              </div>
            );
          })}

          {/* Pagination */}
          <div className="flex flex-col sm:flex-row items-center justify-between gap-3 pt-2">
            <p className="text-xs text-slate">
              Showing page <span className="font-semibold text-ink">{page}</span> of{' '}
              <span className="font-semibold text-ink">{totalPages}</span> ({total} total records)
            </p>
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                icon={<ChevronLeft className="w-4 h-4" />}
              >
                Previous
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={page >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              >
                Next <ChevronRight className="w-4 h-4 inline" />
              </Button>
            </div>
          </div>
        </div>
      ) : (
        <EmptyState
          icon={<Receipt className="w-6 h-6" />}
          title="No matching expenses"
          description="Try clearing your search or status filters, or add a new manual expense."
          action={
            hasActiveFilters ? (
              <Button variant="outline" size="sm" onClick={handleClearFilters}>
                Clear Filters
              </Button>
            ) : (
              <Button variant="primary" size="sm" onClick={onOpenAddModal}>
                Add Expense
              </Button>
            )
          }
        />
      )}

      <ConfirmDialog
        isOpen={Boolean(deleteTarget)}
        title="Delete Transaction"
        description={
          deleteTarget
            ? `Are you sure you want to permanently remove "${deleteTarget.merchant}" (${formatCurrency(
                deleteTarget.amount,
                currency
              )}) from your ledger?`
            : ''
        }
        confirmLabel="Delete Expense"
        destructive
        loading={deleting}
        onConfirm={handleConfirmDelete}
        onCancel={() => setDeleteTarget(null)}
      />
    </div>
  );
};
