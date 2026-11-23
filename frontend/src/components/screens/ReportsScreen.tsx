import React, { useState, useEffect } from 'react';
import { Download, PieChart, FileText, Calendar, Filter } from 'lucide-react';
import { api } from '../../lib/api';
import { DashboardSummary } from '../../types';

interface ReportsScreenProps {
  currentMonth: string;
}

export const ReportsScreen: React.FC<ReportsScreenProps> = ({ currentMonth }) => {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  useEffect(() => {
    const load = async () => {
      try {
        setLoading(true);
        const data = await api.getDashboardSummary(currentMonth);
        setSummary(data);
      } catch (err) {
        console.error(err);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [currentMonth]);

  const handleExportCSV = async () => {
    try {
      const data = await api.getTransactions({ page_size: 1000, month: currentMonth });
      const csvRows = [
        ['Transaction ID', 'Date', 'Amount', 'Merchant', 'Category', 'Payment Mode', 'Status', 'Description'],
        ...data.items.map((i) => [
          i.txn_id,
          i.date || '',
          i.amount,
          `"${i.merchant}"`,
          `"${i.category}"`,
          i.payment_mode,
          i.status,
          `"${i.description || ''}"`,
        ]),
      ];
      const csvString = csvRows.map((e) => e.join(',')).join('\n');
      const blob = new Blob([csvString], { type: 'text/csv;charset=utf-8;' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.setAttribute('href', url);
      link.setAttribute('download', `Expense_Report_${currentMonth}.csv`);
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    } catch (err) {
      alert('Failed to export CSV');
    }
  };

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* Header Toolbar */}
      <div className="bg-surface p-6 rounded-2xl border border-border shadow-card flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
        <div>
          <h3 className="text-lg font-bold text-text-main">Financial Reports & Exports</h3>
          <p className="text-xs text-text-muted mt-1">
            Export transaction ledgers, analyze category rankings, and download summaries.
          </p>
        </div>

        <button
          onClick={handleExportCSV}
          className="flex items-center gap-2 px-4 py-2 rounded-xl text-xs font-bold bg-terracotta-500 hover:bg-terracotta-600 text-white shadow-card transition-colors"
        >
          <Download className="w-4 h-4" />
          <span>Export to CSV ({currentMonth})</span>
        </button>
      </div>

      {/* Category Breakdown Table */}
      <div className="bg-surface p-6 rounded-2xl border border-border shadow-card space-y-4">
        <h4 className="font-bold text-text-main text-base">Category Spending Summary</h4>
        <div className="overflow-x-auto custom-scrollbar border border-border rounded-xl">
          <table className="w-full text-xs text-left">
            <thead className="bg-cream-100 font-bold border-b border-border text-text-muted">
              <tr>
                <th className="p-3">Category</th>
                <th className="p-3">Total Spend (INR)</th>
                <th className="p-3">Share of Total</th>
                <th className="p-3">Transactions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {summary?.category_breakdown.map((cat) => (
                <tr key={cat.category} className="hover:bg-cream-50 font-medium">
                  <td className="p-3 font-bold text-text-main">{cat.category}</td>
                  <td className="p-3 font-extrabold text-text-main">₹{cat.spent.toFixed(2)}</td>
                  <td className="p-3 text-text-muted">{cat.percentage}%</td>
                  <td className="p-3 text-text-muted">{cat.count} txns</td>
                </tr>
              ))}
              {(!summary || summary.category_breakdown.length === 0) && (
                <tr>
                  <td colSpan={4} className="p-6 text-center text-text-soft">
                    No data recorded for this month
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
