export interface TransactionItem {
  txn_id: string;
  date: string | null;
  amount: number;
  merchant: string;
  category: string;
  payment_mode: string;
  bank_name?: string | null;
  masked_account?: string | null;
  account_key?: string;
  account_label?: string;
  receipt_fees_total?: number | null;
  receipt_discount_total?: number | null;
  description: string;
  bill_link: string;
  status: string;
  is_spend: boolean;
  parse_check: string;
  has_receipt: boolean;
  month_key: string;
}

export interface TransactionListResponse {
  items: TransactionItem[];
  total: number;
  total_amount: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface LineItem {
  item_id?: string;
  item_name?: string;
  name?: string;
  original_description?: string;
  normalized_name?: string;
  product_id?: string | null;
  brand?: string | null;
  variant?: string | null;
  category?: string;
  category_id?: string | null;
  quantity?: number;
  unit?: string;
  normalized_quantity?: number | null;
  normalized_unit?: string | null;
  unit_price?: number | null;
  original_amount?: number | null;
  item_discount?: number;
  item_tax?: number | null;
  line_price?: number;
  price?: number;
  item_type?: string;
  ai_confidence?: number | null;
  extraction_source?: string;
  uncertain_flag?: boolean;
  verified_by_user?: boolean;
  bill_link?: string;
}

export interface TransactionDetail extends TransactionItem {
  sms_timestamp: string | null;
  sms_amount: number | null;
  bill_amount: number | null;
  user_note: string | null;
  source: string;
  created_at: string;
  approved_at: string | null;
  receipt_id?: string | null;
  receipt_number?: string | null;
  receipt_image_path?: string | null;
  receipt_items_total?: number | null;
  receipt_fees_total?: number | null;
  receipt_discount_total?: number | null;
  receipt_mismatch_amount?: number | null;
  receipt_mismatch_flag?: boolean;
  line_items: LineItem[];
}

export interface InboxItem {
  txn_id: string;
  date: string | null;
  sms_timestamp: string | null;
  sms_amount: number;
  bill_amount: number | null;
  merchant: string;
  category: string;
  payment_mode: string;
  bank_name?: string | null;
  masked_account?: string | null;
  account_key?: string;
  account_label?: string;
  raw_sms: string | null;
  user_note: string | null;
  description: string | null;
  bill_link: string | null;
  has_receipt: boolean;
  status: string;
  parse_check: string;
  receipt_items_total?: number | null;
  receipt_fees_total?: number | null;
  receipt_discount_total?: number | null;
  receipt_mismatch_amount?: number | null;
  receipt_mismatch_flag?: boolean;
  line_items_count: number;
  line_items: LineItem[];
}

export interface CategoryBreakdown {
  category: string;
  spent: number;
  percentage: number;
  count: number;
}

export interface DailyTrendPoint {
  date: string;
  daily_amount: number;
  cumulative_amount: number;
}

export interface BackupStatus {
  status: string;
  status_color: 'sage' | 'amber' | 'crimson' | string;
  last_execution_status: string;
  last_backup_time: string;
  last_successful_backup_time: string;
  last_run_time: string;
  local_backup_status: string;
  db_integrity_status: string;
  drive_backup_status: string;
  receipt_archive_status: string;
  archived_receipts_count: number;
  missing_receipts_count: number;
  available_snapshots_count: number;
  active_month: string;
  cloud_destination: string;
  available_db_snapshots: number;
  available_json_snapshots: number;
  available_bill_archives: number;
  active_spreadsheet_id: string;
  validation_errors: string[];
}

export interface CategoryItem {
  category_id: string;
  category_name: string;
  normalized_name: string;
  is_system: boolean;
  is_active: boolean;
  transaction_count: number;
  item_count: number;
  product_count: number;
  total_spent: number;
  item_spent: number;
  can_delete: boolean;
  created_at: string;
  updated_at: string;
}

export interface CategoriesResponse {
  categories: CategoryItem[];
  active_categories: string[];
  category_names: string[];
}

export interface DashboardProductOverview {
  total_product_spend: number;
  distinct_products: number;
  categories: {
    category: string;
    spent: number;
    percentage: number;
    item_count: number;
    product_count: number;
  }[];
  top_products: {
    product_id: string;
    display_name: string;
    category: string;
    total_spent: number;
    purchase_count: number;
    formatted_quantity: string;
  }[];
}

export interface DashboardPaymentOverview {
  card_spent: number;
  upi_spent: number;
  other_spent: number;
  card_share_pct: number;
  upi_share_pct: number;
  total_saved: number;
  savings_rate_pct: number;
  gst_total: number;
  fees_total: number;
  top_accounts: PaymentAccountBreakdown[];
}

export interface DashboardSummary {
  month_key: string;
  total_spent: number;
  last_month_spent: number;
  delta_amount: number;
  delta_percentage: number;
  total_budget: number;
  is_budget_configured?: boolean;
  is_over_budget?: boolean;
  budget_status?: string;
  remaining_budget: number;
  budget_utilization_pct: number;
  pending_count: number;
  category_breakdown: CategoryBreakdown[];
  daily_trend: DailyTrendPoint[];
  recent_transactions: TransactionItem[];
  available_months: string[];
  data_health?: BackupStatus | null;
  product_overview?: DashboardProductOverview | null;
  payment_overview?: DashboardPaymentOverview | null;
}

export interface BudgetHistoryPoint {
  month_key: string;
  budget_amount: number;
  actual_spent: number;
  remaining_budget: number;
  utilization_pct: number;
  is_exceeded: boolean;
  is_configured: boolean;
  transaction_count: number;
  notes?: string | null;
}

export interface BudgetCategoryBreakdownItem {
  category: string;
  spent: number;
  count: number;
  share_pct: number;
}

export interface BudgetOverview {
  month_key: string;
  currency: string;
  budget_amount: number;
  total_budget: number;
  is_configured: boolean;
  total_spent: number;
  remaining_budget: number;
  remaining: number;
  utilization_pct: number;
  is_exceeded: boolean;
  exceeded_by: number;
  status: string;
  transaction_count: number;
  notes?: string | null;
  category_breakdown: BudgetCategoryBreakdownItem[];
  history: BudgetHistoryPoint[];
}

export interface CurrencyOption {
  symbol: string;
  code: string;
  label: string;
}

export interface RoleResolutionSummary {
  role: string;
  label: string;
  configured_model: string;
  resolved_model: string;
  fallback_model?: string | null;
  default_model: string;
  source: string;
  env_var: string;
  db_key: string;
  required_capability: string;
  description: string;
}

export interface SettingsData {
  currency: string;
  supported_currencies: CurrencyOption[];
  ollama_model: string;
  timezone: string;
  categories: string[];
  ai_config?: {
    ollama_host: string;
    ollama_model: string;
    ollama_chat_model: string;
    ollama_reasoning_model: string;
    ollama_fast_model: string;
    ollama_vision_model: string;
    ollama_embed_model: string;
    ollama_chat_fallback_model?: string;
    ollama_reasoning_fallback_model?: string;
    ollama_fast_fallback_model?: string;
    ollama_vision_fallback_model?: string;
    ollama_num_parallel: number;
    ollama_max_loaded_models: number;
    ollama_timeout_seconds: number;
    ollama_keep_alive: string;
    ollama_context_window: number;
    ollama_max_retries: number;
    enable_vision: boolean;
    enable_embeddings: boolean;
    role_resolutions?: Record<string, RoleResolutionSummary>;
    restart_required_settings?: string[];
  };
  ocr_config?: {
    enable_paddleocr: boolean;
    ocr_device: 'cpu' | 'gpu' | string;
    ocr_model_name: string;
    ocr_timeout_seconds: number;
  };
  receipt_limits?: {
    max_pages: number;
    max_image_dimension: number;
    max_file_size_mb: number;
  };
  integrations: {
    telegram: boolean;
    google_sheets: boolean;
    google_drive: boolean;
    macro_droid: boolean;
    ollama?: boolean;
    paddleocr?: boolean;
  };
}

export interface OllamaRoleStatus {
  role: string;
  label?: string;
  model: string;
  configured_model?: string;
  resolved_model?: string;
  fallback_model?: string | null;
  fallback_installed?: boolean;
  fallback_compatible?: boolean | null;
  source?: string;
  enabled: boolean;
  installed: boolean;
  compatible?: boolean | null;
  required_capability?: string;
  capabilities?: string[];
  compatibility_error?: string | null;
  loaded?: boolean;
  status: string;
  install_command?: string | null;
}

export interface IncompatibleRoleInfo {
  role: string;
  label: string;
  model: string;
  required_capability: string;
  capabilities: string[];
  error?: string | null;
}

export interface OllamaHealthStatus {
  status: string;
  connected: boolean;
  host: string;
  latency_ms: number;
  error?: string | null;
  installed_models: string[];
  running_models: string[];
  roles: {
    main_chat?: OllamaRoleStatus;
    reasoning?: OllamaRoleStatus;
    fast_classifier?: OllamaRoleStatus;
    vision?: OllamaRoleStatus;
    embedding?: OllamaRoleStatus;
    [key: string]: OllamaRoleStatus | undefined;
  };
  missing_install_commands: string[];
  incompatible_roles?: IncompatibleRoleInfo[];
  wsl_windows_gateway_ip?: string | null;
}

export interface OllamaModelTestResponse {
  ok: boolean;
  role: string;
  configured_model: string;
  resolved_model: string;
  elapsed_ms: number;
  error?: string | null;
  error_type?: string | null;
  install_command?: string | null;
  sample_output?: string | null;
  dimensions?: number;
}

export interface AIObservabilitySummary {
  total_calls: number;
  success_count: number;
  failure_count: number;
  avg_duration_ms: number;
  fallback_count: number;
  calls_by_model: {
    model: string;
    calls: number;
    success_count: number;
    failure_count: number;
    avg_duration_ms: number;
    input_tokens?: number;
    output_tokens?: number;
  }[];
  calls_by_role: {
    role: string;
    calls: number;
    success_count: number;
    failure_count: number;
    avg_duration_ms: number;
  }[];
  calls_by_agent: {
    agent_name: string;
    calls: number;
    success_count: number;
    failure_count: number;
    avg_duration_ms: number;
  }[];
  recent_errors: {
    request_id: string;
    agent_name: string;
    model_role: string;
    actual_model_name: string;
    task_type: string;
    error_category?: string | null;
    error_message?: string | null;
    duration_ms: number;
    retry_count: number;
    completed_at: string;
  }[];
}

export interface OcrHealthStatus {
  enabled: boolean;
  available: boolean;
  status: string;
  device: string;
  model_name: string;
  python_path: string;
  paddle_version?: string | null;
  paddleocr_version?: string | null;
  message?: string;
  setup_command?: string | null;
}

export interface SystemResourcesStatus {
  ram_total_gb: number | null;
  ram_available_gb: number | null;
  ram_used_pct: number | null;
  gpu_available: boolean | null;
  gpu_name: string | null;
  gpu_vram_total_mb: number | null;
  gpu_vram_free_mb: number | null;
  gpu_detection_source?: string | null;
  is_wsl?: boolean;
  wsl_windows_gateway_ip?: string | null;
  queue: {
    queued_count: number;
    busy: boolean;
    active_task: string | null;
    active_model: string | null;
    last_success_at: string | null;
    last_error: string | null;
    last_error_at: string | null;
    total_requests: number;
  };
}

export interface SystemStatusResponse {
  ollama: OllamaHealthStatus;
  ocr: OcrHealthStatus;
  resources: SystemResourcesStatus;
  observability?: AIObservabilitySummary;
}

export interface ProductMasterItem {
  product_id: string;
  canonical_name: string;
  variant: string;
  brand: string;
  category: string;
  category_id?: string | null;
  default_unit: string;
  needs_review: boolean;
  total_spent: number;
  purchase_count: number;
  total_quantity: number;
  avg_purchase_price: number;
  last_purchased_at: string | null;
  aliases_count: number;
}

export interface ProductAnalyticsSummaryRow {
  product_id: string;
  product_name: string;
  display_name: string;
  variant: string;
  category: string;
  total_spent: number;
  item_discount_saved?: number;
  purchase_count: number;
  total_quantity: number;
  unit: string;
  formatted_quantity: string;
  avg_purchase_price: number;
  avg_unit_price: number | null;
  min_unit_price?: number | null;
  max_unit_price?: number | null;
  top_merchant: string;
  last_purchased_at: string | null;
}

export interface ProductAnalyticsResponse {
  summary: {
    total_product_spend: number;
    total_item_discounts?: number;
    total_receipt_discounts?: number;
    total_savings?: number;
    discount_by_type?: Record<string, number>;
    distinct_products: number;
    total_items: number;
    unverified_items: number;
    unitemised_transactions: number;
    top_product: ProductAnalyticsSummaryRow | null;
    most_frequent_product: ProductAnalyticsSummaryRow | null;
  };
  products: ProductAnalyticsSummaryRow[];
  most_frequent: ProductAnalyticsSummaryRow[];
  categories: {
    category: string;
    spent: number;
    percentage: number;
    item_count: number;
    product_count: number;
  }[];
  monthly_comparison: {
    months: string[];
    products: {
      product_id: string;
      product_name: string;
      category: string;
      total_spent: number;
      monthly_spend: Record<string, number>;
      monthly_qty: Record<string, number>;
    }[];
  };
  drilldown: {
    category: string;
    spent: number;
    products: {
      product_id: string;
      product_name: string;
      spent: number;
      purchases: number;
      formatted_quantity: string;
    }[];
  }[];
  merchant_comparison: {
    product_id: string;
    product_name: string;
    variant: string;
    unit: string;
    comparable_unit: string;
    merchant: string;
    avg_unit_price: number;
    latest_unit_price: number;
    purchases: number;
    total_qty: number;
    total_spent: number;
    is_best_price: boolean;
  }[];
  filter_options: {
    categories: string[];
    merchants: string[];
    brands: string[];
    sources: string[];
  };
}

export interface ProductHistoryResponse {
  product: {
    product_id: string;
    canonical_name: string;
    variant: string;
    brand: string;
    category: string;
    category_id?: string | null;
    default_unit: string;
    needs_review: boolean;
  };
  stats: {
    total_spent: number;
    purchase_count: number;
    unit_totals: Record<string, number>;
    avg_purchase_price: number;
    avg_unit_price: number;
    latest_unit_price: number;
    latest_price: number;
    min_unit_price: number;
    max_unit_price: number;
  };
  purchases: {
    item_id: string;
    txn_id: string;
    date: string;
    merchant: string;
    original_description: string;
    brand: string;
    variant: string;
    quantity: number;
    unit: string;
    normalized_quantity: number;
    normalized_unit: string;
    unit_price: number;
    line_price: number;
    verified_by_user: boolean;
    bill_link: string;
  }[];
  price_history: {
    date: string;
    merchant: string;
    unit_price: number;
    line_price: number;
    quantity: number;
    unit: string;
  }[];
  merchant_comparison: {
    merchant: string;
    product_name: string;
    variant: string;
    unit: string;
    comparable_unit_label: string;
    avg_unit_price: number;
    latest_unit_price: number;
    latest_date: string;
    purchase_count: number;
    total_qty: number;
    total_spent: number;
  }[];
  aliases: {
    id: number;
    alias_text: string;
    source: string;
    usage_count: number;
  }[];
}

export interface ReceiptMatchCandidate {
  txn_id: string;
  date: string | null;
  merchant: string;
  amount: number;
  category: string;
  status: string;
  source: string;
  has_receipt: boolean;
  match_score: number;
  match_reasons: string[];
}

export interface TableColumn {
  cid: number;
  name: string;
  type: string;
  notnull: boolean;
  dflt_value: any;
  pk: boolean;
}

export interface TableMeta {
  name: string;
  row_count: number;
  primary_key: string | null;
  columns: TableColumn[];
}

export interface TableRecordsResponse {
  table: string;
  columns: TableColumn[];
  primary_key: string | null;
  rows: Record<string, any>[];
  total: number;
  page: number;
  page_size: number;
}

export interface SqlQueryResult {
  ok: boolean;
  type: 'SELECT' | 'MUTATION';
  columns?: string[];
  rows?: Record<string, any>[];
  count?: number;
  rows_affected?: number;
  elapsed_ms: number;
}

export interface PaymentAccountBreakdown {
  account_key: string;
  label: string;
  payment_mode: string;
  bank_name?: string | null;
  masked_account?: string | null;
  txn_count: number;
  total_spent: number;
  share_pct: number;
  avg_txn: number;
  bill_discounts: number;
  item_discounts: number;
  total_saved: number;
  savings_rate_pct: number;
  gst_total: number;
  fees_total: number;
  top_categories: { category: string; spent: number }[];
  top_merchants: { merchant: string; spent: number }[];
}

export interface PaymentModeBreakdown {
  mode: string;
  txn_count: number;
  total_spent: number;
  share_pct: number;
  avg_txn: number;
  bill_discounts: number;
  item_discounts: number;
  total_saved: number;
  savings_rate_pct: number;
  gst_total: number;
  fees_total: number;
}

export interface PaymentAnalyticsBill {
  txn_id: string;
  date: string | null;
  merchant: string;
  category: string;
  payment_mode: string;
  bank_name?: string | null;
  masked_account?: string | null;
  account_key: string;
  account_label: string;
  amount: number;
  bill_amount?: number | null;
  gst_total: number;
  fees_total: number;
  bill_discounts: number;
  item_discounts: number;
  total_saved: number;
  has_receipt: boolean;
  has_adjustments: boolean;
  status: string;
}

export interface PaymentAnalyticsResponse {
  summary: {
    total_spent: number;
    txn_count: number;
    avg_txn: number;
    bill_discounts: number;
    item_discounts: number;
    total_saved: number;
    savings_rate_pct: number;
    gst_total: number;
    fees_total: number;
    taxes_and_fees_total: number;
    card_spent: number;
    upi_spent: number;
    other_spent: number;
    card_share_pct: number;
    upi_share_pct: number;
    top_account: PaymentAccountBreakdown | null;
    top_saving_account: PaymentAccountBreakdown | null;
  };
  mode_breakdown: PaymentModeBreakdown[];
  account_breakdown: PaymentAccountBreakdown[];
  monthly_series: {
    month_key: string;
    Card: number;
    UPI: number;
    Other: number;
    total_spent: number;
    total_saved: number;
    gst_total: number;
    fees_total: number;
    txn_count: number;
  }[];
  daily_series: {
    date: string;
    Card: number;
    UPI: number;
    Other: number;
    total_spent: number;
    total_saved: number;
  }[];
  category_breakdown: {
    category: string;
    spent: number;
    percentage: number;
    count: number;
    total_saved: number;
  }[];
  bills: PaymentAnalyticsBill[];
  filter_options: {
    months: string[];
    payment_modes: string[];
    accounts: {
      account_key: string;
      label: string;
      payment_mode: string;
      bank_name?: string | null;
      masked_account?: string | null;
      total_spent: number;
      txn_count: number;
    }[];
    categories: string[];
  };
}
