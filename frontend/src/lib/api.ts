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
  LineItem,
  BudgetOverview,
  CategoriesResponse,
  CategoryItem,
  BackupStatus,
  SettingsData,
  SystemStatusResponse,
  OllamaHealthStatus,
  OllamaModelTestResponse,
  AIObservabilitySummary,
  OcrHealthStatus,
  TableMeta,
  TableRecordsResponse,
  SqlQueryResult,
  ProductMasterItem,
  ProductAnalyticsResponse,
  ProductHistoryResponse,
  ReceiptMatchCandidate,
  PaymentAnalyticsResponse,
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
    payment_mode?: string;
    account?: string;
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
    if (params?.payment_mode) sp.set('payment_mode', params.payment_mode);
    if (params?.account) sp.set('account', params.account);
    return fetchJson<TransactionListResponse>(`${API_BASE}/transactions?${sp.toString()}`);
  },

  exportTransactionsCsv: async (params?: {
    status?: string;
    category?: string;
    merchant?: string;
    month?: string;
    search?: string;
    payment_mode?: string;
    account?: string;
  }): Promise<string> => {
    const sp = new URLSearchParams();
    if (params?.status) sp.set('status', params.status);
    if (params?.category) sp.set('category', params.category);
    if (params?.merchant) sp.set('merchant', params.merchant);
    if (params?.month) sp.set('month', params.month);
    if (params?.search) sp.set('search', params.search);
    if (params?.payment_mode) sp.set('payment_mode', params.payment_mode);
    if (params?.account) sp.set('account', params.account);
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
    bank_name?: string;
    masked_account?: string;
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

  approveAllBillItems: (txnId: string) =>
    fetchJson<{ ok: boolean; txn_id: string; approved_items_count: number }>(
      `${API_BASE}/inbox/${encodeURIComponent(txnId)}/items/approve-all`,
      { method: 'POST' }
    ),

  parseNoteItems: (txnId: string) =>
    fetchJson<{ ok: boolean; txn_id: string; created_count: number; already_had_items: boolean }>(
      `${API_BASE}/inbox/${encodeURIComponent(txnId)}/items/parse-note`,
      { method: 'POST' }
    ),

  updateBillAdjustments: (
    txnId: string,
    data: { gst: number; fees: number; discount: number }
  ) =>
    fetchJson<{
      ok: boolean;
      txn_id: string;
      bill_amount?: number | null;
      parse_check?: string;
      adjustments: { gst: number; fees: number; discount: number };
      adjustment_items: LineItem[];
      reconciliation: {
        products_total: number;
        fees_total: number;
        discount_total: number;
        items_total: number;
        printed_bill_total: number | null;
        mismatch_amount: number;
        mismatch_flag: boolean;
      };
    }>(`${API_BASE}/inbox/${encodeURIComponent(txnId)}/adjustments`, {
      method: 'PUT',
      body: JSON.stringify(data),
    }),

  rejectTransaction: (txnId: string, reason?: string) =>
    fetchJson<{ ok: boolean; transaction: any }>(`${API_BASE}/inbox/${encodeURIComponent(txnId)}/reject`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  // Overall Monthly Budget
  getBudgets: (month?: string) =>
    fetchJson<BudgetOverview>(`${API_BASE}/budgets${month ? `?month=${encodeURIComponent(month)}` : ''}`),

  setBudget: (monthKey: string, budgetAmount: number, notes?: string) =>
    fetchJson<BudgetOverview & { ok: boolean }>(`${API_BASE}/budgets`, {
      method: 'POST',
      body: JSON.stringify({ month_key: monthKey, budget_amount: budgetAmount, notes }),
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

  // Settings & AI System Health
  getSettings: () =>
    fetchJson<SettingsData>(`${API_BASE}/settings`),

  updateSettings: (payload: {
    currency?: string;
    ollama_model?: string;
    ollama_host?: string;
    ollama_chat_model?: string;
    ollama_reasoning_model?: string;
    ollama_fast_model?: string;
    ollama_vision_model?: string;
    ollama_embed_model?: string;
    ollama_chat_fallback_model?: string;
    ollama_reasoning_fallback_model?: string;
    ollama_fast_fallback_model?: string;
    ollama_vision_fallback_model?: string;
    ollama_timeout_seconds?: number;
    ollama_keep_alive?: string;
    ollama_context_window?: number;
    ollama_max_retries?: number;
    enable_vision?: boolean;
    enable_embeddings?: boolean;
    enable_paddleocr?: boolean;
    ocr_device?: string;
    ocr_model_name?: string;
    receipt_max_pages?: number;
    receipt_max_image_dimension?: number;
    receipt_max_file_size_mb?: number;
  }) =>
    fetchJson<{ ok: boolean; settings: SettingsData }>(`${API_BASE}/settings`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  getSystemStatus: () =>
    fetchJson<SystemStatusResponse>(`${API_BASE}/settings/system-status`),

  getAiObservability: () =>
    fetchJson<AIObservabilitySummary>(`${API_BASE}/settings/ai-observability`),

  testOllamaConnection: (host?: string) =>
    fetchJson<OllamaHealthStatus>(`${API_BASE}/settings/ollama/test`, {
      method: 'POST',
      body: JSON.stringify(host ? { host } : {}),
    }),

  testOllamaRoleModel: (role: string, model?: string, host?: string) =>
    fetchJson<OllamaModelTestResponse>(`${API_BASE}/settings/ollama/test-model`, {
      method: 'POST',
      body: JSON.stringify({ role, model, host }),
    }),

  testPaddleOcr: () =>
    fetchJson<OcrHealthStatus>(`${API_BASE}/settings/ocr/test`, {
      method: 'POST',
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

  // Authoritative Categories
  getCategories: (includeInactive: boolean = true) =>
    fetchJson<CategoriesResponse>(`${API_BASE}/categories?include_inactive=${includeInactive}`),

  createCategory: (categoryName: string) =>
    fetchJson<{ ok: boolean; category: CategoryItem }>(`${API_BASE}/categories`, {
      method: 'POST',
      body: JSON.stringify({ category_name: categoryName }),
    }),

  updateCategory: (
    categoryId: string,
    data: { category_name?: string; is_active?: boolean }
  ) =>
    fetchJson<{ ok: boolean; category: CategoryItem }>(
      `${API_BASE}/categories/${encodeURIComponent(categoryId)}`,
      {
        method: 'PATCH',
        body: JSON.stringify(data),
      }
    ),

  deleteCategory: (categoryId: string, reassignTo?: string) =>
    fetchJson<{ ok: boolean; deleted_category_name: string; reassigned_references: number }>(
      `${API_BASE}/categories/${encodeURIComponent(categoryId)}${
        reassignTo ? `?reassign_to=${encodeURIComponent(reassignTo)}` : ''
      }`,
      { method: 'DELETE' }
    ),

  // Products & Product Analytics
  getProductAnalytics: (params?: {
    start_date?: string;
    end_date?: string;
    month?: string;
    category?: string;
    product?: string;
    merchant?: string;
    brand?: string;
    source?: string;
    include_fees?: boolean;
  }) => {
    const sp = new URLSearchParams();
    if (params?.start_date) sp.set('start_date', params.start_date);
    if (params?.end_date) sp.set('end_date', params.end_date);
    if (params?.month) sp.set('month', params.month);
    if (params?.category) sp.set('category', params.category);
    if (params?.product) sp.set('product', params.product);
    if (params?.merchant) sp.set('merchant', params.merchant);
    if (params?.brand) sp.set('brand', params.brand);
    if (params?.source) sp.set('source', params.source);
    if (params?.include_fees) sp.set('include_fees', 'true');
    return fetchJson<ProductAnalyticsResponse>(`${API_BASE}/products/analytics?${sp.toString()}`);
  },

  getProducts: (params?: { search?: string; category?: string; needs_review?: boolean }) => {
    const sp = new URLSearchParams();
    if (params?.search) sp.set('search', params.search);
    if (params?.category) sp.set('category', params.category);
    if (params?.needs_review !== undefined) sp.set('needs_review', String(params.needs_review));
    return fetchJson<{
      products: ProductMasterItem[];
      count: number;
      categories: string[];
      active_categories: string[];
    }>(`${API_BASE}/products?${sp.toString()}`);
  },

  createProduct: (data: {
    canonical_name: string;
    category: string;
    variant?: string;
    brand?: string;
    default_unit?: string;
  }) =>
    fetchJson<{ ok: boolean; product: ProductMasterItem }>(`${API_BASE}/products`, {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  updateProduct: (
    productId: string,
    data: {
      canonical_name?: string;
      category?: string;
      variant?: string;
      brand?: string;
      default_unit?: string;
      needs_review?: boolean;
    }
  ) =>
    fetchJson<{ ok: boolean; product: ProductMasterItem }>(
      `${API_BASE}/products/${encodeURIComponent(productId)}`,
      {
        method: 'PUT',
        body: JSON.stringify(data),
      }
    ),

  mergeProducts: (sourceProductIds: string[], targetProductId: string) =>
    fetchJson<{ ok: boolean; moved_items: number; moved_aliases: number }>(
      `${API_BASE}/products/merge`,
      {
        method: 'POST',
        body: JSON.stringify({ source_product_ids: sourceProductIds, target_product_id: targetProductId }),
      }
    ),

  getProductHistory: (productId: string, params?: { start_date?: string; end_date?: string }) => {
    const sp = new URLSearchParams();
    if (params?.start_date) sp.set('start_date', params.start_date);
    if (params?.end_date) sp.set('end_date', params.end_date);
    return fetchJson<ProductHistoryResponse>(
      `${API_BASE}/products/${encodeURIComponent(productId)}/history?${sp.toString()}`
    );
  },

  syncProductsToSheets: () =>
    fetchJson<{ ok: boolean; status: string; receipt_items_appended?: number; product_summary_rows?: number; message?: string }>(
      `${API_BASE}/products/sync-sheets`,
      { method: 'POST' }
    ),

  // Receipts & Line Items
  getReceiptMatchCandidates: (params: { merchant: string; amount?: number; receipt_date?: string }) => {
    const sp = new URLSearchParams();
    sp.set('merchant', params.merchant);
    if (params.amount !== undefined) sp.set('amount', String(params.amount));
    if (params.receipt_date) sp.set('receipt_date', params.receipt_date);
    return fetchJson<{ candidates: ReceiptMatchCandidate[] }>(
      `${API_BASE}/receipts/match-candidates?${sp.toString()}`
    );
  },

  ingestReceipt: (data: {
    merchant: string;
    category: string;
    bill_total?: number;
    receipt_date?: string;
    user_note?: string;
    target_txn_id?: string;
    auto_link?: boolean;
    create_if_unmatched?: boolean;
    approve_immediately?: boolean;
    items: {
      name: string;
      category: string;
      qty: number;
      unit: string;
      price: number;
      brand?: string;
      variant?: string;
      item_type?: string;
    }[];
  }) =>
    fetchJson<any>(`${API_BASE}/receipts/ingest`, {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  uploadReceiptImage: async (formData: FormData) => {
    const res = await fetch(`${API_BASE}/receipts/upload`, {
      method: 'POST',
      body: formData,
    });
    if (!res.ok) {
      let msg = `HTTP ${res.status}: ${res.statusText}`;
      try {
        const d = await res.json();
        if (d.detail) msg = String(d.detail);
      } catch {
        // ignore
      }
      throw new Error(msg);
    }
    return res.json();
  },

  extractReceiptPreview: async (formData: FormData) => {
    const res = await fetch(`${API_BASE}/receipts/extract-preview`, {
      method: 'POST',
      body: formData,
    });
    if (!res.ok) {
      let msg = `HTTP ${res.status}: ${res.statusText}`;
      try {
        const d = await res.json();
        if (d.detail) msg = String(d.detail);
      } catch {
        // ignore
      }
      throw new Error(msg);
    }
    return res.json();
  },

  confirmReceipt: (receiptId: string, payload: Record<string, any>) =>
    fetchJson<any>(`${API_BASE}/receipts/${encodeURIComponent(receiptId)}/confirm`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  rejectReceipt: (receiptId: string, reason?: string) =>
    fetchJson<any>(
      `${API_BASE}/receipts/${encodeURIComponent(receiptId)}/reject${
        reason ? `?reason=${encodeURIComponent(reason)}` : ''
      }`,
      { method: 'POST' }
    ),

  getReceiptRecordDetail: (receiptId: string) =>
    fetchJson<any>(`${API_BASE}/receipts/${encodeURIComponent(receiptId)}`),

  updateReceiptItem: (
    itemId: string,
    data: {
      item_name?: string;
      normalized_name?: string;
      category?: string;
      brand?: string;
      variant?: string;
      quantity?: number;
      unit?: string;
      line_price?: number;
      item_type?: string;
      verified_by_user?: boolean;
      save_alias?: boolean;
    }
  ) =>
    fetchJson<{ ok: boolean; item: any }>(
      `${API_BASE}/receipts/items/${encodeURIComponent(itemId)}`,
      {
        method: 'PUT',
        body: JSON.stringify(data),
      }
    ),

  addTransactionItem: (
    txnId: string,
    data: {
      name: string;
      category: string;
      qty: number;
      unit: string;
      price: number;
      brand?: string;
      variant?: string;
      item_type?: string;
    }
  ) =>
    fetchJson<any>(`${API_BASE}/receipts/transactions/${encodeURIComponent(txnId)}/items`, {
      method: 'POST',
      body: JSON.stringify(data),
    }),

  deleteReceiptItem: (itemId: string) =>
    fetchJson<{ ok: boolean; reconciliation: any }>(
      `${API_BASE}/receipts/items/${encodeURIComponent(itemId)}`,
      { method: 'DELETE' }
    ),

  // Payment Mode / Card & UPI Analytics
  getPaymentAnalytics: (params?: {
    month?: string;
    start_date?: string;
    end_date?: string;
    payment_mode?: string;
    account?: string;
    category?: string;
    status?: string;
  }) => {
    const sp = new URLSearchParams();
    if (params?.month) sp.set('month', params.month);
    if (params?.start_date) sp.set('start_date', params.start_date);
    if (params?.end_date) sp.set('end_date', params.end_date);
    if (params?.payment_mode) sp.set('payment_mode', params.payment_mode);
    if (params?.account) sp.set('account', params.account);
    if (params?.category) sp.set('category', params.category);
    if (params?.status) sp.set('status', params.status);
    return fetchJson<PaymentAnalyticsResponse>(`${API_BASE}/payment-analytics?${sp.toString()}`);
  },
};
