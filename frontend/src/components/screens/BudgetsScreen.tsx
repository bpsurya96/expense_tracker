import React, { useState, useEffect, useCallback } from 'react';
import { Target, Check, AlertTriangle, TrendingUp, Wallet } from 'lucide-react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
} from 'recharts';
import {
  Card,
  CardHeader,
  StatCard,
  Button,
  Badge,
  ProgressBar,
  Input,
  LoadingSkeleton,
  useToast,
} from '../ui';
import { api } from '../../lib/api';
import { formatCurrency, formatMonthLabel, friendlyErrorMessage } from '../../lib/format';
import { BudgetOverview } from '../../types';

interface BudgetsScreenProps {
  currentMonth: string;
  currency: string;
  onBudgetSaved?: () => void;
}

export const BudgetsScreen: React.FC<BudgetsScreenProps> = ({
  currentMonth,
  currency,
  onBudgetSaved,
}) => {
  const { showToast } = useToast();
  const [overview, setOverview] = useState<BudgetOverview | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [budgetAmountInput, setBudgetAmountInput] = useState<string>('');
  const [notesInput, setNotesInput] = useState<string>('');
  const [saving, setSaving] = useState<boolean>(false);

  const loadBudget = useCallback(async () => {
    try {
      setLoading(true);
      const res = await api.getBudgets(currentMonth);
      setOverview(res);
      setBudgetAmountInput(res.budget_amount > 0 ? String(res.budget_amount) : '');
      setNotesInput(res.notes || '');
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load monthly budget.'), 'danger');
    } finally {
      setLoading(false);
    }
  }, [currentMonth, showToast]);

  useEffect(() => {
    void loadBudget();
  }, [loadBudget]);

  const handleSaveBudget = async (e: React.FormEvent) => {
    e.preventDefault();
    const numeric = parseFloat(budgetAmountInput);
    if (!Number.isFinite(numeric) || numeric < 0) {
      showToast('Enter a valid non-negative monthly budget amount.', 'warning');
      return;
    }
    try {
      setSaving(true);
      const updated = await api.setBudget(currentMonth, numeric, notesInput.trim() || undefined);
      setOverview(updated);
      showToast(`Saved overall monthly budget for ${currentMonth}.`, 'success');
      if (onBudgetSaved) onBudgetSaved();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to save monthly budget.'), 'danger');
    } finally {
      setSaving(false);
    }
  };

  if (loading && !overview) {
    return (
      <div className="p-6 max-w-6xl mx-auto">
        <LoadingSkeleton className="h-96" />
      </div>
    );
  }

  const totalBudget = overview?.budget_amount || 0;
  const totalSpent = overview?.total_spent || 0;
  const remaining = overview?.remaining_budget || 0;
  const utilPct = overview?.utilization_pct || 0;
  const isExceeded = Boolean(overview?.is_exceeded);
  const isConfigured = Boolean(overview?.is_configured);

  const barTone = isExceeded
    ? 'danger'
    : utilPct >= 85
    ? 'warning'
    : 'teal';

  const statusTone =
    overview?.status === 'EXCEEDED'
      ? 'danger'
      : overview?.status === 'WARNING'
      ? 'warning'
      : overview?.status === 'ON_TRACK'
      ? 'success'
      : 'neutral';

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-6xl mx-auto space-y-6">
      {isExceeded && overview && (
        <div className="p-4 rounded-2xl bg-danger-bg border border-danger-border flex items-start gap-3">
          <AlertTriangle className="w-5 h-5 text-danger shrink-0 mt-0.5" />
          <div>
            <p className="text-sm font-bold text-danger">
              Monthly Budget Exceeded for {formatMonthLabel(currentMonth)}
            </p>
            <p className="text-xs text-danger/90 mt-0.5">
              You have spent {formatCurrency(totalSpent, currency)} against a{' '}
              {formatCurrency(totalBudget, currency)} budget (over by{' '}
              <strong>{formatCurrency(overview.exceeded_by, currency)}</strong> at{' '}
              {utilPct.toFixed(1)}% utilization).
            </p>
          </div>
        </div>
      )}

      {/* Overall Monthly Budget KPIs */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Monthly Budget"
          value={isConfigured ? formatCurrency(totalBudget, currency) : 'Not Set'}
          footer={<span className="text-xs text-slate">{formatMonthLabel(currentMonth)}</span>}
          icon={<Target className="w-5 h-5" />}
        />
        <StatCard
          label="Total Spent"
          value={formatCurrency(totalSpent, currency)}
          footer={<span className="text-xs text-slate">{overview?.transaction_count || 0} approved spend txns</span>}
          iconTone="brand"
          icon={<Wallet className="w-5 h-5" />}
        />
        <StatCard
          label="Remaining Budget"
          value={isConfigured ? formatCurrency(remaining, currency) : '—'}
          footer={
            <span className="text-xs text-slate">
              {isExceeded ? 'Over budget' : isConfigured ? 'Available headroom' : 'Set a monthly budget'}
            </span>
          }
          iconTone={isExceeded ? 'danger' : 'action'}
          icon={<Target className="w-5 h-5" />}
        />
        <StatCard
          label="Budget Utilization"
          value={isConfigured ? `${utilPct.toFixed(1)}%` : '0%'}
          footer={<span className="text-xs text-slate">{overview?.status || 'UNCONFIGURED'}</span>}
          iconTone={isExceeded ? 'danger' : 'action'}
          icon={<TrendingUp className="w-5 h-5" />}
        />
      </div>

      {/* Budget Progress + Form */}
      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        <Card className="lg:col-span-3 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h3 className="text-base font-bold text-ink">
                {formatMonthLabel(currentMonth)} Spending Progress
              </h3>
              <p className="text-xs text-slate mt-0.5">
                Calculated from approved expense transactions (excludes transfers, refunds, pending &amp; ignored items)
              </p>
            </div>
            <Badge tone={statusTone}>{overview?.status || 'UNCONFIGURED'}</Badge>
          </div>

          <ProgressBar
            value={Math.min(100, utilPct)}
            tone={barTone}
            ariaLabel="Overall monthly budget utilization"
          />

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-1 text-xs">
            <div className="p-3 rounded-xl bg-surface-muted border border-border">
              <span className="text-slate block">Budget</span>
              <span className="font-bold text-ink tabular-nums">
                {formatCurrency(totalBudget, currency)}
              </span>
            </div>
            <div className="p-3 rounded-xl bg-surface-muted border border-border">
              <span className="text-slate block">Spent</span>
              <span className="font-bold text-ink tabular-nums">
                {formatCurrency(totalSpent, currency)}
              </span>
            </div>
            <div className="p-3 rounded-xl bg-surface-muted border border-border">
              <span className="text-slate block">Remaining</span>
              <span
                className={`font-bold tabular-nums ${
                  isExceeded ? 'text-danger' : 'text-accent'
                }`}
              >
                {formatCurrency(remaining, currency)}
              </span>
            </div>
            <div className="p-3 rounded-xl bg-surface-muted border border-border">
              <span className="text-slate block">Utilization</span>
              <span className="font-bold text-ink tabular-nums">{utilPct.toFixed(1)}%</span>
            </div>
          </div>

          {/* Where money went in this month (no per-category limits) */}
          {overview && overview.category_breakdown.length > 0 && (
            <div className="pt-2 space-y-2">
              <p className="text-xs font-bold uppercase tracking-wider text-slate">
                Actual Spending Breakdown by Category
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                {overview.category_breakdown.map((cb) => (
                  <div
                    key={cb.category}
                    className="flex items-center justify-between px-3 py-2 rounded-xl bg-surface-muted/70 border border-border-subtle text-xs"
                  >
                    <span className="font-semibold text-ink">{cb.category}</span>
                    <span className="text-slate tabular-nums">
                      <strong className="text-ink">{formatCurrency(cb.spent, currency)}</strong> (
                      {cb.share_pct}%)
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader
            title={`Set Budget for ${formatMonthLabel(currentMonth)}`}
            subtitle="Single overall monthly expense cap"
            className="mb-4"
          />
          <form onSubmit={handleSaveBudget} className="space-y-4">
            <Input
              label={`Overall Monthly Budget (${currency})`}
              type="number"
              step="100"
              min="0"
              value={budgetAmountInput}
              onChange={(e) => setBudgetAmountInput(e.target.value)}
              placeholder="e.g. 50000"
              required
            />
            <Input
              label="Notes (Optional)"
              value={notesInput}
              onChange={(e) => setNotesInput(e.target.value)}
              placeholder="e.g. Regular monthly target"
              maxLength={300}
            />
            <Button
              type="submit"
              variant="primary"
              className="w-full"
              loading={saving}
              icon={<Check className="w-4 h-4" />}
            >
              {isConfigured ? 'Update Monthly Budget' : 'Save Monthly Budget'}
            </Button>
          </form>
        </Card>
      </div>

      {/* Historical Budget vs Actual Trend */}
      {overview && overview.history.length > 0 && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <Card>
            <CardHeader
              title="Monthly Budget vs. Actual Spending"
              subtitle="Historical trend over time"
              className="mb-4"
            />
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={overview.history} margin={{ top: 8, right: 12, left: -10, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E4E7EC" vertical={false} />
                  <XAxis dataKey="month_key" tick={{ fontSize: 11, fill: '#667085' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#667085' }} />
                  <Tooltip formatter={(val: any) => formatCurrency(Number(val), currency)} />
                  <Legend wrapperStyle={{ fontSize: '12px' }} />
                  <Bar dataKey="budget_amount" name="Monthly Budget" fill="#94A3B8" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="actual_spent" name="Actual Spent" fill="#176B5B" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <Card>
            <CardHeader
              title="Historical Monthly Comparison"
              subtitle="Month-by-month budget utilization summary"
              className="mb-4"
            />
            <div className="overflow-x-auto custom-scrollbar border border-border rounded-xl">
              <table className="w-full text-xs text-left">
                <thead className="bg-surface-muted border-b border-border text-slate font-semibold">
                  <tr>
                    <th className="px-3 py-2.5">Month</th>
                    <th className="px-3 py-2.5 text-right">Budget</th>
                    <th className="px-3 py-2.5 text-right">Actual Spent</th>
                    <th className="px-3 py-2.5 text-right">Remaining</th>
                    <th className="px-3 py-2.5 text-right">Utilization</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
                  {[...overview.history].reverse().map((row) => (
                    <tr key={row.month_key} className="hover:bg-surface-muted/60">
                      <td className="px-3 py-2.5 font-semibold text-ink">{row.month_key}</td>
                      <td className="px-3 py-2.5 text-right tabular-nums text-slate">
                        {row.is_configured ? formatCurrency(row.budget_amount, currency) : 'Not set'}
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums font-bold text-ink">
                        {formatCurrency(row.actual_spent, currency)}
                      </td>
                      <td
                        className={`px-3 py-2.5 text-right tabular-nums font-semibold ${
                          row.is_exceeded ? 'text-danger' : 'text-accent'
                        }`}
                      >
                        {row.is_configured ? formatCurrency(row.remaining_budget, currency) : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums">
                        {row.is_configured ? (
                          <Badge tone={row.is_exceeded ? 'danger' : row.utilization_pct >= 85 ? 'warning' : 'success'}>
                            {row.utilization_pct.toFixed(1)}%
                          </Badge>
                        ) : (
                          '—'
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
};
