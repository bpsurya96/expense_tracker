/**
 * Frontend Typed API Client
 * Connects to the FastAPI backend at /api/v1
 */

import {
  DashboardSummary,
  TransactionItem,
  TransactionListResponse,
  TransactionDetail,
  InboxItem,
  BudgetOverview,
  BackupStatus,
  SettingsData,
  TableMeta,
  TableRecordsResponse,
  SqlQueryResult,
} from '../types';

const API_BASE = '/api/v1';

async function fetchJson<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
    ...options,
  });

  if (!res.ok) {
    let errMessage = `HTTP ${res.status}: ${res.statusText}`;
    try {
      const errData = await res.json();
      if (errData.detail) {
        errMessage = typeof errData.detail === 'string' ? errData.detail : JSON.stringify(errData.detail);
      }
    } catch {
      // Ignore JSON parse error
    }
    throw new Error(errMessage);
  }

  return res.json();
}

export const api = {
  // Dashboard
  getDashboardSummary: (month?: string) =>
    fetchJson<DashboardSummary>(`${API_BASE}/dashboard/summary${month ? `?month=${encodeURIComponent(month)}` : ''}`),

  // Transactions
  getTransactions: (params?: {
    page?: number;
    page_size?: number;
    status?: string;
    category?: string;
    merchant?: string;
    month?: string;
    search?: string;
    start_date?: string;
    end_date?: string;
  }) => {
    const sp = new URLSearchParams();
    if (params?.page) sp.set('page', String(params.page));
    if (params?.page_size) sp.set('page_size', String(params.page_size));
    if (params?.status) sp.set('status', params.status);
    if (params?.category) sp.set('category', params.category);
    if (params?.merchant) sp.set('merchant', params.merchant);
    if (params?.month) sp.set('month', params.month);
    if (params?.search) sp.set('search', params.search);
    if (params?.start_date) sp.set('start_date', params.start_date);
    if (params?.end_date) sp.set('end_date', params.end_date);
    return fetchJson<TransactionListResponse>(`${API_BASE}/transactions?${sp.toString()}`);
  },

  exportTransactionsCsv: async (params?: {
    status?: string;
    category?: string;
    merchant?: string;
    month?: string;
    search?: string;
  }): Promise<string> => {
    const sp = new URLSearchParams();
    if (params?.status) sp.set('status', params.status);
    if (params?.category) sp.set('category', params.category);
    if (params?.merchant) sp.set('merchant', params.merchant);
    if (params?.month) sp.set('month', params.month);
    if (params?.search) sp.set('search', params.search);
    const res = await fetch(`${API_BASE}/transactions/export?${sp.toString()}`);
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}: ${res.statusText}`);
    }
    return res.text();
  },

  getTransactionDetail: (txnId: string) =>
    fetchJson<TransactionDetail>(`${API_BASE}/transactions/${encodeURIComponent(txnId)}`),

  createTransaction: (data: {
    amount: number;
    merchant: string;
    category: string;
    payment_mode?: string;
    date?: string;
    description?: string;
  }) =>
    fetchJson<TransactionDetail>(`${API_BASE}/transactions`, {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  updateTransaction: (txnId: string, data: Partial<TransactionItem>) =>
    fetchJson<TransactionDetail>(`${API_BASE}/transactions/${encodeURIComponent(txnId)}`, {
      method: 'PUT',
      body: JSON.stringify(data),
    }),

  deleteTransaction: (txnId: string) =>
    fetchJson<{ ok: boolean }>(`${API_BASE}/transactions/${encodeURIComponent(txnId)}`, {
      method: 'DELETE',
    }),

  // Inbox
  getInbox: () =>
    fetchJson<{ items: InboxItem[]; count: number }>(`${API_BASE}/inbox`),

  approveTransaction: (
    txnId: string,
    data?: { category?: string; merchant?: string; final_amount?: number; description?: string }
  ) =>
    fetchJson<{ ok: boolean; transaction: any }>(`${API_BASE}/inbox/${encodeURIComponent(txnId)}/approve`, {
      method: 'POST',
      body: JSON.stringify(data || {}),
    }),

  rejectTransaction: (txnId: string, reason?: string) =>
    fetchJson<{ ok: boolean; transaction: any }>(`${API_BASE}/inbox/${encodeURIComponent(txnId)}/reject`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  // Budgets
  getBudgets: (month?: string) =>
    fetchJson<BudgetOverview>(`${API_BASE}/budgets${month ? `?month=${encodeURIComponent(month)}` : ''}`),

  setBudget: (monthKey: string, category: string, amountLimit: number) =>
    fetchJson<{ id: number; month_key: string; category: string; amount_limit: number }>(`${API_BASE}/budgets`, {
      method: 'POST',
      body: JSON.stringify({ month_key: monthKey, category, amount_limit: amountLimit }),
    }),

  // Backup
  getBackupStatus: () =>
    fetchJson<BackupStatus>(`${API_BASE}/backup/status`),

  triggerBackup: (month?: string, uploadDrive: boolean = true) => {
    const sp = new URLSearchParams();
    if (month) sp.set('month', month);
    sp.set('upload_drive', String(uploadDrive));
    return fetchJson<any>(`${API_BASE}/backup/create?${sp.toString()}`, {
      method: 'POST',
    });
  },

  // Settings
  getSettings: () =>
    fetchJson<SettingsData>(`${API_BASE}/settings`),

  updateSettings: (payload: { currency?: string; ollama_model?: string }) =>
    fetchJson<{ ok: boolean; settings: SettingsData }>(`${API_BASE}/settings`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  // AI Query
  askAI: (question: string) =>
    fetchJson<{
      ok: boolean;
      question: string;
      answer?: string;
      safe_sql?: string;
      result_count?: number;
      rows?: any[];
      chart_rec?: any;
      execution_time_ms?: number;
      error?: string;
    }>(`${API_BASE}/ai/query`, {
      method: 'POST',
      body: JSON.stringify({ question }),
    }),

  // Database & SQL Studio
  getDatabaseTables: () =>
    fetchJson<{ tables: TableMeta[] }>(`${API_BASE}/database/tables`),

  getTableRecords: (
    tableName: string,
    params?: {
      page?: number;
      page_size?: number;
      search?: string;
      sort_by?: string;
      sort_order?: string;
    }
  ) => {
    const sp = new URLSearchParams();
    if (params?.page) sp.set('page', String(params.page));
    if (params?.page_size) sp.set('page_size', String(params.page_size));
    if (params?.search) sp.set('search', params.search);
    if (params?.sort_by) sp.set('sort_by', params.sort_by);
    if (params?.sort_order) sp.set('sort_order', params.sort_order);
    return fetchJson<TableRecordsResponse>(`${API_BASE}/database/tables/${tableName}?${sp.toString()}`);
  },

  insertRecord: (tableName: string, data: Record<string, any>) =>
    fetchJson<{ ok: boolean; message: string; inserted_id: any }>(`${API_BASE}/database/tables/${tableName}`, {
      method: 'POST',
      body: JSON.stringify({ data }),
    }),

  updateRecord: (tableName: string, recordId: string | number, data: Record<string, any>) =>
    fetchJson<{ ok: boolean; message: string; updated_id: any }>(
      `${API_BASE}/database/tables/${tableName}/${encodeURIComponent(String(recordId))}`,
      {
        method: 'PUT',
        body: JSON.stringify({ data }),
      }
    ),

  deleteRecord: (tableName: string, recordId: string | number) =>
    fetchJson<{ ok: boolean; message: string; deleted_id: any }>(
      `${API_BASE}/database/tables/${tableName}/${encodeURIComponent(String(recordId))}`,
      {
        method: 'DELETE',
      }
    ),

  executeSqlQuery: (query: string) =>
    fetchJson<SqlQueryResult>(`${API_BASE}/database/query`, {
      method: 'POST',
      body: JSON.stringify({ query }),
    }),
};
