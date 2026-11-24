export interface TransactionItem {
  txn_id: string;
  date: string | null;
  amount: number;
  merchant: string;
  category: string;
  payment_mode: string;
  description: string;
  bill_link: string;
  status: string;
  is_spend: boolean;
  parse_check: string;
  has_receipt: boolean;
  month_key: string;
}

export interface LineItem {
  item_id?: string;
  item_name?: string;
  name?: string;
  micro_category?: string;
  category?: string;
  quantity?: number;
  unit?: string;
  line_price?: number;
  price?: number;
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
  raw_sms: string | null;
  user_note: string | null;
  description: string | null;
  bill_link: string | null;
  has_receipt: boolean;
  status: string;
  parse_check: string;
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

export interface DashboardSummary {
  month_key: string;
  total_spent: number;
  last_month_spent: number;
  delta_amount: number;
  delta_percentage: number;
  total_budget: number;
  remaining_budget: number;
  budget_utilization_pct: number;
  pending_count: number;
  category_breakdown: CategoryBreakdown[];
  daily_trend: DailyTrendPoint[];
  recent_transactions: TransactionItem[];
  available_months: string[];
}

export interface CategoryBudget {
  category: string;
  limit: number;
  spent: number;
  remaining: number;
  utilization_pct: number;
  exact_utilization: number;
  status: string;
  color: string;
}

export interface BudgetOverview {
  month_key: string;
  total_budget: number;
  total_spent: number;
  remaining: number;
  overall_utilization_pct: number;
  days_elapsed: number;
  days_remaining: number;
  month_progress_pct: number;
  pace_status: string;
  categories: CategoryBudget[];
}

export interface BackupStatus {
  status: string;
  status_color: string;
  last_backup_time: string;
  active_month: string;
  cloud_destination: string;
  available_db_snapshots: number;
  available_json_snapshots: number;
  available_bill_archives: number;
  active_spreadsheet_id: string;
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
