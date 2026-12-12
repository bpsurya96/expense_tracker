import React, { useState, useEffect, useCallback } from 'react';
import {
  CreditCard,
  Smartphone,
  Sparkles,
  Receipt,
  FileText,
  TrendingUp,
  RotateCcw,
} from 'lucide-react';
import {
  BarChart,
  Bar,
  PieChart,
  Pie,
  Cell,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  Legend,
} from 'recharts';
import { api } from '../../lib/api';
import { DEFAULT_CATEGORIES } from '../../lib/categories';
import { formatCurrency, formatDate, formatMonthLabel, friendlyErrorMessage } from '../../lib/format';
import { PaymentAnalyticsResponse } from '../../types';
import {
  Card,
  CardHeader,
  StatCard,
  Badge,
  Button,
  ProgressBar,
  EmptyState,
  LoadingSkeleton,
  useToast,
} from '../ui';

interface CardsUpiScreenProps {
  currency: string;
  currentMonth: string;
  categories?: string[];
  refreshTrigger?: number;
  onInspectReceipt: (txnId: string) => void;
}

const PIE_COLORS = ['#176B5B', '#172B4D', '#2563EB', '#D97706', '#059669', '#7C3AED', '#DC2626', '#475569'];

export const CardsUpiScreen: React.FC<CardsUpiScreenProps> = ({
  currency,
  currentMonth,
  categories = DEFAULT_CATEGORIES,
  refreshTrigger = 0,
  onInspectReceipt,
}) => {
  const { showToast } = useToast();
  const [scopeMonth, setScopeMonth] = useState<string>('All Months');
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');
  const [selectedMode, setSelectedMode] = useState<string>('All');
  const [selectedAccount, setSelectedAccount] = useState<string>('All');
  const [selectedCategory, setSelectedCategory] = useState<string>('All Categories');
  const [showBillsFilter, setShowBillsFilter] = useState<'all' | 'saved' | 'fees'>('all');

  const [data, setData] = useState<PaymentAnalyticsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const loadAnalytics = useCallback(async () => {
    try {
      setLoading(true);
      const res = await api.getPaymentAnalytics({
        month: scopeMonth !== 'All Months' ? scopeMonth : undefined,
        start_date: startDate || undefined,
        end_date: endDate || undefined,
        payment_mode: selectedMode !== 'All' ? selectedMode : undefined,
        account: selectedAccount !== 'All' ? selectedAccount : undefined,
        category: selectedCategory !== 'All Categories' ? selectedCategory : undefined,
      });
      setData(res);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load Card & UPI analytics.'), 'danger');
    } finally {
      setLoading(false);
    }
  }, [scopeMonth, startDate, endDate, selectedMode, selectedAccount, selectedCategory, showToast]);

  useEffect(() => {
    void loadAnalytics();
  }, [loadAnalytics, refreshTrigger]);

  const handleResetFilters = () => {
    setScopeMonth('All Months');
    setStartDate('');
    setEndDate('');
    setSelectedMode('All');
    setSelectedAccount('All');
    setSelectedCategory('All Categories');
    setShowBillsFilter('all');
  };

  const hasFilters =
    scopeMonth !== 'All Months' ||
    Boolean(startDate) ||
    Boolean(endDate) ||
    selectedMode !== 'All' ||
    selectedAccount !== 'All' ||
    selectedCategory !== 'All Categories';

  if (loading && !data) {
    return (
      <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
        <LoadingSkeleton className="h-24" />
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <LoadingSkeleton className="h-28" />
          <LoadingSkeleton className="h-28" />
          <LoadingSkeleton className="h-28" />
          <LoadingSkeleton className="h-28" />
        </div>
        <LoadingSkeleton className="h-80" />
      </div>
    );
  }

  const summary = data?.summary;
  const accounts = data?.account_breakdown || [];
  const filterAccounts = data?.filter_options?.accounts || [];
  const availableMonths = data?.filter_options?.months || [currentMonth];
  const availableModes = data?.filter_options?.payment_modes || ['Card', 'UPI'];
  const catOptions = data?.filter_options?.categories?.length ? data.filter_options.categories : categories;

  const displayedBills = (data?.bills || []).filter((b) => {
    if (showBillsFilter === 'saved') return b.total_saved > 0;
    if (showBillsFilter === 'fees') return b.gst_total > 0 || b.fees_total > 0;
    return true;
  });

  const barChartData = accounts.slice(0, 8).map((a) => ({
    name: a.label,
    account_key: a.account_key,
    Spent: a.total_spent,
    Saved: a.total_saved,
    TaxesAndFees: Math.round((a.gst_total + a.fees_total) * 100) / 100,
  }));

  const pieData = accounts.slice(0, 7).map((a) => ({
    name: a.label,
    value: a.total_spent,
    share: a.share_pct,
  }));

  const useDailyTrend = scopeMonth !== 'All Months' || Boolean(startDate && endDate);
  const trendData = useDailyTrend
    ? (data?.daily_series || []).map((d) => ({
        label: d.date.slice(5),
        Card: d.Card,
        UPI: d.UPI,
        Other: d.Other,
      }))
    : (data?.monthly_series || []).map((m) => ({
        label: formatMonthLabel(m.month_key) || m.month_key,
        Card: m.Card,
        UPI: m.UPI,
        Other: m.Other,
      }));

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* 1. Filter Bar */}
      <Card padding="sm" className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-1.5">
            {['All', ...availableModes].map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => {
                  setSelectedMode(m);
                  setSelectedAccount('All');
                }}
                className={`px-3 py-1.5 rounded-xl text-xs font-semibold border transition-colors ${
                  selectedMode === m
                    ? 'bg-brand text-white border-brand'
                    : 'bg-surface-muted text-slate border-border hover:text-ink'
                }`}
              >
                {m === 'All' ? 'All Cards & UPI' : m}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2">
            {hasFilters && (
              <Button
                variant="ghost"
                size="sm"
                icon={<RotateCcw className="w-3.5 h-3.5" />}
                onClick={handleResetFilters}
              >
                Reset Filters
              </Button>
            )}
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
          <select
            aria-label="Filter by card or UPI account"
            value={selectedAccount}
            onChange={(e) => setSelectedAccount(e.target.value)}
            className="rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink"
          >
            <option value="All">All Cards & Accounts ({filterAccounts.length})</option>
            {filterAccounts
              .filter((a) => selectedMode === 'All' || a.payment_mode === selectedMode)
              .map((a) => (
                <option key={a.account_key} value={a.account_key}>
                  {a.label} ({formatCurrency(a.total_spent, currency)})
                </option>
              ))}
          </select>

          <select
            aria-label="Filter by month"
            value={scopeMonth}
            onChange={(e) => setScopeMonth(e.target.value)}
            className="rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink"
          >
            <option value="All Months">All Months</option>
            {availableMonths.map((m) => (
              <option key={m} value={m}>
                {formatMonthLabel(m) || m}
              </option>
            ))}
          </select>

          <select
            aria-label="Filter by category"
            value={selectedCategory}
            onChange={(e) => setSelectedCategory(e.target.value)}
            className="rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink"
          >
            <option value="All Categories">All Categories</option>
            {catOptions.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <input
            type="date"
            aria-label="Start date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink"
          />

          <input
            type="date"
            aria-label="End date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="rounded-xl border border-border bg-surface-muted px-3 py-2 text-xs font-semibold text-ink"
          />
        </div>
      </Card>

      {/* 2. Top KPI Cards */}
      {summary && (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <StatCard
            label="Filtered Spend"
            value={formatCurrency(summary.total_spent, currency)}
            icon={<CreditCard className="w-4 h-4" />}
            iconTone="brand"
            footer={
              <div className="text-xs text-slate flex items-center justify-between gap-2">
                <span>
                  <strong className="text-ink tabular-nums">{summary.txn_count}</strong> bills • Avg{' '}
                  <strong className="text-ink tabular-nums">{formatCurrency(summary.avg_txn, currency)}</strong>
                </span>
              </div>
            }
          />

          <StatCard
            label="Total Discounts Saved"
            value={formatCurrency(summary.total_saved, currency)}
            icon={<Sparkles className="w-4 h-4" />}
            iconTone="success"
            footer={
              <div className="text-xs text-slate tabular-nums">
                <strong className="text-success">{summary.savings_rate_pct}%</strong> saved • Offers{' '}
                {formatCurrency(summary.bill_discounts, currency)}
                {summary.item_discounts > 0
                  ? ` + MRP ${formatCurrency(summary.item_discounts, currency)}`
                  : ''}
              </div>
            }
          />

          <StatCard
            label="GST & Fees Tracked"
            value={formatCurrency(summary.taxes_and_fees_total, currency)}
            icon={<Receipt className="w-4 h-4" />}
            iconTone="warning"
            footer={
              <div className="text-xs text-slate tabular-nums">
                GST <strong className="text-ink">{formatCurrency(summary.gst_total, currency)}</strong> • Fees{' '}
                <strong className="text-ink">{formatCurrency(summary.fees_total, currency)}</strong>
              </div>
            }
          />

          <StatCard
            label={summary.top_account ? 'Top Card / Account' : 'Card vs UPI Split'}
            value={summary.top_account ? summary.top_account.label : 'No Data'}
            icon={<Smartphone className="w-4 h-4" />}
            iconTone="teal"
            footer={
              summary.top_saving_account ? (
                <div className="text-xs text-slate truncate tabular-nums">
                  Top Saver: <strong className="text-success">{summary.top_saving_account.label}</strong> (
                  {formatCurrency(summary.top_saving_account.total_saved, currency)})
                </div>
              ) : (
                <div className="text-xs text-slate tabular-nums">
                  Card {summary.card_share_pct}% • UPI {summary.upi_share_pct}%
                </div>
              )
            }
          />
        </div>
      )}

      {/* 3. Visual Charts: Spend vs Savings per Card + Share Donut */}
      {accounts.length > 0 ? (
        <>
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Card className="lg:col-span-2">
              <CardHeader
                title="Spend vs Savings by Card & UPI Account"
                subtitle="Compare how much you spent and saved on each card or UPI account"
                action={
                  selectedAccount !== 'All' ? (
                    <Button variant="outline" size="sm" onClick={() => setSelectedAccount('All')}>
                      Show All Accounts
                    </Button>
                  ) : undefined
                }
                className="mb-4"
              />
              <div className="h-72 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={barChartData}
                    margin={{ top: 10, right: 16, left: 0, bottom: 20 }}
                    onClick={(state: any) => {
                      const clickedKey = state?.activePayload?.[0]?.payload?.account_key;
                      if (clickedKey) {
                        setSelectedAccount((prev) => (prev === clickedKey ? 'All' : clickedKey));
                      }
                    }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="#E4E7EC" vertical={false} />
                    <XAxis
                      dataKey="name"
                      tick={{ fontSize: 11, fill: '#475569' }}
                      axisLine={false}
                      tickLine={false}
                      interval={0}
                      angle={-15}
                      textAnchor="end"
                      height={54}
                    />
                    <YAxis tick={{ fontSize: 11, fill: '#667085' }} axisLine={false} tickLine={false} />
                    <Tooltip
                      formatter={(val: any, name: any) => [formatCurrency(Number(val), currency), String(name)]}
                      contentStyle={{
                        backgroundColor: '#FFFFFF',
                        borderColor: '#E4E7EC',
                        borderRadius: '12px',
                        fontSize: '12px',
                      }}
                    />
                    <Legend wrapperStyle={{ fontSize: '12px' }} />
                    <Bar dataKey="Spent" name="Spent" fill="#172B4D" radius={[6, 6, 0, 0]} />
                    <Bar dataKey="Saved" name="Saved (Discounts)" fill="#176B5B" radius={[6, 6, 0, 0]} />
                    <Bar dataKey="TaxesAndFees" name="GST & Fees" fill="#D97706" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card className="flex flex-col justify-between">
              <div>
                <CardHeader
                  title="Spend Share by Account"
                  subtitle={`Card ${summary?.card_share_pct ?? 0}% vs UPI ${summary?.upi_share_pct ?? 0}%`}
                  className="mb-2"
                />
                <div className="h-52 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <PieChart>
                      <Pie
                        data={pieData}
                        dataKey="value"
                        nameKey="name"
                        innerRadius={52}
                        outerRadius={78}
                        paddingAngle={2}
                      >
                        {pieData.map((_, idx) => (
                          <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                        ))}
                      </Pie>
                      <Tooltip
                        formatter={(val: any) => formatCurrency(Number(val), currency)}
                        contentStyle={{
                          backgroundColor: '#FFFFFF',
                          borderColor: '#E4E7EC',
                          borderRadius: '12px',
                          fontSize: '12px',
                        }}
                      />
                    </PieChart>
                  </ResponsiveContainer>
                </div>
              </div>
              <div className="space-y-1.5 pt-2 border-t border-border-subtle">
                {accounts.slice(0, 5).map((acc, idx) => (
                  <button
                    key={acc.account_key}
                    type="button"
                    onClick={() =>
                      setSelectedAccount((prev) => (prev === acc.account_key ? 'All' : acc.account_key))
                    }
                    className={`w-full flex items-center justify-between text-xs px-2 py-1 rounded-lg transition-colors ${
                      selectedAccount === acc.account_key ? 'bg-action-subtle' : 'hover:bg-surface-muted'
                    }`}
                  >
                    <span className="flex items-center gap-2 min-w-0">
                      <span
                        className="w-2.5 h-2.5 rounded-full shrink-0"
                        style={{ backgroundColor: PIE_COLORS[idx % PIE_COLORS.length] }}
                      />
                      <span className="font-semibold text-ink truncate">{acc.label}</span>
                    </span>
                    <span className="font-semibold text-slate tabular-nums shrink-0">
                      {acc.share_pct}% • {formatCurrency(acc.total_spent, currency)}
                    </span>
                  </button>
                ))}
              </div>
            </Card>
          </div>

          {/* 4. Trend Chart + Category Mix */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <Card className="lg:col-span-2">
              <CardHeader
                title={useDailyTrend ? 'Daily Card vs UPI Spending' : 'Monthly Card vs UPI Spending'}
                subtitle={
                  useDailyTrend
                    ? 'Daily Card and UPI totals for the selected filter window'
                    : 'Card vs UPI spending across months'
                }
                action={<TrendingUp className="w-4 h-4 text-brand" />}
                className="mb-4"
              />
              <div className="h-64 w-full">
                {trendData.length > 0 ? (
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={trendData} margin={{ top: 8, right: 12, left: 0, bottom: 4 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E4E7EC" vertical={false} />
                      <XAxis
                        dataKey="label"
                        tickLine={false}
                        axisLine={false}
                        tick={{ fontSize: 11, fill: '#667085' }}
                      />
                      <YAxis tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: '#667085' }} />
                      <Tooltip
                        formatter={(val: any, name: any) => [formatCurrency(Number(val), currency), String(name)]}
                        contentStyle={{
                          backgroundColor: '#FFFFFF',
                          borderColor: '#E4E7EC',
                          borderRadius: '12px',
                          fontSize: '12px',
                        }}
                      />
                      <Legend wrapperStyle={{ fontSize: '12px' }} />
                      <Bar dataKey="Card" stackId="mode" fill="#172B4D" radius={[0, 0, 0, 0]} />
                      <Bar dataKey="UPI" stackId="mode" fill="#176B5B" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : (
                  <div className="h-full flex items-center justify-center text-xs text-slate bg-surface-muted rounded-xl border border-dashed border-border">
                    No trend points available for current filters.
                  </div>
                )}
              </div>
            </Card>

            <Card>
              <CardHeader
                title="Category Mix (Filtered)"
                subtitle="Where the selected Card / UPI goes"
                className="mb-4"
              />
              <div className="space-y-3">
                {(data?.category_breakdown || []).slice(0, 6).map((cat) => (
                  <div key={cat.category} className="space-y-1">
                    <div className="flex justify-between items-center text-xs gap-2">
                      <span className="font-semibold text-ink truncate">
                        {cat.category}
                        {cat.total_saved > 0 && (
                          <span className="ml-1.5 text-[11px] text-success font-medium">
                            (Saved {formatCurrency(cat.total_saved, currency)})
                          </span>
                        )}
                      </span>
                      <span className="text-slate font-semibold tabular-nums shrink-0">
                        {formatCurrency(cat.spent, currency)} ({cat.percentage}%)
                      </span>
                    </div>
                    <ProgressBar value={cat.percentage} tone="brand" ariaLabel={cat.category} />
                  </div>
                ))}
                {(data?.category_breakdown || []).length === 0 && (
                  <p className="text-xs text-slate text-center py-8">No categories in current filter.</p>
                )}
              </div>
            </Card>
          </div>

          {/* 5. Per-Card & UPI Account Leaderboard Table */}
          <Card>
            <CardHeader
              title="Card & UPI Account Summary"
              subtitle="Click any card or UPI account row to filter all charts and bills to that account"
              className="mb-4"
            />
            <div className="overflow-x-auto custom-scrollbar border border-border rounded-xl">
              <table className="w-full text-xs sm:text-sm text-left">
                <thead className="bg-surface-muted border-b border-border text-slate font-semibold text-xs">
                  <tr>
                    <th className="px-4 py-3">Card / UPI Account</th>
                    <th className="px-3 py-3">Mode</th>
                    <th className="px-3 py-3 text-right">Bills</th>
                    <th className="px-4 py-3 text-right">Total Spent</th>
                    <th className="px-3 py-3 text-right">Share</th>
                    <th className="px-3 py-3 text-right">GST</th>
                    <th className="px-3 py-3 text-right">Fees</th>
                    <th className="px-4 py-3 text-right">Discounts Saved</th>
                    <th className="px-3 py-3 text-right">Savings %</th>
                    <th className="px-4 py-3">Top Category</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
                  {accounts.map((acc) => {
                    const isSelected = selectedAccount === acc.account_key;
                    const isTopSpend = summary?.top_account?.account_key === acc.account_key;
                    const isTopSave = summary?.top_saving_account?.account_key === acc.account_key;
                    return (
                      <tr
                        key={acc.account_key}
                        onClick={() =>
                          setSelectedAccount((prev) =>
                            prev === acc.account_key ? 'All' : acc.account_key
                          )
                        }
                        className={`cursor-pointer transition-colors ${
                          isSelected ? 'bg-action-subtle/70' : 'hover:bg-surface-muted/70'
                        }`}
                      >
                        <td className="px-4 py-3 font-semibold text-ink">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span>{acc.label}</span>
                            {isTopSpend && <Badge tone="brand">Most Used</Badge>}
                            {isTopSave && <Badge tone="success">Top Saver</Badge>}
                          </div>
                        </td>
                        <td className="px-3 py-3">
                          <Badge tone={acc.payment_mode === 'Card' ? 'teal' : 'neutral'}>
                            {acc.payment_mode}
                          </Badge>
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums text-slate">{acc.txn_count}</td>
                        <td className="px-4 py-3 text-right font-bold text-ink tabular-nums">
                          {formatCurrency(acc.total_spent, currency)}
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums text-slate">{acc.share_pct}%</td>
                        <td className="px-3 py-3 text-right tabular-nums text-slate">
                          {acc.gst_total > 0 ? formatCurrency(acc.gst_total, currency) : '—'}
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums text-slate">
                          {acc.fees_total > 0 ? formatCurrency(acc.fees_total, currency) : '—'}
                        </td>
                        <td className="px-4 py-3 text-right font-bold text-success tabular-nums">
                          {acc.total_saved > 0 ? formatCurrency(acc.total_saved, currency) : '—'}
                        </td>
                        <td className="px-3 py-3 text-right tabular-nums text-success font-semibold">
                          {acc.savings_rate_pct > 0 ? `${acc.savings_rate_pct}%` : '—'}
                        </td>
                        <td className="px-4 py-3 text-xs text-slate">
                          {acc.top_categories[0]?.category || '—'}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>

          {/* 6. Matching Bills with GST, Fees & Savings */}
          <Card>
            <CardHeader
              title={`Bills & Adjustments (${displayedBills.length})`}
              subtitle="Per-bill breakdown showing paid amount alongside saved GST, fees, and discounts"
              action={
                <div className="flex items-center gap-1.5">
                  {([
                    { id: 'all', label: 'All Bills' },
                    { id: 'saved', label: 'With Discounts' },
                    { id: 'fees', label: 'With GST / Fees' },
                  ] as const).map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setShowBillsFilter(opt.id)}
                      className={`px-2.5 py-1 rounded-lg text-xs font-semibold border transition-colors ${
                        showBillsFilter === opt.id
                          ? 'bg-brand text-white border-brand'
                          : 'bg-surface-muted text-slate border-border hover:text-ink'
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              }
              className="mb-4"
            />
            <div className="overflow-x-auto custom-scrollbar border border-border rounded-xl">
              <table className="w-full text-xs sm:text-sm text-left">
                <thead className="bg-surface-muted border-b border-border text-slate font-semibold text-xs">
                  <tr>
                    <th className="px-4 py-3">Date</th>
                    <th className="px-4 py-3">Merchant</th>
                    <th className="px-3 py-3">Card / UPI</th>
                    <th className="px-3 py-3">Category</th>
                    <th className="px-3 py-3 text-right">Paid</th>
                    <th className="px-3 py-3 text-right">GST</th>
                    <th className="px-3 py-3 text-right">Fees</th>
                    <th className="px-3 py-3 text-right">Saved</th>
                    <th className="px-3 py-3 text-center">Receipt</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
                  {displayedBills.map((b) => (
                    <tr key={b.txn_id} className="hover:bg-surface-muted/60">
                      <td className="px-4 py-2.5 text-slate whitespace-nowrap">{formatDate(b.date)}</td>
                      <td className="px-4 py-2.5 font-semibold text-ink">{b.merchant}</td>
                      <td className="px-3 py-2.5 whitespace-nowrap">
                        <Badge tone={b.payment_mode === 'Card' ? 'teal' : 'neutral'}>
                          {b.account_label}
                        </Badge>
                      </td>
                      <td className="px-3 py-2.5 text-xs text-slate">{b.category}</td>
                      <td className="px-3 py-2.5 text-right font-bold text-ink tabular-nums">
                        {formatCurrency(b.amount, currency)}
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums text-slate">
                        {b.gst_total > 0 ? formatCurrency(b.gst_total, currency) : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums text-slate">
                        {b.fees_total > 0 ? formatCurrency(b.fees_total, currency) : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-right font-bold text-success tabular-nums">
                        {b.total_saved > 0 ? `−${formatCurrency(b.total_saved, currency)}` : '—'}
                      </td>
                      <td className="px-3 py-2.5 text-center">
                        {(b.has_receipt || b.has_adjustments) && (
                          <button
                            type="button"
                            onClick={() => onInspectReceipt(b.txn_id)}
                            className="p-1.5 rounded-lg bg-accent-subtle text-accent hover:opacity-85 transition-opacity"
                            title="Inspect Receipt & Line Items"
                            aria-label={`Inspect receipt for ${b.merchant}`}
                          >
                            <FileText className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                  {displayedBills.length === 0 && (
                    <tr>
                      <td colSpan={9} className="px-4 py-8 text-center text-xs text-slate">
                        No bills match the current filters.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      ) : (
        <EmptyState
          icon={<CreditCard className="w-6 h-6" />}
          title="No matching Card or UPI transactions"
          description="Try clearing your active date, account, or category filters to view all Card and UPI spending."
          action={
            hasFilters ? (
              <Button variant="outline" size="sm" onClick={handleResetFilters}>
                Reset Filters
              </Button>
            ) : undefined
          }
        />
      )}
    </div>
  );
};
