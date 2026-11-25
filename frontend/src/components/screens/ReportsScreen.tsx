import React, { useState, useEffect, useCallback } from 'react';
import { Download, ArrowUpRight, ArrowDownRight, PieChart } from 'lucide-react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from 'recharts';
import { api } from '../../lib/api';
import { formatCurrency, formatMonthLabel, friendlyErrorMessage } from '../../lib/format';
import { DashboardSummary } from '../../types';
import {
  Card,
  CardHeader,
  StatCard,
  Button,
  ProgressBar,
  EmptyState,
  LoadingSkeleton,
  useToast,
} from '../ui';

interface ReportsScreenProps {
  currentMonth: string;
  currency: string;
}

export const ReportsScreen: React.FC<ReportsScreenProps> = ({ currentMonth, currency }) => {
  const { showToast } = useToast();
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [exporting, setExporting] = useState<boolean>(false);

  const loadSummary = useCallback(async () => {
    try {
      setLoading(true);
      const data = await api.getDashboardSummary(currentMonth);
      setSummary(data);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load financial report.'), 'danger');
    } finally {
      setLoading(false);
    }
  }, [currentMonth, showToast]);

  useEffect(() => {
    void loadSummary();
  }, [loadSummary]);

  const handleExportCSV = async () => {
    try {
      setExporting(true);
      const csvString = await api.exportTransactionsCsv({
        month: currentMonth,
        status: 'APPROVED',
      });
      const blob = new Blob([csvString], { type: 'text/csv;charset=utf-8;' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.setAttribute('href', url);
      link.setAttribute('download', `Expense_Report_${currentMonth}.csv`);
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
      showToast(`Exported approved expenses for ${currentMonth} to CSV.`, 'success');
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to export CSV report.'), 'danger');
    } finally {
      setExporting(false);
    }
  };

  if (loading && !summary) {
    return (
      <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
        <LoadingSkeleton className="h-28" />
        <LoadingSkeleton className="h-72" />
      </div>
    );
  }

  const totalTxns =
    summary?.category_breakdown.reduce((sum, cat) => sum + cat.count, 0) || 0;

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* 1. Export Toolbar */}
      <Card>
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
          <div>
            <h3 className="text-base sm:text-lg font-bold text-ink">
              Monthly Statement — {formatMonthLabel(currentMonth)}
            </h3>
            <p className="text-xs text-slate mt-1">
              Includes only approved personal expenses. Pending and ignored entries are excluded from totals and CSV exports.
            </p>
          </div>

          <Button
            variant="primary"
            size="md"
            loading={exporting}
            icon={<Download className="w-4 h-4" />}
            onClick={handleExportCSV}
          >
            Export CSV ({currentMonth})
          </Button>
        </div>
      </Card>

      {/* 2. Report KPIs */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <StatCard
          label="Approved Spend"
          value={formatCurrency(summary?.total_spent || 0, currency)}
          icon={<PieChart className="w-4 h-4" />}
          iconTone="brand"
          footer={
            <span className="text-xs text-slate">
              Across <strong className="text-ink tabular-nums">{totalTxns}</strong> approved transactions
            </span>
          }
        />

        <StatCard
          label="Previous Month"
          value={formatCurrency(summary?.last_month_spent || 0, currency)}
          icon={
            (summary?.delta_amount || 0) > 0 ? (
              <ArrowUpRight className="w-4 h-4" />
            ) : (
              <ArrowDownRight className="w-4 h-4" />
            )
          }
          iconTone={(summary?.delta_amount || 0) > 0 ? 'warning' : 'success'}
          footer={
            <span className="text-xs text-slate tabular-nums">
              Difference:{' '}
              <strong className="text-ink">
                {(summary?.delta_amount || 0) >= 0 ? '+' : '-'}
                {formatCurrency(Math.abs(summary?.delta_amount || 0), currency)}
              </strong>{' '}
              ({summary?.delta_percentage || 0}%)
            </span>
          }
        />

        <StatCard
          label="Top Category"
          value={summary?.category_breakdown[0]?.category || 'None'}
          icon={<PieChart className="w-4 h-4" />}
          iconTone="teal"
          footer={
            <span className="text-xs text-slate tabular-nums">
              {summary?.category_breakdown[0]
                ? `${formatCurrency(summary.category_breakdown[0].spent, currency)} (${
                    summary.category_breakdown[0].percentage
                  }% share)`
                : 'No spending recorded'}
            </span>
          }
        />
      </div>

      {/* 3. Distribution Chart & Category Table */}
      {summary && summary.category_breakdown.length > 0 ? (
        <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
          <Card className="lg:col-span-2">
            <CardHeader
              title="Spending Distribution"
              subtitle="Approved expenditure by category"
              className="mb-4"
            />
            <div className="h-72 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={summary.category_breakdown.slice(0, 8)}
                  layout="vertical"
                  margin={{ top: 5, right: 16, left: 10, bottom: 5 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#E4E7EC" horizontal={false} />
                  <XAxis type="number" tick={{ fontSize: 11, fill: '#667085' }} axisLine={false} tickLine={false} />
                  <YAxis
                    type="category"
                    dataKey="category"
                    width={100}
                    tick={{ fontSize: 11, fill: '#17212B', fontWeight: 600 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip
                    formatter={(val: any) => [formatCurrency(Number(val), currency), 'Spent']}
                    contentStyle={{
                      backgroundColor: '#FFFFFF',
                      borderColor: '#E4E7EC',
                      borderRadius: '12px',
                      fontSize: '12px',
                    }}
                  />
                  <Bar dataKey="spent" fill="#172B4D" radius={[0, 6, 6, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </Card>

          <Card className="lg:col-span-3">
            <CardHeader
              title="Category Spending Breakdown"
              subtitle="Exact totals, share of spend, and transaction counts"
              className="mb-4"
            />
            <div className="overflow-x-auto custom-scrollbar border border-border rounded-xl">
              <table className="w-full text-xs sm:text-sm text-left">
                <thead className="bg-surface-muted border-b border-border text-slate font-semibold text-xs">
                  <tr>
                    <th className="px-4 py-3">Category</th>
                    <th className="px-4 py-3 text-right">Total Spend</th>
                    <th className="px-4 py-3 w-36">Share</th>
                    <th className="px-4 py-3 text-right">Transactions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
                  {summary.category_breakdown.map((cat) => (
                    <tr key={cat.category} className="hover:bg-surface-muted/60">
                      <td className="px-4 py-3 font-semibold text-ink">{cat.category}</td>
                      <td className="px-4 py-3 text-right font-bold text-ink tabular-nums">
                        {formatCurrency(cat.spent, currency)}
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <ProgressBar value={cat.percentage} tone="teal" />
                          <span className="text-xs text-slate font-medium tabular-nums w-11 text-right">
                            {cat.percentage}%
                          </span>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right text-slate tabular-nums">
                        {cat.count}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </div>
      ) : (
        <EmptyState
          icon={<PieChart className="w-6 h-6" />}
          title={`No report data for ${formatMonthLabel(currentMonth)}`}
          description="Once expenses are approved for this month, category breakdowns and CSV exports will appear here."
        />
      )}
    </div>
  );
};
