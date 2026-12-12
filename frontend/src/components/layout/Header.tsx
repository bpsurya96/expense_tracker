import React from 'react';
import { Plus, Calendar, Bell } from 'lucide-react';
import { Button } from '../ui';
import { formatMonthLabel } from '../../lib/format';

interface HeaderProps {
  currentTab: string;
  selectedMonth: string;
  onSelectMonth: (month: string) => void;
  availableMonths: string[];
  onOpenAddModal: () => void;
  pendingCount: number;
  onGoToInbox: () => void;
}

const TAB_META: Record<string, { title: string; subtitle: string }> = {
  dashboard: {
    title: 'Financial Overview',
    subtitle: 'Your monthly spending, budget pacing, and recent activity at a glance',
  },
  expenses: {
    title: 'Expenses Ledger',
    subtitle: 'Search, filter, and manage your approved personal expenses',
  },
  inbox: {
    title: 'Inbox & Approvals',
    subtitle: 'Review bank alerts and receipts before adding them to your ledger',
  },
  budgets: {
    title: 'Overall Monthly Budget',
    subtitle: 'Set your monthly spending cap, track remaining balance, and compare historical months',
  },
  categories: {
    title: 'Expense Categories',
    subtitle: 'Manage active categories, track category usage, rename custom labels, and safely reassign records',
  },
  products: {
    title: 'Products & Item Analytics',
    subtitle: 'Track individual products, item categories, price trends, and merchant comparisons',
  },
  cards: {
    title: 'Cards, UPI & Savings',
    subtitle: 'Track spending, GST, fees, and discount savings across each credit/debit card and UPI account',
  },
  reports: {
    title: 'Reports & Exports',
    subtitle: 'Category summaries, monthly comparisons, and CSV downloads',
  },
  assistant: {
    title: 'AI Finance Assistant',
    subtitle: 'Ask questions in plain language grounded in your local database',
  },
  backup: {
    title: 'Data Protection & Backups',
    subtitle: 'Verify database integrity, local snapshots, receipt archives, and cloud sync',
  },
  database: {
    title: 'SQL Studio',
    subtitle: 'Inspect database tables and run custom SQLite queries',
  },
  settings: {
    title: 'Settings & Integrations',
    subtitle: 'Manage display preferences, AI model defaults, and connected relays',
  },
};

export const Header: React.FC<HeaderProps> = ({
  currentTab,
  selectedMonth,
  onSelectMonth,
  availableMonths,
  onOpenAddModal,
  pendingCount,
  onGoToInbox,
}) => {
  const meta = TAB_META[currentTab] || TAB_META.dashboard;
  const monthOptions = availableMonths.includes(selectedMonth)
    ? availableMonths
    : [selectedMonth, ...availableMonths];

  return (
    <header className="bg-surface border-b border-border px-4 sm:px-6 lg:px-8 py-3.5 sticky top-0 z-20">
      <div className="max-w-7xl mx-auto flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
        <div className="w-full sm:w-auto min-w-0">
          <div className="flex items-center gap-2.5 min-w-0">
            <div className="md:hidden w-7 h-7 rounded-lg bg-brand text-white flex items-center justify-center text-xs font-bold shrink-0">
              ₹
            </div>
            <h2 className="text-lg sm:text-xl font-bold text-ink tracking-tight truncate">
              {meta.title}
            </h2>
          </div>
          <p className="text-xs text-slate mt-0.5 truncate">{meta.subtitle}</p>
        </div>

        <div className="flex items-center gap-2.5 w-full sm:w-auto justify-between sm:justify-end flex-wrap">
          {/* Month Selector */}
          <label className="flex items-center gap-2 bg-surface-muted border border-border px-3 py-1.5 rounded-xl text-xs font-semibold text-ink hover:border-slate/40 transition-colors">
            <Calendar className="w-3.5 h-3.5 text-slate shrink-0" />
            <span className="sr-only">Select month</span>
            <select
              value={selectedMonth}
              onChange={(e) => onSelectMonth(e.target.value)}
              className="bg-transparent border-none outline-none cursor-pointer text-ink font-semibold pr-1"
            >
              {monthOptions.map((m) => (
                <option key={m} value={m}>
                  {formatMonthLabel(m) || m}
                </option>
              ))}
            </select>
          </label>

          {/* Pending Approvals Pill */}
          {pendingCount > 0 && (
            <button
              type="button"
              onClick={onGoToInbox}
              className="inline-flex items-center gap-1.5 bg-warning-bg text-warning border border-warning-border px-3 py-1.5 rounded-xl text-xs font-semibold hover:opacity-90 transition-opacity"
            >
              <Bell className="w-3.5 h-3.5" />
              <span className="tabular-nums">{pendingCount} Pending</span>
            </button>
          )}

          {/* Quick Add Expense */}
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
    </header>
  );
};
