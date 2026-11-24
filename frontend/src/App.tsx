import React, { useState, useEffect } from 'react';
import { Sidebar } from './components/layout/Sidebar';
import { Header } from './components/layout/Header';
import { MobileNav } from './components/layout/MobileNav';

// Screens
import { DashboardScreen } from './components/screens/DashboardScreen';
import { ExpensesScreen } from './components/screens/ExpensesScreen';
import { InboxScreen } from './components/screens/InboxScreen';
import { AssistantScreen } from './components/screens/AssistantScreen';
import { ReportsScreen } from './components/screens/ReportsScreen';
import { BudgetsScreen } from './components/screens/BudgetsScreen';
import { BackupScreen } from './components/screens/BackupScreen';
import { DatabaseScreen } from './components/screens/DatabaseScreen';
import { SettingsScreen } from './components/screens/SettingsScreen';

// Modals
import { AddExpenseModal } from './components/modals/AddExpenseModal';
import { EditExpenseModal } from './components/modals/EditExpenseModal';
import { ReceiptDrawer } from './components/modals/ReceiptDrawer';

import { api } from './lib/api';
import { DashboardSummary, TransactionDetail, TransactionItem } from './types';

export const App: React.FC = () => {
  const [currentMonthKey] = useState<string>(() => new Date().toISOString().slice(0, 7));
  const [currentTab, setCurrentTab] = useState<string>('dashboard');
  const [selectedMonth, setSelectedMonth] = useState<string>(() => new Date().toISOString().slice(0, 7));
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  // Modals
  const [isAddModalOpen, setIsAddModalOpen] = useState<boolean>(false);
  const [editingTxn, setEditingTxn] = useState<TransactionItem | null>(null);
  const [activeReceiptTxn, setActiveReceiptTxn] = useState<TransactionDetail | null>(null);

  const loadDashboard = async () => {
    try {
      setLoading(true);
      const data = await api.getDashboardSummary(selectedMonth);
      setSummary(data);
    } catch (err) {
      console.error('Failed to load dashboard:', err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDashboard();
  }, [selectedMonth]);

  const handleInspectReceipt = async (txnId: string) => {
    try {
      const detail = await api.getTransactionDetail(txnId);
      setActiveReceiptTxn(detail);
    } catch (err) {
      console.error('Failed to load receipt details:', err);
    }
  };

  const availableMonths = summary?.available_months?.length
    ? summary.available_months
    : [currentMonthKey];

  return (
    <div className="flex bg-cream-100 min-h-screen">
      {/* 1. Desktop Sidebar */}
      <Sidebar
        currentTab={currentTab}
        onSelectTab={setCurrentTab}
        pendingCount={summary?.pending_count || 0}
      />

      {/* 2. Main Body Content Area */}
      <div className="flex-1 flex flex-col min-w-0 pb-16 md:pb-0">
        <Header
          selectedMonth={selectedMonth}
          onSelectMonth={setSelectedMonth}
          availableMonths={availableMonths}
          onOpenAddModal={() => setIsAddModalOpen(true)}
          pendingCount={summary?.pending_count || 0}
          onGoToInbox={() => setCurrentTab('inbox')}
        />

        <main className="flex-1 overflow-y-auto">
          {currentTab === 'dashboard' && (
            <DashboardScreen
              summary={summary}
              loading={loading}
              onGoToExpenses={() => setCurrentTab('expenses')}
              onGoToInbox={() => setCurrentTab('inbox')}
              onInspectReceipt={handleInspectReceipt}
            />
          )}

          {currentTab === 'expenses' && (
            <ExpensesScreen
              onOpenAddModal={() => setIsAddModalOpen(true)}
              onOpenEditModal={(txn) => setEditingTxn(txn)}
              onInspectReceipt={handleInspectReceipt}
            />
          )}

          {currentTab === 'inbox' && (
            <InboxScreen
              onInspectReceipt={handleInspectReceipt}
              onRefreshNeeded={loadDashboard}
            />
          )}

          {currentTab === 'assistant' && <AssistantScreen />}

          {currentTab === 'reports' && <ReportsScreen currentMonth={selectedMonth} />}

          {currentTab === 'budgets' && <BudgetsScreen currentMonth={selectedMonth} />}

          {currentTab === 'backup' && <BackupScreen currentMonth={selectedMonth} />}

          {currentTab === 'database' && <DatabaseScreen />}

          {currentTab === 'settings' && <SettingsScreen />}
        </main>
      </div>

      {/* 3. Mobile Navigation Bottom Bar */}
      <MobileNav
        currentTab={currentTab}
        onSelectTab={setCurrentTab}
        pendingCount={summary?.pending_count || 0}
      />

      {/* 4. Add Expense Modal */}
      <AddExpenseModal
        isOpen={isAddModalOpen}
        onClose={() => setIsAddModalOpen(false)}
        onCreated={() => {
          loadDashboard();
        }}
      />

      {/* 4b. Edit Expense Modal */}
      <EditExpenseModal
        isOpen={!!editingTxn}
        transaction={editingTxn}
        onClose={() => setEditingTxn(null)}
        onUpdated={() => {
          loadDashboard();
        }}
      />

      {/* 5. Receipt Line-Item Drawer */}
      <ReceiptDrawer
        transaction={activeReceiptTxn}
        onClose={() => setActiveReceiptTxn(null)}
      />
    </div>
  );
};

export default App;
