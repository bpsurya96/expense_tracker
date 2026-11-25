import React, { useState, useEffect, useCallback } from 'react';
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

// Modals & UI
import { AddExpenseModal } from './components/modals/AddExpenseModal';
import { EditExpenseModal } from './components/modals/EditExpenseModal';
import { ReceiptDrawer } from './components/modals/ReceiptDrawer';
import { ToastProvider, useToast } from './components/ui';

import { api } from './lib/api';
import { friendlyErrorMessage } from './lib/format';
import { DashboardSummary, TransactionDetail, TransactionItem } from './types';

const AppContent: React.FC = () => {
  const { showToast } = useToast();
  const [currentMonthKey] = useState<string>(() => new Date().toISOString().slice(0, 7));
  const [currentTab, setCurrentTab] = useState<string>('dashboard');
  const [selectedMonth, setSelectedMonth] = useState<string>(() => new Date().toISOString().slice(0, 7));
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [currency, setCurrency] = useState<string>('₹');
  const [refreshTick, setRefreshTick] = useState<number>(0);

  // Modals
  const [isAddModalOpen, setIsAddModalOpen] = useState<boolean>(false);
  const [editingTxn, setEditingTxn] = useState<TransactionItem | null>(null);
  const [activeReceiptTxn, setActiveReceiptTxn] = useState<TransactionDetail | null>(null);

  const loadDashboard = useCallback(async () => {
    try {
      setLoading(true);
      const data = await api.getDashboardSummary(selectedMonth);
      setSummary(data);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Unable to load dashboard summary.'), 'danger');
    } finally {
      setLoading(false);
    }
  }, [selectedMonth, showToast]);

  const loadSettingsPreference = useCallback(async () => {
    try {
      const s = await api.getSettings();
      if (s?.currency) setCurrency(s.currency);
    } catch (err) {
      console.error('Failed to load currency preference:', err);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  useEffect(() => {
    void loadSettingsPreference();
  }, [loadSettingsPreference]);

  const handleRefreshAll = useCallback(() => {
    setRefreshTick((t) => t + 1);
    void loadDashboard();
  }, [loadDashboard]);

  const handleInspectReceipt = async (txnId: string) => {
    try {
      const detail = await api.getTransactionDetail(txnId);
      setActiveReceiptTxn(detail);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Could not load receipt details.'), 'danger');
    }
  };

  const availableMonths = summary?.available_months?.length
    ? summary.available_months
    : [currentMonthKey];

  return (
    <div className="flex bg-app min-h-screen text-ink">
      {/* 1. Desktop Sidebar */}
      <Sidebar
        currentTab={currentTab}
        onSelectTab={setCurrentTab}
        pendingCount={summary?.pending_count || 0}
      />

      {/* 2. Main Content Shell */}
      <div className="flex-1 flex flex-col min-w-0 pb-20 md:pb-0">
        <Header
          currentTab={currentTab}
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
              currency={currency}
              onGoToExpenses={() => setCurrentTab('expenses')}
              onGoToInbox={() => setCurrentTab('inbox')}
              onGoToBackup={() => setCurrentTab('backup')}
              onGoToBudgets={() => setCurrentTab('budgets')}
              onInspectReceipt={handleInspectReceipt}
              onOpenAddModal={() => setIsAddModalOpen(true)}
            />
          )}

          {currentTab === 'expenses' && (
            <ExpensesScreen
              currency={currency}
              currentMonth={selectedMonth}
              refreshTrigger={refreshTick}
              onOpenAddModal={() => setIsAddModalOpen(true)}
              onOpenEditModal={(txn) => setEditingTxn(txn)}
              onInspectReceipt={handleInspectReceipt}
              onMutated={handleRefreshAll}
            />
          )}

          {currentTab === 'inbox' && (
            <InboxScreen
              currency={currency}
              onInspectReceipt={handleInspectReceipt}
              onRefreshNeeded={handleRefreshAll}
            />
          )}

          {currentTab === 'assistant' && <AssistantScreen currency={currency} />}

          {currentTab === 'reports' && (
            <ReportsScreen currentMonth={selectedMonth} currency={currency} />
          )}

          {currentTab === 'budgets' && (
            <BudgetsScreen currentMonth={selectedMonth} currency={currency} />
          )}

          {currentTab === 'backup' && (
            <BackupScreen currentMonth={selectedMonth} onBackupCompleted={handleRefreshAll} />
          )}

          {currentTab === 'database' && <DatabaseScreen />}

          {currentTab === 'settings' && (
            <SettingsScreen onSettingsSaved={(updated) => setCurrency(updated.currency)} />
          )}
        </main>
      </div>

      {/* 3. Mobile Navigation */}
      <MobileNav
        currentTab={currentTab}
        onSelectTab={setCurrentTab}
        pendingCount={summary?.pending_count || 0}
      />

      {/* 4. Add & Edit Expense Modals */}
      <AddExpenseModal
        isOpen={isAddModalOpen}
        currency={currency}
        onClose={() => setIsAddModalOpen(false)}
        onCreated={handleRefreshAll}
      />

      <EditExpenseModal
        key={editingTxn?.txn_id || 'edit-modal'}
        isOpen={!!editingTxn}
        currency={currency}
        transaction={editingTxn}
        onClose={() => setEditingTxn(null)}
        onUpdated={handleRefreshAll}
      />

      {/* 5. Receipt Line-Item Drawer */}
      <ReceiptDrawer
        transaction={activeReceiptTxn}
        currency={currency}
        onClose={() => setActiveReceiptTxn(null)}
      />
    </div>
  );
};

export const App: React.FC = () => (
  <ToastProvider>
    <AppContent />
  </ToastProvider>
);

export default App;
