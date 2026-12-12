import React from 'react';
import {
  TrendingUp,
  Wallet,
  Clock,
  ShieldCheck,
  ShieldAlert,
  ArrowUpRight,
  ArrowDownRight,
  Receipt,
  FileText,
  ChevronRight,
  Plus,
  AlertTriangle,
} from 'lucide-react';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from 'recharts';
import { DashboardSummary } from '../../types';
import { formatCurrency, formatDate, formatMonthLabel } from '../../lib/format';
import {
  Card,
  CardHeader,
  StatCard,
  ProgressBar,
  Badge,
  Button,
  EmptyState,
  DashboardSkeleton,
} from '../ui';

interface DashboardScreenProps {
  summary: DashboardSummary | null;
  loading: boolean;
  currency: string;
  onGoToExpenses: () => void;
  onGoToInbox: () => void;
  onGoToBackup: () => void;
  onGoToBudgets: () => void;
  onGoToProducts: () => void;
  onGoToCards?: () => void;
  onInspectReceipt: (txnId: string) => void;
  onOpenAddModal: () => void;
}

export const DashboardScreen: React.FC<DashboardScreenProps> = ({
  summary,
  loading,
  currency,
  onGoToExpenses,
  onGoToInbox,
  onGoToBackup,
  onGoToBudgets,
  onGoToProducts,
  onGoToCards,
  onInspectReceipt,
  onOpenAddModal,
}) => {
  if (loading && !summary) {
    return <DashboardSkeleton />;
  }

  if (!summary) {
    return (
      <div className="p-4 sm:p-6 lg:p-8 max-w-7xl mx-auto">
        <EmptyState
          icon={<Wallet className="w-6 h-6" />}
          title="No financial data available yet"
          description="Record your first expense or connect your bank SMS relay to start tracking monthly spending."
          action={
            <Button variant="primary" icon={<Plus className="w-4 h-4" />} onClick={onOpenAddModal}>
              Add First Expense
            </Button>
          }
        />
      </div>
    );
  }

  const health = summary.data_health;
  const healthLabel = health?.status || 'Status Unavailable';
  const healthTone =
    health?.status_color === 'sage'
      ? 'success'
      : health?.status_color === 'crimson'
      ? 'danger'
      : 'warning';

  const budgetTone =
    summary.budget_utilization_pct > 100
      ? 'danger'
      : summary.budget_utilization_pct >= 80
      ? 'warning'
      : 'action';

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {(summary.is_over_budget || (summary.total_budget > 0 && summary.budget_utilization_pct > 100)) && (
        <div className="p-3.5 rounded-2xl bg-danger-bg border border-danger-border flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 text-danger text-xs sm:text-sm font-semibold">
            <AlertTriangle className="w-4 h-4 shrink-0" />
            <span>
              Monthly budget exceeded: spent {formatCurrency(summary.total_spent, currency)} of{' '}
              {formatCurrency(summary.total_budget, currency)} ({summary.budget_utilization_pct.toFixed(1)}%).
            </span>
          </div>
          <Button variant="outline" size="sm" onClick={onGoToBudgets}>
            View Budget
          </Button>
        </div>
      )}

      {/* 1. Hero KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Monthly Spend"
          value={formatCurrency(summary.total_spent, currency)}
          icon={<TrendingUp className="w-4 h-4" />}
          iconTone="brand"
          footer={
            <div className="flex items-center justify-between text-xs">
              {summary.last_month_spent > 0 ? (
                <>
                  <span
                    className={`inline-flex items-center gap-1 font-semibold tabular-nums ${
                      summary.delta_amount > 0 ? 'text-danger' : 'text-success'
                    }`}
                  >
                    {summary.delta_amount > 0 ? (
                      <ArrowUpRight className="w-3.5 h-3.5" />
                    ) : (
                      <ArrowDownRight className="w-3.5 h-3.5" />
                    )}
                    {summary.delta_amount > 0 ? '+' : '-'}
                    {formatCurrency(Math.abs(summary.delta_amount), currency)} ({Math.abs(summary.delta_percentage)}%)
                  </span>
                  <span className="text-slate">vs last month</span>
                </>
              ) : (
                <span className="text-slate">No prior month baseline</span>
              )}
            </div>
          }
        />

        <StatCard
          label="Remaining Budget"
          value={
            summary.total_budget > 0
              ? formatCurrency(summary.remaining_budget, currency)
              : 'Not Set'
          }
          icon={<Wallet className="w-4 h-4" />}
          iconTone={summary.is_over_budget || summary.budget_utilization_pct > 100 ? 'danger' : 'action'}
          onClick={onGoToBudgets}
          footer={
            summary.total_budget > 0 ? (
              <div className="space-y-1.5">
                <div className="flex justify-between text-[11px] font-semibold text-slate tabular-nums">
                  <span className={summary.budget_utilization_pct > 100 ? 'text-danger font-bold' : ''}>
                    {summary.budget_utilization_pct.toFixed(1)}% used
                    {summary.budget_utilization_pct > 100 ? ' (Over budget!)' : ''}
                  </span>
                  <span>Budget {formatCurrency(summary.total_budget, currency)}</span>
                </div>
                <ProgressBar
                  value={Math.min(100, summary.budget_utilization_pct)}
                  tone={budgetTone}
                  ariaLabel="Monthly budget utilization"
                />
              </div>
            ) : (
              <div className="flex items-center justify-between text-xs font-semibold text-action">
                <span>Set monthly budget</span>
                <ChevronRight className="w-3.5 h-3.5" />
              </div>
            )
          }
        />

        <StatCard
          label="Inbox Review"
          value={summary.pending_count}
          icon={<Clock className="w-4 h-4" />}
          iconTone={summary.pending_count > 0 ? 'warning' : 'success'}
          onClick={onGoToInbox}
          footer={
            <div className="flex items-center justify-between text-xs font-semibold">
              <span className={summary.pending_count > 0 ? 'text-warning' : 'text-success'}>
                {summary.pending_count > 0
                  ? `${summary.pending_count} item(s) awaiting review`
                  : 'All caught up'}
              </span>
              <ChevronRight className="w-3.5 h-3.5 text-slate group-hover:translate-x-0.5 transition-transform" />
            </div>
          }
        />

        <StatCard
          label="Data Protection"
          value={healthLabel}
          icon={
            healthTone === 'danger' ? (
              <ShieldAlert className="w-4 h-4" />
            ) : (
              <ShieldCheck className="w-4 h-4" />
            )
          }
          iconTone={healthTone}
          onClick={onGoToBackup}
          footer={
            <div className="flex items-center justify-between text-xs text-slate">
              <span className="truncate">Last: {health?.last_backup_time || 'Never'}</span>
              <Badge tone={healthTone === 'success' ? 'success' : healthTone === 'danger' ? 'danger' : 'warning'}>
                {health?.last_execution_status || 'CHECK'}
              </Badge>
            </div>
          }
        />
      </div>

      {/* 2. Factual Monthly Summary Strip */}
      <Card padding="sm" className="bg-brand-subtle/60 border-brand/15">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="text-xs sm:text-sm text-ink">
            <span className="font-bold text-brand">{formatMonthLabel(summary.month_key)}:</span>{' '}
            {summary.category_breakdown.length > 0 ? (
              <>
                <span className="font-semibold tabular-nums">
                  {formatCurrency(summary.total_spent, currency)}
                </span>{' '}
                recorded in approved spending. Highest category is{' '}
                <span className="font-semibold">{summary.category_breakdown[0].category}</span> (
                {summary.category_breakdown[0].percentage}% of monthly spend).
              </>
            ) : (
              <>No approved expenses recorded for this month yet.</>
            )}
          </div>
          {summary.pending_count > 0 && (
            <Button variant="outline" size="sm" onClick={onGoToInbox}>
              Review {summary.pending_count} Pending
            </Button>
          )}
        </div>
      </Card>

      {/* 3. Trend Chart & Category Breakdown */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <Card className="lg:col-span-2">
          <CardHeader
            title="Spending Trend"
            subtitle="Cumulative approved expenses across the selected month"
            action={<Badge tone="brand">{formatMonthLabel(summary.month_key)}</Badge>}
            className="mb-4"
          />

          <div className="h-64 w-full">
            {summary.daily_trend.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={summary.daily_trend} margin={{ top: 10, right: 12, left: -12, bottom: 0 }}>
                  <defs>
                    <linearGradient id="emeraldWave" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#176B5B" stopOpacity={0.25} />
                      <stop offset="95%" stopColor="#176B5B" stopOpacity={0.0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E4E7EC" vertical={false} />
                  <XAxis
                    dataKey="date"
                    tickLine={false}
                    axisLine={false}
                    tick={{ fontSize: 11, fill: '#667085' }}
                    tickFormatter={(v) => String(v).slice(5)}
                  />
                  <YAxis
                    tickLine={false}
                    axisLine={false}
                    tick={{ fontSize: 11, fill: '#667085' }}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#FFFFFF',
                      borderColor: '#E4E7EC',
                      borderRadius: '12px',
                      fontSize: '12px',
                      boxShadow: '0 4px 12px rgba(16, 24, 40, 0.08)',
                    }}
                    formatter={(val: any) => [formatCurrency(Number(val), currency), 'Cumulative Spend']}
                  />
                  <Area
                    type="monotone"
                    dataKey="cumulative_amount"
                    stroke="#176B5B"
                    strokeWidth={2.5}
                    fillOpacity={1}
                    fill="url(#emeraldWave)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-slate bg-surface-muted rounded-xl border border-dashed border-border">
                No approved daily spending recorded for {formatMonthLabel(summary.month_key)}.
              </div>
            )}
          </div>
        </Card>

        <Card className="flex flex-col justify-between">
          <div>
            <CardHeader
              title="Where Money Went"
              subtitle="Top approved categories"
              className="mb-4"
            />
            <div className="space-y-3.5">
              {summary.category_breakdown.slice(0, 6).map((cat) => (
                <div key={cat.category} className="space-y-1.5">
                  <div className="flex justify-between items-center text-xs">
                    <span className="font-semibold text-ink truncate">{cat.category}</span>
                    <span className="font-semibold text-slate tabular-nums shrink-0">
                      {formatCurrency(cat.spent, currency)} ({cat.percentage}%)
                    </span>
                  </div>
                  <ProgressBar value={cat.percentage} tone="teal" ariaLabel={cat.category} />
                </div>
              ))}
              {summary.category_breakdown.length === 0 && (
                <p className="text-xs text-slate text-center py-10">No category breakdown yet.</p>
              )}
            </div>
          </div>

          <Button
            variant="secondary"
            size="sm"
            className="w-full mt-5"
            onClick={onGoToExpenses}
          >
            Explore Full Ledger
          </Button>
        </Card>
      </div>

      {/* 3b. Product & Item Category Insights Strip */}
      {summary.product_overview && (
        <Card>
          <CardHeader
            title="Product & Item Category Insights"
            subtitle={`Tracked across ${summary.product_overview.distinct_products} products this month (itemised receipts)`}
            action={
              <Button variant="secondary" size="sm" onClick={onGoToProducts}>
                Explore Product Analytics <ChevronRight className="w-3.5 h-3.5 inline" />
              </Button>
            }
            className="mb-4"
          />
          {summary.product_overview.top_products.length > 0 || (summary.product_overview.categories || []).length > 0 ? (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
              <div className="space-y-2.5">
                <p className="text-xs font-bold text-slate uppercase tracking-wider">Top Item Categories</p>
                {(summary.product_overview.categories || []).slice(0, 5).map((cat) => (
                  <div key={cat.category} className="space-y-1">
                    <div className="flex justify-between text-xs">
                      <span className="font-semibold text-ink">{cat.category}</span>
                      <span className="text-slate font-semibold tabular-nums">
                        {formatCurrency(cat.spent, currency)} ({cat.percentage}%)
                      </span>
                    </div>
                    <ProgressBar value={cat.percentage} tone="brand" ariaLabel={cat.category} />
                  </div>
                ))}
              </div>
              <div className="space-y-2">
                <p className="text-xs font-bold text-slate uppercase tracking-wider">Top Products Purchased</p>
                <div className="divide-y divide-border-subtle border border-border rounded-xl bg-surface-muted/40">
                  {summary.product_overview.top_products.map((tp) => (
                    <div key={tp.product_id} className="px-3.5 py-2.5 flex items-center justify-between text-xs">
                      <div className="min-w-0">
                        <p className="font-semibold text-ink truncate">{tp.display_name}</p>
                        <p className="text-[11px] text-slate">
                          {tp.category} • {tp.formatted_quantity} • {tp.purchase_count}x
                        </p>
                      </div>
                      <span className="font-bold text-ink tabular-nums shrink-0">
                        {formatCurrency(tp.total_spent, currency)}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          ) : (
            <div className="p-4 rounded-xl bg-surface-muted border border-dashed border-border text-xs text-slate flex items-center justify-between gap-3">
              <span>No itemised receipt products recorded for {formatMonthLabel(summary.month_key)} yet.</span>
              <Button variant="outline" size="sm" onClick={onGoToProducts}>
                View All Products
              </Button>
            </div>
          )}
        </Card>
      )}

      {/* 3c. Cards, UPI & Savings Snapshot */}
      {summary.payment_overview && summary.payment_overview.top_accounts.length > 0 && (
        <Card>
          <CardHeader
            title="Cards, UPI & Discount Savings"
            subtitle={`Card ${summary.payment_overview.card_share_pct}% (${formatCurrency(summary.payment_overview.card_spent, currency)}) • UPI ${summary.payment_overview.upi_share_pct}% (${formatCurrency(summary.payment_overview.upi_spent, currency)}) • Saved ${formatCurrency(summary.payment_overview.total_saved, currency)}`}
            action={
              onGoToCards && (
                <Button variant="secondary" size="sm" onClick={onGoToCards}>
                  Explore Cards & UPI <ChevronRight className="w-3.5 h-3.5 inline" />
                </Button>
              )
            }
            className="mb-4"
          />
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {summary.payment_overview.top_accounts.map((acc) => (
              <div
                key={acc.account_key}
                className="p-3 rounded-xl border border-border bg-surface-muted/40 space-y-1.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-ink truncate">{acc.label}</span>
                  <Badge tone={acc.payment_mode === 'Card' ? 'teal' : 'neutral'}>
                    {acc.payment_mode}
                  </Badge>
                </div>
                <div className="text-base font-bold text-ink tabular-nums">
                  {formatCurrency(acc.total_spent, currency)}
                </div>
                <div className="flex items-center justify-between text-[11px] text-slate tabular-nums">
                  <span>{acc.txn_count} bills ({acc.share_pct}%)</span>
                  {acc.total_saved > 0 ? (
                    <span className="font-semibold text-success">
                      Saved {formatCurrency(acc.total_saved, currency)}
                    </span>
                  ) : (
                    <span>Avg {formatCurrency(acc.avg_txn, currency)}</span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* 4. Recent Approved Transactions */}
      <Card>
        <CardHeader
          title="Recent Approved Expenses"
          subtitle="Latest verified transactions in your ledger"
          action={
            <Button variant="ghost" size="sm" onClick={onGoToExpenses}>
              View All <ChevronRight className="w-3.5 h-3.5 inline" />
            </Button>
          }
          className="mb-4"
        />

        {summary.recent_transactions.length > 0 ? (
          <div className="divide-y divide-border-subtle">
            {summary.recent_transactions.map((txn) => (
              <div
                key={txn.txn_id}
                className="py-3.5 flex items-center justify-between gap-3 hover:bg-surface-muted/70 px-2 rounded-xl transition-colors"
              >
                <div className="flex items-center gap-3 min-w-0">
                  <div className="w-9 h-9 rounded-xl bg-brand-subtle text-brand flex items-center justify-center shrink-0">
                    <Receipt className="w-4 h-4" />
                  </div>
                  <div className="min-w-0">
                    <p className="font-semibold text-ink text-sm truncate">{txn.merchant}</p>
                    <p className="text-xs text-slate truncate">
                      {formatDate(txn.date)} • {txn.category} • {txn.account_label || txn.payment_mode}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  {txn.has_receipt && (
                    <button
                      type="button"
                      onClick={() => onInspectReceipt(txn.txn_id)}
                      className="p-1.5 rounded-lg bg-accent-subtle text-accent hover:opacity-85 transition-opacity"
                      title="View Receipt & Line Items"
                      aria-label={`View receipt for ${txn.merchant}`}
                    >
                      <FileText className="w-4 h-4" />
                    </button>
                  )}
                  <span className="font-bold text-ink text-sm sm:text-base tabular-nums">
                    {formatCurrency(txn.amount, currency)}
                  </span>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-slate text-center py-8">
            No approved transactions recorded yet.
          </p>
        )}
      </Card>
    </div>
  );
};
