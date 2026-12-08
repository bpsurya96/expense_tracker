import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Database,
  Search,
  RefreshCw,
  Plus,
  Edit3,
  Trash2,
  Play,
  Table,
  Terminal,
  Check,
  X,
  AlertCircle,
  Key,
  Copy,
  Layers,
  Clock,
  Sparkles,
} from 'lucide-react';
import { api } from '../../lib/api';
import { friendlyErrorMessage } from '../../lib/format';
import { TableMeta, TableColumn, SqlQueryResult } from '../../types';
import { Button, Badge, ConfirmDialog, useToast } from '../ui';

export const DatabaseScreen: React.FC = () => {
  const { showToast } = useToast();
  const [activeTab, setActiveTab] = useState<'browser' | 'sql'>('browser');
  const [tables, setTables] = useState<TableMeta[]>([]);
  const [selectedTable, setSelectedTable] = useState<string>('transactions');
  const [records, setRecords] = useState<Record<string, any>[]>([]);
  const [columns, setColumns] = useState<TableColumn[]>([]);
  const [primaryKey, setPrimaryKey] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [total, setTotal] = useState<number>(0);
  const [page, setPage] = useState<number>(1);
  const [search, setSearch] = useState<string>('');
  const [appliedSearch, setAppliedSearch] = useState<string>('');
  const [pageSize] = useState<number>(15);

  // Modals (pinned header and pinned footer)
  const [isInsertModalOpen, setIsInsertModalOpen] = useState<boolean>(false);
  const [editingRow, setEditingRow] = useState<Record<string, any> | null>(null);
  const [deleteTargetRow, setDeleteTargetRow] = useState<Record<string, any> | null>(null);
  const [formData, setFormData] = useState<Record<string, any>>({});
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionLoading, setActionLoading] = useState<boolean>(false);

  // SQL Console
  const [sqlQuery, setSqlQuery] = useState<string>('SELECT * FROM transactions LIMIT 20;');
  const [sqlResult, setSqlResult] = useState<SqlQueryResult | null>(null);
  const [sqlLoading, setSqlLoading] = useState<boolean>(false);
  const [sqlError, setSqlError] = useState<string | null>(null);
  const [activeTemplate, setActiveTemplate] = useState<string | null>('recent_txns');
  const [copiedNotification, setCopiedNotification] = useState<string | null>(null);

  const queryTextareaRef = useRef<HTMLTextAreaElement>(null);

  const loadTables = useCallback(async () => {
    try {
      const res = await api.getDatabaseTables();
      setTables(res.tables);
      if (!selectedTable && res.tables.length > 0) {
        setSelectedTable(res.tables[0].name);
      }
    } catch (err) {
      console.error('Failed to load database tables:', err);
    }
  }, [selectedTable]);

  useEffect(() => {
    void loadTables();
  }, [loadTables]);

  const loadRecords = useCallback(async () => {
    if (!selectedTable) return;
    try {
      setLoading(true);
      const res = await api.getTableRecords(selectedTable, {
        page,
        page_size: pageSize,
        search: appliedSearch.trim() || undefined,
      });
      setRecords(res.rows);
      setColumns(res.columns);
      setPrimaryKey(res.primary_key);
      setTotal(res.total);
    } catch (err) {
      showToast(friendlyErrorMessage(err, `Failed to load records for ${selectedTable}.`), 'danger');
    } finally {
      setLoading(false);
    }
  }, [selectedTable, page, pageSize, appliedSearch, showToast]);

  useEffect(() => {
    if (activeTab === 'browser') {
      void loadRecords();
    }
  }, [activeTab, loadRecords]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    setAppliedSearch(search.trim());
  };

  const handleClearSearch = () => {
    setSearch('');
    setAppliedSearch('');
    setPage(1);
  };

  const handleConfirmDeleteRow = async () => {
    if (!deleteTargetRow || !primaryKey) return;
    const pkVal = deleteTargetRow[primaryKey];
    try {
      setActionLoading(true);
      await api.deleteRecord(selectedTable, pkVal);
      showToast(`Deleted row (${primaryKey}=${pkVal}) from ${selectedTable}.`, 'success');
      setDeleteTargetRow(null);
      void loadRecords();
      void loadTables();
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to delete record.'), 'danger');
    } finally {
      setActionLoading(false);
    }
  };

  const handleOpenInsert = () => {
    const initial: Record<string, any> = {};
    columns.forEach((col) => {
      if (!col.pk || col.type.toUpperCase() !== 'INTEGER') {
        initial[col.name] = col.dflt_value ? col.dflt_value.replace(/^'|'$/g, '') : '';
      }
    });
    setFormData(initial);
    setActionError(null);
    setIsInsertModalOpen(true);
  };

  const handleOpenEdit = (row: Record<string, any>) => {
    setEditingRow(row);
    setFormData({ ...row });
    setActionError(null);
  };

  const handleSubmitInsert = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setActionLoading(true);
      setActionError(null);
      await api.insertRecord(selectedTable, formData);
      setIsInsertModalOpen(false);
      showToast(`Inserted new record into ${selectedTable}.`, 'success');
      void loadRecords();
      void loadTables();
    } catch (err) {
      setActionError(friendlyErrorMessage(err, 'Failed to insert record.'));
    } finally {
      setActionLoading(false);
    }
  };

  const handleSubmitUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingRow || !primaryKey) return;
    const pkVal = editingRow[primaryKey];
    try {
      setActionLoading(true);
      setActionError(null);
      await api.updateRecord(selectedTable, pkVal, formData);
      setEditingRow(null);
      showToast(`Updated record in ${selectedTable}.`, 'success');
      void loadRecords();
    } catch (err) {
      setActionError(friendlyErrorMessage(err, 'Failed to update record.'));
    } finally {
      setActionLoading(false);
    }
  };

  const runQueryString = async (queryText: string) => {
    const q = queryText.trim();
    if (!q) return;
    try {
      setSqlLoading(true);
      setSqlError(null);
      const res = await api.executeSqlQuery(q);
      setSqlResult(res);
      void loadTables();
    } catch (err) {
      setSqlError(friendlyErrorMessage(err, 'SQL execution failed.'));
      setSqlResult(null);
    } finally {
      setSqlLoading(false);
    }
  };

  const handleRunQuery = () => {
    void runQueryString(sqlQuery);
  };

  const applyTemplate = (templateKey: string, queryStr: string) => {
    setActiveTemplate(templateKey);
    setSqlQuery(queryStr);
    void runQueryString(queryStr);
  };

  const handleCopyResultsCsv = () => {
    if (!sqlResult || !sqlResult.columns || !sqlResult.rows) return;
    const header = sqlResult.columns.join(',');
    const rows = sqlResult.rows.map((r) =>
      sqlResult.columns!
        .map((c) => {
          const val = r[c];
          if (val === null || val === undefined) return '';
          const s = String(val).replace(/"/g, '""');
          return `"${s}"`;
        })
        .join(',')
    );
    const csv = [header, ...rows].join('\n');
    void navigator.clipboard.writeText(csv);
    setCopiedNotification('CSV copied to clipboard!');
    setTimeout(() => setCopiedNotification(null), 2500);
  };

  const totalPages = Math.ceil(total / pageSize) || 1;
  const currentTableMeta = tables.find((t) => t.name === selectedTable);

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* 1. Header Toolbar & Mode Switcher */}
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 bg-surface p-4 sm:p-5 rounded-2xl border border-border shadow-card">
        <div>
          <div className="flex items-center gap-2.5">
            <h3 className="text-base sm:text-lg font-bold text-ink">SQL Studio & Database Manager</h3>
            <Badge tone="success">SQLite WAL Active</Badge>
          </div>
          <p className="text-xs text-slate mt-0.5">
            Inspect tables, edit records, and run SQLite queries directly against your local database.
          </p>
        </div>

        <div className="flex items-center gap-1.5 bg-surface-muted p-1 rounded-xl border border-border shrink-0">
          <button
            type="button"
            onClick={() => setActiveTab('browser')}
            className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition-all ${
              activeTab === 'browser'
                ? 'bg-brand text-white shadow-xs'
                : 'text-slate hover:text-ink'
            }`}
          >
            <Table className="w-4 h-4" />
            <span>Table Browser</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setActiveTab('sql');
              if (!sqlResult) {
                void runQueryString(sqlQuery);
              }
            }}
            className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-semibold transition-all ${
              activeTab === 'sql'
                ? 'bg-action text-white shadow-xs'
                : 'text-slate hover:text-ink'
            }`}
          >
            <Terminal className="w-4 h-4" />
            <span>SQL Console & Runner</span>
          </button>
        </div>
      </div>

      {/* TAB 1: TABLE BROWSER */}
      {activeTab === 'browser' && (
        <div className="space-y-4">
          <div className="bg-surface p-4 rounded-2xl border border-border shadow-card space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs font-semibold text-slate">
              <span className="flex items-center gap-1.5">
                <Layers className="w-3.5 h-3.5 text-accent" />
                <span>Select Table ({tables.length} available)</span>
              </span>
              {currentTableMeta && (
                <span className="text-[11px] font-mono text-slate">
                  {currentTableMeta.row_count} rows • {currentTableMeta.columns.length} columns • PK:{' '}
                  <span className="text-brand font-bold">{currentTableMeta.primary_key || 'None'}</span>
                </span>
              )}
            </div>

            <div className="block sm:hidden">
              <select
                value={selectedTable}
                onChange={(e) => {
                  setSelectedTable(e.target.value);
                  setPage(1);
                  setSearch('');
                  setAppliedSearch('');
                }}
                className="w-full px-3 py-2 rounded-xl border border-border bg-surface-muted text-xs font-semibold text-ink"
              >
                {tables.map((t) => (
                  <option key={t.name} value={t.name}>
                    {t.name} ({t.row_count} rows)
                  </option>
                ))}
              </select>
            </div>

            <div className="hidden sm:flex items-center gap-2 overflow-x-auto pb-1 custom-scrollbar">
              {tables.map((t) => {
                const isSelected = selectedTable === t.name;
                return (
                  <button
                    key={t.name}
                    type="button"
                    onClick={() => {
                      setSelectedTable(t.name);
                      setPage(1);
                      setSearch('');
                      setAppliedSearch('');
                    }}
                    className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-semibold shrink-0 transition-all border ${
                      isSelected
                        ? 'bg-brand text-white border-brand shadow-xs'
                        : 'bg-surface-muted text-slate border-border hover:text-ink'
                    }`}
                  >
                    <Database className="w-3.5 h-3.5" />
                    <span>{t.name}</span>
                    <span
                      className={`px-1.5 py-0.2 rounded-full text-[10px] font-bold tabular-nums ${
                        isSelected ? 'bg-white/20 text-white' : 'bg-border-subtle text-slate'
                      }`}
                    >
                      {t.row_count}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="flex flex-col sm:flex-row justify-between items-stretch sm:items-center gap-3">
            <form onSubmit={handleSearchSubmit} className="flex-1 relative">
              <Search className="w-4 h-4 text-slate absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={`Search records across all columns in ${selectedTable}...`}
                className="w-full pl-10 pr-24 py-2.5 rounded-xl border border-border bg-surface text-xs text-ink focus:outline-none focus:ring-2 focus:ring-accent/20 focus:border-accent shadow-card"
              />
              <div className="absolute right-1.5 top-1/2 -translate-y-1/2 flex items-center gap-1">
                {search && (
                  <button
                    type="button"
                    onClick={handleClearSearch}
                    className="p-1 rounded-lg text-slate hover:bg-surface-muted"
                    title="Clear Search"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
                <button
                  type="submit"
                  className="px-3 py-1 rounded-lg bg-brand text-white text-xs font-semibold hover:bg-brand-hover"
                >
                  Filter
                </button>
              </div>
            </form>

            <div className="flex items-center gap-2 shrink-0 flex-wrap">
              <Button
                variant="outline"
                size="sm"
                onClick={() => void loadRecords()}
                icon={<RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />}
              >
                Refresh
              </Button>

              <Button
                variant="secondary"
                size="sm"
                icon={<Play className="w-3.5 h-3.5 text-action" />}
                onClick={() => {
                  const q = `SELECT * FROM ${selectedTable} LIMIT 25;`;
                  setActiveTab('sql');
                  setSqlQuery(q);
                  void runQueryString(q);
                }}
              >
                Run SQL Query
              </Button>

              <Button
                variant="primary"
                size="sm"
                icon={<Plus className="w-4 h-4" />}
                onClick={handleOpenInsert}
              >
                Insert Record
              </Button>
            </div>
          </div>

          <div className="bg-surface border border-border rounded-2xl shadow-card overflow-hidden">
            {loading ? (
              <div className="p-16 text-center text-xs text-slate flex flex-col items-center justify-center gap-2">
                <RefreshCw className="w-6 h-6 animate-spin text-action" />
                <span>
                  Loading records from <strong className="text-ink">{selectedTable}</strong>...
                </span>
              </div>
            ) : records.length > 0 ? (
              <div className="overflow-x-auto max-h-[600px] custom-scrollbar relative">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-surface-muted sticky top-0 border-b border-border z-20">
                    <tr>
                      <th className="p-3 font-bold text-ink w-24 text-center sticky left-0 bg-surface-muted z-30 border-r border-border">
                        Actions
                      </th>
                      {columns.map((col) => (
                        <th key={col.name} className="p-3 font-bold text-ink whitespace-nowrap">
                          <div className="flex items-center gap-1.5">
                            {col.pk && <Key className="w-3.5 h-3.5 text-warning shrink-0" />}
                            <span>{col.name}</span>
                            <span className="text-[10px] font-normal text-slate uppercase">
                              ({col.type})
                            </span>
                          </div>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border-subtle">
                    {records.map((row, idx) => {
                      const rowPk = primaryKey ? row[primaryKey] : idx;
                      return (
                        <tr key={rowPk} className="hover:bg-surface-muted/60 transition-colors group">
                          <td className="p-2.5 text-center whitespace-nowrap sticky left-0 bg-surface group-hover:bg-surface-muted z-10 border-r border-border">
                            <div className="flex items-center justify-center gap-1">
                              <button
                                type="button"
                                onClick={() => handleOpenEdit(row)}
                                className="p-1.5 rounded-lg text-slate hover:bg-brand-subtle hover:text-brand transition-colors"
                                title="Edit Record"
                              >
                                <Edit3 className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  if (!primaryKey) {
                                    showToast('This table has no primary key defined.', 'warning');
                                    return;
                                  }
                                  setDeleteTargetRow(row);
                                }}
                                className="p-1.5 rounded-lg text-slate hover:bg-danger-bg hover:text-danger transition-colors"
                                title="Delete Record"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </td>

                          {columns.map((col) => {
                            const val = row[col.name];
                            return (
                              <td
                                key={col.name}
                                className="p-3 text-ink max-w-xs truncate font-mono text-[11px]"
                                title={String(val !== null && val !== undefined ? val : '')}
                              >
                                {val === null || val === undefined ? (
                                  <span className="text-muted italic bg-surface-muted px-1.5 py-0.5 rounded text-[10px]">
                                    null
                                  </span>
                                ) : typeof val === 'boolean' ? (
                                  <Badge tone={val ? 'success' : 'danger'}>
                                    {val ? 'true' : 'false'}
                                  </Badge>
                                ) : (
                                  String(val)
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-14 text-center text-xs text-slate space-y-3">
                <Database className="w-8 h-8 text-muted mx-auto" />
                <p>
                  No records found in table <code className="font-bold text-ink">{selectedTable}</code>.
                </p>
                {appliedSearch && (
                  <Button variant="outline" size="sm" onClick={handleClearSearch}>
                    Clear Filter
                  </Button>
                )}
              </div>
            )}

            <div className="p-3.5 border-t border-border bg-surface-muted/60 flex flex-col sm:flex-row justify-between items-center gap-3 text-xs">
              <span className="text-slate">
                Showing <strong className="text-ink">{records.length}</strong> of{' '}
                <strong className="text-ink">{total}</strong> records • Page{' '}
                <strong className="text-ink">{page}</strong> of{' '}
                <strong className="text-ink">{totalPages}</strong>
              </span>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  Previous
                </Button>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </Button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: INTERACTIVE SQL CONSOLE */}
      {activeTab === 'sql' && (
        <div className="space-y-4">
          <div className="bg-surface border border-border rounded-2xl p-4 sm:p-5 shadow-card">
            <div className="flex items-center gap-2 mb-3">
              <Terminal className="w-4 h-4 text-accent" />
              <span className="text-xs font-bold text-ink">SQL Query Editor</span>
              <span className="text-[11px] text-slate">— press Ctrl + Enter to run</span>
            </div>

            <textarea
              ref={queryTextareaRef}
              rows={5}
              value={sqlQuery}
              onChange={(e) => setSqlQuery(e.target.value)}
              onKeyDown={(e) => {
                if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                  e.preventDefault();
                  handleRunQuery();
                }
              }}
              placeholder="Enter SQL (e.g. SELECT * FROM transactions LIMIT 20;)"
              className="w-full font-mono text-xs p-3.5 rounded-xl border border-border bg-surface-muted text-ink focus:outline-none focus:border-accent leading-relaxed mb-3"
            />

            {/* Prominent Run Query Button */}
            <Button
              variant="primary"
              size="lg"
              loading={sqlLoading}
              onClick={handleRunQuery}
              icon={<Play className="w-4 h-4 fill-current" />}
              className="w-full mb-4"
            >
              {sqlLoading ? 'Running Query...' : 'Run Query'}
            </Button>

            <div className="flex items-center justify-between mb-4 pb-3 border-b border-border">
              <span className="flex items-center gap-2 text-xs text-slate">
                <span className="w-2 h-2 rounded-full bg-success inline-block" />
                SQLite Connected
              </span>
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setSqlQuery('');
                  setSqlResult(null);
                  setSqlError(null);
                  setActiveTemplate(null);
                }}
              >
                Clear
              </Button>
            </div>

            {/* Quick Starter Templates */}
            <div className="space-y-2 pt-1">
              <span className="text-slate text-[11px] font-bold flex items-center gap-1.5">
                <Sparkles className="w-3.5 h-3.5 text-accent" />
                <span>Quick Templates (Click to Run)</span>
              </span>
              <div className="flex flex-wrap items-center gap-2">
                {[
                  {
                    key: 'recent_txns',
                    label: 'Recent Transactions',
                    sql: 'SELECT txn_id, transaction_date, merchant, category, final_amount, payment_mode FROM transactions ORDER BY transaction_date DESC LIMIT 15;',
                  },
                  {
                    key: 'cat_totals',
                    label: 'Category Totals',
                    sql: 'SELECT category, count(*) as tx_count, round(sum(final_amount), 2) as total_spent FROM transactions GROUP BY category ORDER BY total_spent DESC;',
                  },
                  {
                    key: 'category_rules',
                    label: 'Category Rules',
                    sql: 'SELECT id, keyword_or_vpa, default_category, enabled, auto_ignore FROM category_rules ORDER BY id DESC;',
                  },
                  {
                    key: 'bill_items',
                    label: 'Receipt Items',
                    sql: 'SELECT item_id, txn_id, normalized_name, category, quantity, unit, line_price FROM bill_items LIMIT 25;',
                  },
                  {
                    key: 'categories',
                    label: 'Categories',
                    sql: 'SELECT category_id, category_name, is_system, is_active FROM categories ORDER BY is_system DESC, category_name ASC;',
                  },
                  {
                    key: 'monthly_budgets',
                    label: 'Monthly Budgets',
                    sql: 'SELECT month_key, budget_amount, notes, updated_at FROM monthly_budgets ORDER BY month_key DESC;',
                  },
                  {
                    key: 'sync_logs',
                    label: 'Sync Logs',
                    sql: 'SELECT id, txn_id, operation, direction, status, error_message, created_at FROM sync_logs ORDER BY id DESC LIMIT 15;',
                  },
                ].map((tpl) => (
                  <button
                    key={tpl.key}
                    type="button"
                    onClick={() => applyTemplate(tpl.key, tpl.sql)}
                    className={`px-3 py-1.5 rounded-xl text-xs font-semibold transition-all border ${
                      activeTemplate === tpl.key
                        ? 'bg-brand text-white border-brand'
                        : 'bg-surface-muted hover:bg-border-subtle text-ink border-border'
                    }`}
                  >
                    {tpl.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Quick Table Select Chips */}
            <div className="pt-3 mt-3 border-t border-border-subtle flex flex-wrap items-center gap-1.5 text-[11px] text-slate">
              <span className="font-bold">Quick Select:</span>
              {tables.map((t) => (
                <button
                  key={t.name}
                  type="button"
                  onClick={() => {
                    const q = `SELECT * FROM ${t.name} LIMIT 25;`;
                    setSqlQuery(q);
                    void runQueryString(q);
                  }}
                  className="px-2 py-0.5 rounded-lg bg-surface-muted hover:bg-border-subtle text-ink font-mono border border-border transition-colors"
                >
                  {t.name}
                </button>
              ))}
            </div>
          </div>

          {sqlError && (
            <div className="p-4 rounded-2xl bg-danger-bg text-danger text-xs font-semibold border border-danger-border flex items-start gap-2">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <div className="flex-1">
                <span className="font-bold">Execution Error:</span> {sqlError}
              </div>
            </div>
          )}

          {sqlResult && (
            <div className="bg-surface border border-border rounded-2xl shadow-card overflow-hidden">
              <div className="p-3.5 border-b border-border bg-surface-muted flex flex-col sm:flex-row justify-between items-start sm:items-center gap-2 text-xs">
                <div className="flex items-center gap-2">
                  <span className="font-bold text-ink flex items-center gap-1.5">
                    <Clock className="w-3.5 h-3.5 text-slate" />
                    {sqlResult.type === 'SELECT'
                      ? `Execution: ${sqlResult.elapsed_ms}ms • ${sqlResult.count} rows returned`
                      : `Execution: ${sqlResult.elapsed_ms}ms • ${sqlResult.rows_affected} rows affected`}
                  </span>
                  <Badge tone="success">SUCCESS</Badge>
                </div>

                {sqlResult.type === 'SELECT' && sqlResult.rows && sqlResult.rows.length > 0 && (
                  <div className="flex items-center gap-2">
                    {copiedNotification && (
                      <span className="text-[11px] font-bold text-success">{copiedNotification}</span>
                    )}
                    <Button
                      variant="outline"
                      size="sm"
                      icon={<Copy className="w-3 h-3" />}
                      onClick={handleCopyResultsCsv}
                    >
                      Copy as CSV
                    </Button>
                  </div>
                )}
              </div>

              {sqlResult.type === 'SELECT' &&
                sqlResult.columns &&
                sqlResult.rows &&
                (sqlResult.rows.length > 0 ? (
                  <div className="overflow-x-auto max-h-[500px] custom-scrollbar">
                    <table className="w-full text-left border-collapse text-xs font-mono">
                      <thead className="bg-surface-muted sticky top-0 border-b border-border z-10">
                        <tr>
                          <th className="p-2.5 font-bold text-slate w-10 text-center border-r border-border">
                            #
                          </th>
                          {sqlResult.columns.map((col) => (
                            <th key={col} className="p-2.5 font-bold text-ink whitespace-nowrap">
                              {col}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border-subtle">
                        {sqlResult.rows.map((r, i) => (
                          <tr key={i} className="hover:bg-surface-muted/60">
                            <td className="p-2.5 text-center text-slate text-[10px] border-r border-border">
                              {i + 1}
                            </td>
                            {sqlResult.columns!.map((col) => {
                              const val = r[col];
                              return (
                                <td key={col} className="p-2.5 text-ink whitespace-nowrap text-[11px]">
                                  {val === null || val === undefined ? (
                                    <span className="text-muted italic bg-surface-muted px-1 rounded text-[10px]">
                                      null
                                    </span>
                                  ) : typeof val === 'boolean' ? (
                                    <Badge tone={val ? 'success' : 'danger'}>
                                      {val ? 'true' : 'false'}
                                    </Badge>
                                  ) : (
                                    String(val)
                                  )}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="p-8 text-center text-xs text-slate">
                    Query completed successfully with <strong>0 rows returned</strong>.
                  </div>
                ))}
            </div>
          )}
        </div>
      )}

      {/* MODAL: INSERT RECORD */}
      {isInsertModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-brand/40 backdrop-blur-xs">
          <div className="bg-surface w-full max-w-2xl rounded-2xl border border-border shadow-modal overflow-hidden flex flex-col max-h-[85vh]">
            <div className="flex items-center justify-between p-4 sm:p-5 border-b border-border bg-surface-muted shrink-0">
              <div>
                <h4 className="font-bold text-ink text-sm">Insert Record into {selectedTable}</h4>
                <p className="text-[11px] text-slate">
                  Timestamps and IDs auto-generate if left blank.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setIsInsertModalOpen(false)}
                className="p-1.5 rounded-lg text-slate hover:bg-border-subtle"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form
              id="insert-record-form"
              onSubmit={handleSubmitInsert}
              className="p-4 sm:p-6 overflow-y-auto space-y-4 custom-scrollbar flex-1"
            >
              {actionError && (
                <div className="p-3 rounded-xl bg-danger-bg text-danger text-xs font-semibold border border-danger-border flex items-center gap-2">
                  <AlertCircle className="w-4 h-4 shrink-0" />
                  <span>{actionError}</span>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {columns.map((col) => {
                  const isAutoPk = col.pk && col.type.toUpperCase() === 'INTEGER';
                  if (isAutoPk) return null;
                  return (
                    <div key={col.name} className="space-y-1">
                      <label className="block text-xs font-semibold text-ink">
                        <span>{col.name}</span>
                        {col.notnull && <span className="text-danger ml-0.5">*</span>}
                        <span className="text-[10px] font-normal text-slate ml-1">({col.type})</span>
                      </label>
                      <input
                        type={
                          col.type.toUpperCase().includes('INT') || col.type.toUpperCase().includes('REAL')
                            ? 'number'
                            : 'text'
                        }
                        step="any"
                        required={col.notnull && !col.dflt_value}
                        value={formData[col.name] !== undefined ? formData[col.name] : ''}
                        onChange={(e) => setFormData({ ...formData, [col.name]: e.target.value })}
                        placeholder={col.dflt_value ? `Default: ${col.dflt_value}` : ''}
                        className="w-full px-3 py-2 rounded-xl border border-border bg-surface text-xs font-medium text-ink focus:outline-none focus:border-accent"
                      />
                    </div>
                  );
                })}
              </div>
            </form>

            <div className="p-4 border-t border-border bg-surface-muted flex justify-end gap-2 shrink-0">
              <Button variant="outline" size="sm" onClick={() => setIsInsertModalOpen(false)}>
                Cancel
              </Button>
              <Button
                type="submit"
                form="insert-record-form"
                variant="primary"
                size="sm"
                loading={actionLoading}
                icon={<Check className="w-4 h-4" />}
              >
                Insert Record
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* MODAL: EDIT RECORD */}
      {editingRow && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-brand/40 backdrop-blur-xs">
          <div className="bg-surface w-full max-w-2xl rounded-2xl border border-border shadow-modal overflow-hidden flex flex-col max-h-[85vh]">
            <div className="flex items-center justify-between p-4 sm:p-5 border-b border-border bg-surface-muted shrink-0">
              <div>
                <h4 className="font-bold text-ink text-sm">Edit Record in {selectedTable}</h4>
                {primaryKey && (
                  <p className="text-[11px] text-slate mt-0.5">
                    Primary Key ({primaryKey}):{' '}
                    <span className="font-mono font-bold text-brand">{editingRow[primaryKey]}</span>
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => setEditingRow(null)}
                className="p-1.5 rounded-lg text-slate hover:bg-border-subtle"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form
              id="edit-record-form"
              onSubmit={handleSubmitUpdate}
              className="p-4 sm:p-6 overflow-y-auto space-y-4 custom-scrollbar flex-1"
            >
              {actionError && (
                <div className="p-3 rounded-xl bg-danger-bg text-danger text-xs font-semibold border border-danger-border flex items-center gap-2">
                  <AlertCircle className="w-4 h-4 shrink-0" />
                  <span>{actionError}</span>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {columns.map((col) => {
                  const isPk = col.pk;
                  return (
                    <div key={col.name} className="space-y-1">
                      <label className="block text-xs font-semibold text-ink">
                        <span>{col.name}</span>
                        {isPk && <span className="text-warning font-bold ml-1">(Primary Key)</span>}
                        <span className="text-[10px] font-normal text-slate ml-1">({col.type})</span>
                      </label>
                      <input
                        type={
                          col.type.toUpperCase().includes('INT') || col.type.toUpperCase().includes('REAL')
                            ? 'number'
                            : 'text'
                        }
                        step="any"
                        disabled={isPk}
                        value={
                          formData[col.name] !== undefined && formData[col.name] !== null
                            ? formData[col.name]
                            : ''
                        }
                        onChange={(e) => setFormData({ ...formData, [col.name]: e.target.value })}
                        className={`w-full px-3 py-2 rounded-xl border border-border text-xs font-medium ${
                          isPk
                            ? 'bg-surface-muted text-slate cursor-not-allowed border-dashed'
                            : 'bg-surface text-ink focus:outline-none focus:border-accent'
                        }`}
                      />
                    </div>
                  );
                })}
              </div>
            </form>

            <div className="p-4 border-t border-border bg-surface-muted flex justify-end gap-2 shrink-0">
              <Button variant="outline" size="sm" onClick={() => setEditingRow(null)}>
                Cancel
              </Button>
              <Button
                type="submit"
                form="edit-record-form"
                variant="primary"
                size="sm"
                loading={actionLoading}
                icon={<Check className="w-4 h-4" />}
              >
                Save Changes
              </Button>
            </div>
          </div>
        </div>
      )}

      <ConfirmDialog
        isOpen={Boolean(deleteTargetRow)}
        title="Delete Database Row"
        description={
          deleteTargetRow && primaryKey
            ? `Are you sure you want to permanently delete row ${primaryKey} = "${deleteTargetRow[primaryKey]}" from ${selectedTable}?`
            : ''
        }
        confirmLabel="Delete Row"
        destructive
        loading={actionLoading}
        onConfirm={handleConfirmDeleteRow}
        onCancel={() => setDeleteTargetRow(null)}
      />
    </div>
  );
};
