import React from 'react';
import { Plus, Calendar, Bell } from 'lucide-react';

interface HeaderProps {
  selectedMonth: string;
  onSelectMonth: (month: string) => void;
  availableMonths: string[];
  onOpenAddModal: () => void;
  pendingCount: number;
  onGoToInbox: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  selectedMonth,
  onSelectMonth,
  availableMonths,
  onOpenAddModal,
  pendingCount,
  onGoToInbox,
}) => {
  return (
    <header className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 bg-surface px-6 py-4 border-b border-border shadow-card sticky top-0 z-10">
      <div>
        <h2 className="text-xl font-bold text-text-main tracking-tight">Overview</h2>
        <p className="text-xs text-text-muted mt-0.5">Welcome back • Track your daily expenses with confidence</p>
      </div>

      <div className="flex items-center gap-3 w-full sm:w-auto justify-between sm:justify-end">
        {/* Month Selector */}
        <div className="flex items-center gap-2 bg-cream-100 border border-border px-3 py-1.5 rounded-xl text-xs font-semibold text-text-main">
          <Calendar className="w-3.5 h-3.5 text-text-muted" />
          <select
            value={selectedMonth}
            onChange={(e) => onSelectMonth(e.target.value)}
            className="bg-transparent border-none outline-none cursor-pointer text-text-main font-semibold pr-1"
          >
            {availableMonths.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </div>

        {/* Notifications / Pending Badge */}
        {pendingCount > 0 && (
          <button
            onClick={onGoToInbox}
            className="flex items-center gap-1.5 bg-amber-50 text-amber-600 border border-amber-200 px-3 py-1.5 rounded-xl text-xs font-semibold hover:bg-amber-100 transition-colors"
          >
            <Bell className="w-3.5 h-3.5 animate-bounce" />
            <span>{pendingCount} Pending</span>
          </button>
        )}

        {/* Quick Add Expense Button */}
        <button
          onClick={onOpenAddModal}
          className="flex items-center gap-1.5 bg-terracotta-500 hover:bg-terracotta-600 text-white px-3.5 py-1.5 rounded-xl text-xs font-bold shadow-card transition-all"
        >
          <Plus className="w-4 h-4" />
          <span>Add Expense</span>
        </button>
      </div>
    </header>
  );
};
