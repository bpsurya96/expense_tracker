import React from 'react';
import { 
  TrendingUp, 
  Wallet, 
  Clock, 
  ShieldCheck, 
  ArrowUpRight, 
  ArrowDownRight, 
  Sparkles, 
  ShoppingBag,
  ExternalLink 
} from 'lucide-react';
import { AreaChart, Area, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';
import { DashboardSummary, TransactionItem } from '../../types';

interface DashboardScreenProps {
  summary: DashboardSummary | null;
  loading: boolean;
  onGoToExpenses: () => void;
  onGoToInbox: () => void;
  onInspectReceipt: (txnId: string) => void;
}

export const DashboardScreen: React.FC<DashboardScreenProps> = ({
  summary,
  loading,
  onGoToExpenses,
  onGoToInbox,
  onInspectReceipt,
}) => {
  if (loading && !summary) {
    return (
      <div className="p-8 flex items-center justify-center min-h-[60vh]">
        <div className="flex flex-col items-center gap-3">
          <div className="w-8 h-8 border-3 border-terracotta-500 border-t-transparent rounded-full animate-spin" />
          <p className="text-xs font-semibold text-text-muted">Loading your financial dashboard...</p>
        </div>
      </div>
    );
  }

  if (!summary) {
    return (
      <div className="p-8 text-center text-text-muted">
        <p>No financial data available yet. Add your first expense to begin!</p>
      </div>
    );
  }

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* 1. Hero KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Card 1: Total Spent */}
        <div className="bg-surface p-5 rounded-2xl border border-border shadow-card flex flex-col justify-between">
          <div>
            <div className="flex justify-between items-center mb-2">
              <span className="text-xs font-bold text-text-muted uppercase tracking-wider">Total Spent</span>
              <div className="w-8 h-8 rounded-lg bg-terracotta-50 flex items-center justify-center text-terracotta-600">
                <TrendingUp className="w-4 h-4" />
              </div>
            </div>
            <h3 className="text-2xl font-extrabold text-text-main">₹{summary.total_spent.toLocaleString('en-IN', { minimumFractionDigits: 2 })}</h3>
          </div>
          <div className="mt-3 pt-3 border-t border-border-subtle flex items-center gap-1.5 text-xs font-medium text-text-muted">
            {summary.delta_amount > 0 ? (
              <span className="text-crimson-600 font-bold flex items-center">
                <ArrowUpRight className="w-3.5 h-3.5" /> +₹{summary.delta_amount.toFixed(0)}
              </span>
            ) : (
              <span className="text-sage-600 font-bold flex items-center">
                <ArrowDownRight className="w-3.5 h-3.5" /> -₹{Math.abs(summary.delta_amount).toFixed(0)}
              </span>
            )}
            <span>vs previous month</span>
          </div>
        </div>

        {/* Card 2: Remaining Budget */}
        <div className="bg-surface p-5 rounded-2xl border border-border shadow-card flex flex-col justify-between">
          <div>
            <div className="flex justify-between items-center mb-2">
              <span className="text-xs font-bold text-text-muted uppercase tracking-wider">Monthly Budget</span>
              <div className="w-8 h-8 rounded-lg bg-sage-50 flex items-center justify-center text-sage-600">
                <Wallet className="w-4 h-4" />
              </div>
            </div>
            <h3 className="text-2xl font-extrabold text-text-main">
              {summary.total_budget > 0
                ? `₹${summary.remaining_budget.toLocaleString('en-IN', { minimumFractionDigits: 2 })}`
                : '₹0.00'}
            </h3>
          </div>
          <div className="mt-3 pt-3 border-t border-border-subtle">
            {summary.total_budget > 0 ? (
              <div className="space-y-1">
                <div className="flex justify-between text-[11px] font-semibold text-text-muted">
                  <span>{summary.budget_utilization_pct.toFixed(1)}% used</span>
                  <span>Limit: ₹{summary.total_budget.toLocaleString('en-IN')}</span>
                </div>
                <div className="w-full bg-cream-200 h-2 rounded-full overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all ${
                      summary.budget_utilization_pct > 100
                        ? 'bg-crimson-500'
                        : summary.budget_utilization_pct > 80
                        ? 'bg-amber-500'
                        : 'bg-sage-500'
                    }`}
                    style={{ width: `${Math.min(summary.budget_utilization_pct, 100)}%` }}
                  />
                </div>
              </div>
            ) : (
              <span className="text-xs text-text-soft">No monthly budget set yet</span>
            )}
          </div>
        </div>

        {/* Card 3: Pending Approvals */}
        <div
          onClick={onGoToInbox}
          className="bg-surface p-5 rounded-2xl border border-border shadow-card hover:shadow-card-hover transition-all cursor-pointer flex flex-col justify-between group"
        >
          <div>
            <div className="flex justify-between items-center mb-2">
              <span className="text-xs font-bold text-text-muted uppercase tracking-wider">Inbox Awaiting Review</span>
              <div className="w-8 h-8 rounded-lg bg-amber-50 group-hover:bg-amber-100 flex items-center justify-center text-amber-600 transition-colors">
                <Clock className="w-4 h-4" />
              </div>
            </div>
            <h3 className="text-2xl font-extrabold text-text-main">{summary.pending_count}</h3>
          </div>
          <div className="mt-3 pt-3 border-t border-border-subtle flex items-center justify-between text-xs font-bold text-terracotta-600">
            <span>{summary.pending_count > 0 ? 'Review & Approve Items' : 'All Items Clean'}</span>
            <span className="group-hover:translate-x-1 transition-transform">→</span>
          </div>
        </div>

        {/* Card 4: Backup & Data Safety */}
        <div className="bg-surface p-5 rounded-2xl border border-border shadow-card flex flex-col justify-between">
          <div>
            <div className="flex justify-between items-center mb-2">
              <span className="text-xs font-bold text-text-muted uppercase tracking-wider">Data Health</span>
              <div className="w-8 h-8 rounded-lg bg-sage-50 flex items-center justify-center text-sage-600">
                <ShieldCheck className="w-4 h-4" />
              </div>
            </div>
            <div className="flex items-center gap-2 mt-1">
              <div className="w-2.5 h-2.5 rounded-full bg-sage-500" />
              <span className="text-lg font-bold text-text-main">Protected</span>
            </div>
          </div>
          <div className="mt-3 pt-3 border-t border-border-subtle text-xs text-text-muted flex justify-between items-center">
            <span>Google Drive + SQLite</span>
            <span className="text-[11px] font-bold text-sage-600 bg-sage-50 px-2 py-0.5 rounded-full">Active</span>
          </div>
        </div>
      </div>

      {/* 2. Proactive AI Insight Pill */}
      <div className="p-4 rounded-2xl bg-gradient-to-r from-terracotta-50 to-cream-50 border border-terracotta-200/60 shadow-card flex items-start sm:items-center gap-3">
        <div className="p-2 rounded-xl bg-terracotta-500 text-white shrink-0">
          <Sparkles className="w-4 h-4" />
        </div>
        <div className="flex-1">
          <p className="text-xs font-bold text-terracotta-700 uppercase tracking-wider">AI Financial Insight</p>
          <p className="text-xs sm:text-sm text-text-main font-medium mt-0.5">
            You have recorded <span className="font-bold">₹{summary.total_spent.toFixed(2)}</span> in approved expenses for{' '}
            <span className="font-bold">{summary.month_key}</span>. Your top spending is concentrated in{' '}
            <span className="font-bold">{summary.category_breakdown[0]?.category || 'Groceries'}</span> (
            {summary.category_breakdown[0]?.percentage || 0}% of total).
          </p>
        </div>
      </div>

      {/* 3. Trend Wave & Category Ranking Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Spending Wave Chart */}
        <div className="lg:col-span-2 bg-surface p-6 rounded-2xl border border-border shadow-card">
          <div className="flex justify-between items-center mb-4">
            <div>
              <h4 className="font-bold text-text-main text-base">Monthly Spending Trend</h4>
              <p className="text-xs text-text-muted">Cumulative expenditure curve across the month</p>
            </div>
            <span className="text-xs font-bold px-2.5 py-1 rounded-lg bg-cream-200 text-text-main">
              {summary.month_key}
            </span>
          </div>

          <div className="h-64 w-full">
            {summary.daily_trend.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={summary.daily_trend} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                  <defs>
                    <linearGradient id="spendWave" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#c26d3d" stopOpacity={0.3} />
                      <stop offset="95%" stopColor="#c26d3d" stopOpacity={0.0} />
                    </linearGradient>
                  </defs>
                  <XAxis dataKey="date" tickLine={false} axisLine={false} tick={{ fontSize: 10, fill: '#786f66' }} />
                  <YAxis tickLine={false} axisLine={false} tick={{ fontSize: 10, fill: '#786f66' }} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#ffffff',
                      borderColor: '#ebe4d8',
                      borderRadius: '12px',
                      fontSize: '12px',
                      boxShadow: '0 4px 12px rgba(0,0,0,0.05)',
                    }}
                    formatter={(val: any) => [`₹${Number(val).toFixed(2)}`, 'Cumulative']}
                  />
                  <Area
                    type="monotone"
                    dataKey="cumulative_amount"
                    stroke="#c26d3d"
                    strokeWidth={2.5}
                    fillOpacity={1}
                    fill="url(#spendWave)"
                  />
                </AreaChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-text-soft">
                No daily spending trend data yet for this period
              </div>
            )}
          </div>
        </div>

        {/* Category Rankings */}
        <div className="bg-surface p-6 rounded-2xl border border-border shadow-card flex flex-col justify-between">
          <div>
            <h4 className="font-bold text-text-main text-base mb-1">Top Categories</h4>
            <p className="text-xs text-text-muted mb-4">Ranked by total monthly spend</p>

            <div className="space-y-3.5">
              {summary.category_breakdown.slice(0, 5).map((cat) => (
                <div key={cat.category} className="space-y-1">
                  <div className="flex justify-between items-center text-xs font-semibold">
                    <span className="text-text-main">{cat.category}</span>
                    <span className="text-text-muted">₹{cat.spent.toFixed(2)} ({cat.percentage}%)</span>
                  </div>
                  <div className="w-full bg-cream-200 h-2 rounded-full overflow-hidden">
                    <div
                      className="h-full bg-terracotta-500 rounded-full"
                      style={{ width: `${Math.min(cat.percentage, 100)}%` }}
                    />
                  </div>
                </div>
              ))}
              {summary.category_breakdown.length === 0 && (
                <p className="text-xs text-text-soft text-center py-8">No categories recorded yet</p>
              )}
            </div>
          </div>

          <button
            onClick={onGoToExpenses}
            className="w-full mt-4 py-2 text-xs font-bold text-terracotta-600 hover:text-terracotta-700 bg-cream-100 hover:bg-cream-200 rounded-xl transition-colors"
          >
            View Category Breakdown →
          </button>
        </div>
      </div>

      {/* 4. Recent Transactions Table */}
      <div className="bg-surface p-6 rounded-2xl border border-border shadow-card">
        <div className="flex justify-between items-center mb-4">
          <div>
            <h4 className="font-bold text-text-main text-base">Recent Transactions</h4>
            <p className="text-xs text-text-muted">Latest expenses recorded and approved</p>
          </div>
          <button
            onClick={onGoToExpenses}
            className="text-xs font-bold text-terracotta-600 hover:text-terracotta-700"
          >
            View All Ledger →
          </button>
        </div>

        <div className="divide-y divide-border">
          {summary.recent_transactions.map((txn) => (
            <div
              key={txn.txn_id}
              className="py-3.5 flex items-center justify-between hover:bg-cream-50/60 px-2 rounded-xl transition-colors"
            >
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-cream-200 flex items-center justify-center text-text-main font-bold">
                  {txn.category === 'Groceries' ? '🛒' : txn.category === 'Food' ? '🍽️' : '💳'}
                </div>
                <div>
                  <p className="font-bold text-text-main text-sm">{txn.merchant}</p>
                  <p className="text-xs text-text-muted">
                    {txn.date || 'Recent'} • {txn.category} • {txn.payment_mode}
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-4">
                <span className="font-extrabold text-text-main text-base">₹{txn.amount.toFixed(2)}</span>
                {txn.has_receipt && (
                  <button
                    onClick={() => onInspectReceipt(txn.txn_id)}
                    className="p-1.5 rounded-lg bg-cream-100 text-terracotta-600 hover:bg-terracotta-100 transition-colors"
                    title="View Receipt"
                  >
                    <ShoppingBag className="w-4 h-4" />
                  </button>
                )}
              </div>
            </div>
          ))}
          {summary.recent_transactions.length === 0 && (
            <p className="text-xs text-text-soft text-center py-6">No recent transactions found.</p>
          )}
        </div>
      </div>
    </div>
  );
};
