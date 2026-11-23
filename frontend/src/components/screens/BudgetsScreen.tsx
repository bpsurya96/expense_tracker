import React, { useState, useEffect } from 'react';
import { Wallet, Plus, AlertTriangle, CheckCircle, TrendingUp, X } from 'lucide-react';
import { api } from '../../lib/api';
import { BudgetOverview, CategoryBudget } from '../../types';

interface BudgetsScreenProps {
  currentMonth: string;
}

export const BudgetsScreen: React.FC<BudgetsScreenProps> = ({ currentMonth }) => {
  const [overview, setOverview] = useState<BudgetOverview | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [isModalOpen, setIsModalOpen] = useState<boolean>(false);
  const [targetCategory, setTargetCategory] = useState<string>('Groceries');
  const [limitInput, setLimitInput] = useState<string>('10000');

  const loadBudgets = async () => {
    try {
      setLoading(true);
      const res = await api.getBudgets(currentMonth);
      setOverview(res);
    } catch (err) {
      console.error('Failed to load budgets:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadBudgets();
  }, [currentMonth]);

  const handleSaveBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!limitInput || parseFloat(limitInput) < 0) return;

    try {
      await api.setBudget(currentMonth, targetCategory, parseFloat(limitInput));
      setIsModalOpen(false);
      loadBudgets();
    } catch (err: any) {
      alert(err.message || 'Failed to update budget limit');
    }
  };

  const openEdit = (cat: string, currentLimit: number) => {
    setTargetCategory(cat);
    setLimitInput(String(currentLimit || 10000));
    setIsModalOpen(true);
  };

  if (loading && !overview) {
    return <div className="p-12 text-center text-xs text-text-muted">Loading monthly budget overview...</div>;
  }

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* 1. Top Pacing Overview Header */}
      <div className="bg-surface p-6 rounded-2xl border border-border shadow-card flex flex-col lg:flex-row justify-between items-start lg:items-center gap-6">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-xl font-bold text-text-main">Budget Management</h3>
            <span className="text-xs font-bold text-terracotta-600 bg-terracotta-50 px-2.5 py-0.5 rounded-full border border-terracotta-200">
              {overview?.month_key}
            </span>
          </div>
          <p className="text-xs text-text-muted mt-1">
            Track category spending limits and monitor days elapsed vs budget utilization.
          </p>
        </div>

        {/* Pacing Stats */}
        <div className="flex flex-wrap items-center gap-6 text-xs font-medium">
          <div>
            <span className="text-text-soft block text-[11px]">Total Budget</span>
            <span className="text-base font-extrabold text-text-main">₹{overview?.total_budget.toFixed(2)}</span>
          </div>
          <div className="border-l border-border pl-6">
            <span className="text-text-soft block text-[11px]">Total Spent</span>
            <span className="text-base font-extrabold text-text-main">₹{overview?.total_spent.toFixed(2)}</span>
          </div>
          <div className="border-l border-border pl-6">
            <span className="text-text-soft block text-[11px]">Remaining</span>
            <span className="text-base font-extrabold text-sage-600">₹{overview?.remaining.toFixed(2)}</span>
          </div>
          <button
            onClick={() => {
              setTargetCategory('Groceries');
              setLimitInput('10000');
              setIsModalOpen(true);
            }}
            className="flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-bold bg-terracotta-500 hover:bg-terracotta-600 text-white shadow-card transition-colors"
          >
            <Plus className="w-4 h-4" />
            <span>Set Limit</span>
          </button>
        </div>
      </div>

      {/* 2. Month Elapsed vs Utilization Progress */}
      <div className="bg-surface p-6 rounded-2xl border border-border shadow-card space-y-3">
        <div className="flex justify-between items-center text-xs font-bold">
          <span className="text-text-main">
            Monthly Pacing: Day {overview?.days_elapsed} of 30 ({overview?.month_progress_pct}% of month passed)
          </span>
          <span className={`px-2.5 py-0.5 rounded-full ${
            overview?.pace_status === 'On Track' ? 'bg-sage-50 text-sage-600' : 'bg-amber-50 text-amber-600'
          }`}>
            {overview?.pace_status}
          </span>
        </div>

        <div className="w-full bg-cream-200 h-3 rounded-full overflow-hidden flex">
          <div
            className={`h-full rounded-full transition-all ${
              (overview?.overall_utilization_pct || 0) > 100
                ? 'bg-crimson-500'
                : (overview?.overall_utilization_pct || 0) > 80
                ? 'bg-amber-500'
                : 'bg-sage-500'
            }`}
            style={{ width: `${Math.min(overview?.overall_utilization_pct || 0, 100)}%` }}
          />
        </div>

        <div className="flex justify-between text-[11px] text-text-muted">
          <span>{overview?.overall_utilization_pct.toFixed(1)}% of total budget utilized</span>
          <span>{overview?.days_remaining} days remaining</span>
        </div>
      </div>

      {/* 3. Category Budget Cards Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {overview?.categories.map((cat) => (
          <div
            key={cat.category}
            className="bg-surface p-5 rounded-2xl border border-border shadow-card flex flex-col justify-between space-y-4 hover:border-terracotta-200 transition-colors"
          >
            <div>
              <div className="flex justify-between items-start mb-2">
                <div>
                  <h4 className="font-bold text-text-main text-base">{cat.category}</h4>
                  <span className={`text-[10px] font-bold px-2 py-0.5 rounded-full mt-0.5 inline-block ${
                    cat.color === 'crimson'
                      ? 'bg-crimson-50 text-crimson-600'
                      : cat.color === 'amber'
                      ? 'bg-amber-50 text-amber-600'
                      : 'bg-sage-50 text-sage-600'
                  }`}>
                    {cat.status}
                  </span>
                </div>
                <div className="text-right">
                  <span className="font-extrabold text-text-main text-base">₹{cat.spent.toFixed(2)}</span>
                  <span className="block text-[11px] text-text-muted">of ₹{cat.limit.toFixed(2)} limit</span>
                </div>
              </div>

              {/* Progress Bar */}
              <div className="w-full bg-cream-200 h-2.5 rounded-full overflow-hidden mt-3">
                <div
                  className={`h-full rounded-full transition-all ${
                    cat.color === 'crimson'
                      ? 'bg-crimson-500'
                      : cat.color === 'amber'
                      ? 'bg-amber-500'
                      : 'bg-sage-500'
                  }`}
                  style={{ width: `${cat.utilization_pct}%` }}
                />
              </div>

              <div className="flex justify-between text-[11px] text-text-muted mt-1.5 font-medium">
                <span>{cat.exact_utilization.toFixed(1)}% utilized</span>
                <span>₹{cat.remaining.toFixed(2)} left</span>
              </div>
            </div>

            <button
              onClick={() => openEdit(cat.category, cat.limit)}
              className="w-full py-2 rounded-xl text-xs font-bold text-text-muted hover:text-text-main bg-cream-100 hover:bg-cream-200 transition-colors"
            >
              Adjust Limit
            </button>
          </div>
        ))}
      </div>

      {/* 4. Edit Limit Modal */}
      {isModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-sm animate-in fade-in">
          <div className="bg-surface w-full max-w-sm rounded-2xl border border-border shadow-2xl p-6 relative">
            <button
              onClick={() => setIsModalOpen(false)}
              className="absolute top-4 right-4 text-text-soft hover:text-text-main p-1.5 rounded-lg hover:bg-cream-200"
            >
              <X className="w-5 h-5" />
            </button>

            <h3 className="font-bold text-base text-text-main mb-1">Set Category Budget</h3>
            <p className="text-xs text-text-muted mb-4">Set spending limit for {currentMonth}</p>

            <form onSubmit={handleSaveBudget} className="space-y-4">
              <div>
                <label className="block text-xs font-bold text-text-muted mb-1">Category</label>
                <select
                  value={targetCategory}
                  onChange={(e) => setTargetCategory(e.target.value)}
                  className="w-full px-3.5 py-2 rounded-xl border border-border bg-cream-50 text-xs font-bold text-text-main focus:outline-none"
                >
                  {['Groceries', 'Food', 'Travel', 'Utilities', 'Shopping', 'Health', 'Entertainment', 'Bills & Subscriptions', 'Misc'].map((c) => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-bold text-text-muted mb-1">Monthly Limit (INR)</label>
                <div className="relative">
                  <span className="absolute left-3.5 top-1/2 -translate-y-1/2 font-bold text-text-soft">₹</span>
                  <input
                    type="number"
                    step="100"
                    required
                    value={limitInput}
                    onChange={(e) => setLimitInput(e.target.value)}
                    className="w-full pl-8 pr-3 py-2 rounded-xl border border-border bg-cream-50 font-bold text-sm text-text-main focus:outline-none"
                  />
                </div>
              </div>

              <div className="flex justify-end gap-2 pt-2 border-t border-border">
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="px-3.5 py-1.5 rounded-xl text-xs font-bold text-text-muted hover:bg-cream-200"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="px-4 py-1.5 rounded-xl text-xs font-bold bg-terracotta-500 text-white shadow-card hover:bg-terracotta-600"
                >
                  Save Limit
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
