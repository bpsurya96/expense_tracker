import React, { useState, useEffect, useCallback } from 'react';
import { Plus, Wallet, SlidersHorizontal } from 'lucide-react';
import { api } from '../../lib/api';
import { formatCurrency, formatMonthLabel, friendlyErrorMessage } from '../../lib/format';
import { BudgetOverview } from '../../types';
import {
  Card,
  CardHeader,
  Badge,
  Button,
  ProgressBar,
  Modal,
  Input,
  Select,
  EmptyState,
  LoadingSkeleton,
  useToast,
} from '../ui';

interface BudgetsScreenProps {
  currentMonth: string;
  currency: string;
}

const BUDGET_CATEGORIES = [
  'Groceries',
  'Food',
  'Travel',
  'Utilities',
  'Shopping',
  'Health',
  'Entertainment',
  'Bills & Subscriptions',
  'Personal / Family',
  'Misc',
];

export const BudgetsScreen: React.FC<BudgetsScreenProps> = ({ currentMonth, currency }) => {
  const { showToast } = useToast();
  const [overview, setOverview] = useState<BudgetOverview | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [isModalOpen, setIsModalOpen] = useState<boolean>(false);
  const [targetCategory, setTargetCategory] = useState<string>('Groceries');
  const [limitInput, setLimitInput] = useState<string>('10000');
  const [saving, setSaving] = useState<boolean>(false);

  const loadBudgets = useCallback(async () => {
    try {
      setLoading(true);
      const res = await api.getBudgets(currentMonth);
      setOverview(res);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load budgets.'), 'danger');
    } finally {
      setLoading(false);
    }
  }, [currentMonth, showToast]);

  useEffect(() => {
    void loadBudgets();
  }, [loadBudgets]);

  const handleSaveBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    const numeric = parseFloat(limitInput);
    if (Number.isNaN(numeric) || numeric < 0) {
      showToast('Please enter a valid non-negative budget limit.', 'warning');
      return;
    }

    try {
      setSaving(true);
      await api.setBudget(currentMonth, targetCategory, numeric);
      setIsModalOpen(false);
      showToast(`Saved ${targetCategory} budget limit for ${currentMonth}.`, 'success');
      void loadBudgets();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to update budget limit.'), 'danger');
    } finally {
      setSaving(false);
    }
  };

  const openEdit = (cat: string, currentLimit: number) => {
    setTargetCategory(cat);
    setLimitInput(String(currentLimit || 10000));
    setIsModalOpen(true);
  };

  if (loading && !overview) {
    return (
      <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
        <LoadingSkeleton className="h-32" />
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <LoadingSkeleton className="h-44" />
          <LoadingSkeleton className="h-44" />
          <LoadingSkeleton className="h-44" />
        </div>
      </div>
    );
  }

  const totalDays = overview?.total_days || (overview ? overview.days_elapsed + overview.days_remaining : 30);
  const paceTone =
    overview?.pace_status === 'Over Budget'
      ? 'danger'
      : overview?.pace_status === 'Pacing Fast'
      ? 'warning'
      : overview?.pace_status === 'No Budget Set'
      ? 'neutral'
      : 'success';

  const overallBarTone =
    (overview?.overall_utilization_pct || 0) > 100
      ? 'danger'
      : (overview?.overall_utilization_pct || 0) >= 80
      ? 'warning'
      : 'action';

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* 1. Summary Strip */}
      <Card>
        <div className="flex flex-col lg:flex-row justify-between items-start lg:items-center gap-6">
          <div>
            <div className="flex items-center gap-2.5">
              <h3 className="text-lg font-bold text-ink">Monthly Budget Plan</h3>
              <Badge tone="brand">{formatMonthLabel(overview?.month_key || currentMonth)}</Badge>
              <Badge tone={paceTone}>{overview?.pace_status || 'No Budget Set'}</Badge>
            </div>
            <p className="text-xs text-slate mt-1">
              Compare actual approved spending against your planned category limits.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-6">
            <div>
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate block">
                Total Budget
              </span>
              <span className="text-lg font-bold text-ink tabular-nums">
                {formatCurrency(overview?.total_budget || 0, currency)}
              </span>
            </div>
            <div className="border-l border-border pl-6">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate block">
                Actual Spent
              </span>
              <span className="text-lg font-bold text-ink tabular-nums">
                {formatCurrency(overview?.total_spent || 0, currency)}
              </span>
            </div>
            <div className="border-l border-border pl-6">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-slate block">
                Remaining
              </span>
              <span className="text-lg font-bold text-action tabular-nums">
                {formatCurrency(overview?.remaining || 0, currency)}
              </span>
            </div>
            <Button
              variant="primary"
              size="sm"
              icon={<Plus className="w-4 h-4" />}
              onClick={() => openEdit('Groceries', 10000)}
            >
              Set Category Limit
            </Button>
          </div>
        </div>
      </Card>

      {/* 2. Month Pacing Tracker */}
      <Card className="space-y-4">
        <CardHeader
          title="Monthly Pacing"
          subtitle={`Day ${overview?.days_elapsed || 0} of ${totalDays} (${
            overview?.month_progress_pct || 0
          }% of month elapsed • ${overview?.days_remaining || 0} days remaining)`}
          action={
            <span className="text-sm font-bold text-ink tabular-nums">
              {(overview?.overall_utilization_pct || 0).toFixed(1)}% utilized
            </span>
          }
        />
        <ProgressBar
          value={overview?.overall_utilization_pct || 0}
          tone={overallBarTone}
          heightClass="h-3"
          ariaLabel="Overall budget utilization"
        />
      </Card>

      {/* 3. Category Cards */}
      {overview && overview.categories.length > 0 ? (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
          {overview.categories.map((cat) => {
            const badgeTone =
              cat.color === 'crimson'
                ? 'danger'
                : cat.color === 'amber'
                ? 'warning'
                : cat.color === 'neutral'
                ? 'neutral'
                : 'success';
            const barTone =
              cat.color === 'crimson'
                ? 'danger'
                : cat.color === 'amber'
                ? 'warning'
                : cat.color === 'neutral'
                ? 'brand'
                : 'action';

            return (
              <Card key={cat.category} className="flex flex-col justify-between space-y-4">
                <div className="space-y-3">
                  <div className="flex justify-between items-start gap-2">
                    <div className="space-y-1">
                      <h4 className="font-bold text-ink text-base">{cat.category}</h4>
                      <Badge tone={badgeTone}>{cat.status}</Badge>
                    </div>
                    <div className="text-right">
                      <div className="font-bold text-ink text-base tabular-nums">
                        {formatCurrency(cat.spent, currency)}
                      </div>
                      <span className="text-[11px] text-slate tabular-nums">
                        {cat.limit > 0 ? `of ${formatCurrency(cat.limit, currency)}` : 'No limit set'}
                      </span>
                    </div>
                  </div>

                  <ProgressBar
                    value={cat.utilization_pct}
                    tone={barTone}
                    ariaLabel={`${cat.category} budget progress`}
                  />

                  <div className="flex justify-between text-xs text-slate font-medium tabular-nums">
                    <span>{cat.exact_utilization.toFixed(1)}% used</span>
                    <span>
                      {cat.limit > 0
                        ? `${formatCurrency(cat.remaining, currency)} left`
                        : 'Set a limit to track'}
                    </span>
                  </div>
                </div>

                <Button
                  variant="secondary"
                  size="sm"
                  className="w-full"
                  icon={<SlidersHorizontal className="w-3.5 h-3.5" />}
                  onClick={() => openEdit(cat.category, cat.limit)}
                >
                  {cat.limit > 0 ? 'Adjust Limit' : 'Set Limit'}
                </Button>
              </Card>
            );
          })}
        </div>
      ) : (
        <EmptyState
          icon={<Wallet className="w-6 h-6" />}
          title="No category budgets configured"
          description="Set spending limits for categories like Groceries, Food, or Travel to track your monthly pace."
          action={
            <Button
              variant="primary"
              size="sm"
              icon={<Plus className="w-4 h-4" />}
              onClick={() => openEdit('Groceries', 10000)}
            >
              Add First Budget Limit
            </Button>
          }
        />
      )}

      {/* 4. Add / Edit Budget Modal */}
      <Modal
        isOpen={isModalOpen}
        onClose={() => setIsModalOpen(false)}
        title="Set Category Budget"
        subtitle={`Monthly spending limit for ${formatMonthLabel(currentMonth)}`}
        maxWidthClass="max-w-sm"
      >
        <form onSubmit={handleSaveBudget} className="space-y-4">
          <Select
            label="Category"
            value={targetCategory}
            onChange={(e) => setTargetCategory(e.target.value)}
          >
            {BUDGET_CATEGORIES.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </Select>

          <Input
            label={`Monthly Limit (${currency})`}
            type="number"
            step="100"
            min="0"
            required
            value={limitInput}
            onChange={(e) => setLimitInput(e.target.value)}
            leftAddon={<span className="font-bold text-sm">{currency}</span>}
            className="font-bold tabular-nums"
          />

          <div className="flex justify-end gap-2 pt-3 border-t border-border">
            <Button variant="outline" size="sm" onClick={() => setIsModalOpen(false)} disabled={saving}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="sm" loading={saving}>
              Save Limit
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
};
