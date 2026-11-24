import React, { useState, useEffect, useRef } from 'react';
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
  ChevronDown,
  Layers,
  Clock,
  Sparkles
} from 'lucide-react';
import { api } from '../../lib/api';
import { TableMeta, TableColumn, SqlQueryResult } from '../../types';

export const DatabaseScreen: React.FC = () => {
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
  const [pageSize] = useState<number>(15);

  // Modals (with pinned header and pinned footer)
  const [isInsertModalOpen, setIsInsertModalOpen] = useState<boolean>(false);
  const [editingRow, setEditingRow] = useState<Record<string, any> | null>(null);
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

  // 1. Load available tables
  const loadTables = async () => {
    try {
      const res = await api.getDatabaseTables();
      setTables(res.tables);
      if (!selectedTable && res.tables.length > 0) {
        setSelectedTable(res.tables[0].name);
      }
    } catch (err: any) {
      console.error('Failed to load database tables:', err);
    }
  };

  useEffect(() => {
    loadTables();
  }, []);

  // 2. Load records for selected table
  const loadRecords = async () => {
    if (!selectedTable) return;
    try {
      setLoading(true);
      const res = await api.getTableRecords(selectedTable, {
        page,
        page_size: pageSize,
        search: search.trim() || undefined,
      });
      setRecords(res.rows);
      setColumns(res.columns);
      setPrimaryKey(res.primary_key);
      setTotal(res.total);
    } catch (err: any) {
      console.error(`Failed to load records for ${selectedTable}:`, err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (activeTab === 'browser') {
      loadRecords();
    }
  }, [selectedTable, page, activeTab]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    loadRecords();
  };

  const handleClearSearch = () => {
    setSearch('');
    setPage(1);
    setTimeout(() => {
      loadRecords();
    }, 0);
  };

  // 3. Delete Record
  const handleDeleteRow = async (row: Record<string, any>) => {
    if (!primaryKey) {
      alert('This table does not have a primary key defined.');
      return;
    }
    const pkVal = row[primaryKey];
    if (confirm(`Are you sure you want to delete row where ${primaryKey} = "${pkVal}"?`)) {
      try {
        await api.deleteRecord(selectedTable, pkVal);
        loadRecords();
        loadTables();
      } catch (err: any) {
        alert(err.message || 'Failed to delete record.');
      }
    }
  };

  // 4. Open Insert Modal
  const handleOpenInsert = () => {
    const initial: Record<string, any> = {};
    columns.forEach((col) => {
      // Don't prefill autoincrement integer primary keys
      if (!col.pk || col.type.toUpperCase() !== 'INTEGER') {
        initial[col.name] = col.dflt_value ? col.dflt_value.replace(/^'|'$/g, '') : '';
      }
    });
    setFormData(initial);
    setActionError(null);
    setIsInsertModalOpen(true);
  };

  // 5. Open Edit Modal
  const handleOpenEdit = (row: Record<string, any>) => {
    setEditingRow(row);
    setFormData({ ...row });
    setActionError(null);
  };

  // 6. Submit Insert
  const handleSubmitInsert = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      setActionLoading(true);
      setActionError(null);
      await api.insertRecord(selectedTable, formData);
      setIsInsertModalOpen(false);
      loadRecords();
      loadTables();
    } catch (err: any) {
      setActionError(err.message || 'Failed to insert record.');
    } finally {
      setActionLoading(false);
    }
  };

  // 7. Submit Update
  const handleSubmitUpdate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingRow || !primaryKey) return;
    const pkVal = editingRow[primaryKey];
    try {
      setActionLoading(true);
      setActionError(null);
      await api.updateRecord(selectedTable, pkVal, formData);
      setEditingRow(null);
      loadRecords();
    } catch (err: any) {
      setActionError(err.message || 'Failed to update record.');
    } finally {
      setActionLoading(false);
    }
  };

  // 8. Run SQL Query
  const runQueryString = async (queryText: string) => {
    const q = queryText.trim();
    if (!q) return;
    try {
      setSqlLoading(true);
      setSqlError(null);
      const res = await api.executeSqlQuery(q);
      setSqlResult(res);
      // Reload tables list in case a table was modified or created
      loadTables();
    } catch (err: any) {
      setSqlError(err.message || 'SQL execution failed.');
      setSqlResult(null);
    } finally {
      setSqlLoading(false);
    }
  };

  const handleRunQuery = () => {
    runQueryString(sqlQuery);
  };

  // 9. Quick Templates with Auto-Execute
  const applyTemplate = (templateKey: string, queryStr: string) => {
    setActiveTemplate(templateKey);
    setSqlQuery(queryStr);
    runQueryString(queryStr);
  };

  // 10. Copy Query Results as CSV
  const handleCopyResultsCsv = () => {
    if (!sqlResult || !sqlResult.columns || !sqlResult.rows) return;
    const header = sqlResult.columns.join(',');
    const rows = sqlResult.rows.map((r) =>
      sqlResult.columns!.map((c) => {
        const val = r[c];
        if (val === null || val === undefined) return '';
        const s = String(val).replace(/"/g, '""');
        return `"${s}"`;
      }).join(',')
    );
    const csv = [header, ...rows].join('\n');
    navigator.clipboard.writeText(csv);
    setCopiedNotification('CSV copied to clipboard!');
    setTimeout(() => setCopiedNotification(null), 2500);
  };

  const totalPages = Math.ceil(total / pageSize) || 1;
  const currentTableMeta = tables.find((t) => t.name === selectedTable);

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* ========================================================================= */}
      {/* 1. Header Toolbar & Mode Switcher                                         */}
      {/* ========================================================================= */}
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 bg-surface p-4 sm:p-5 rounded-2xl border border-border shadow-card">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-lg font-bold text-text-main">SQL Studio & Database Manager</h3>
            <span className="flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-sage-50 text-sage-600 border border-sage-500/20">
              <span className="w-1.5 h-1.5 rounded-full bg-sage-500 animate-pulse" />
              SQLite WAL Active
            </span>
          </div>
          <p className="text-xs text-text-muted mt-0.5">
            Full-featured database inspection, real-time CRUD mutations, and SQL query runner on <code className="text-terracotta-600 font-mono font-bold">data/expense_tracker.db</code>
          </p>
        </div>

        {/* View Switcher Tabs */}
        <div className="flex items-center gap-2 bg-cream-200/80 p-1.5 rounded-xl border border-border shrink-0 shadow-inner">
          <button
            onClick={() => setActiveTab('browser')}
            className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
              activeTab === 'browser'
                ? 'bg-surface text-terracotta-600 shadow-card font-extrabold border border-border/50'
                : 'text-text-muted hover:text-text-main hover:bg-cream-100'
            }`}
          >
            <Table className="w-4 h-4" />
            <span>Table Browser</span>
          </button>
          <button
            onClick={() => {
              setActiveTab('sql');
              if (!sqlResult) {
                runQueryString(sqlQuery);
              }
            }}
            className={`flex items-center gap-2 px-4 py-2 rounded-lg text-xs font-bold transition-all cursor-pointer ${
              activeTab === 'sql'
                ? 'bg-terracotta-500 text-white shadow-card font-extrabold'
                : 'text-text-muted hover:text-text-main hover:bg-cream-100'
            }`}
          >
            <Terminal className="w-4 h-4" />
            <span>SQL Console & Runner</span>
          </button>
        </div>
      </div>

      {/* ========================================================================= */}
      {/* TAB 1: TABLE BROWSER & CRUD                                               */}
      {/* ========================================================================= */}
      {activeTab === 'browser' && (
        <div className="space-y-4">
          {/* Quick Table Switcher Bar (Mobile Dropdown + Horizontal Pills) */}
          <div className="bg-surface p-3 rounded-2xl border border-border shadow-card space-y-2">
            <div className="flex items-center justify-between text-xs font-bold text-text-muted px-1">
              <span className="flex items-center gap-1.5">
                <Layers className="w-3.5 h-3.5 text-terracotta-500" />
                <span>Select Table ({tables.length} available)</span>
              </span>
              {currentTableMeta && (
                <span className="text-[11px] font-mono text-text-soft">
                  {currentTableMeta.row_count} rows • {currentTableMeta.columns.length} columns • PK: <span className="text-amber-600 font-bold">{currentTableMeta.primary_key || 'None'}</span>
                </span>
              )}
            </div>

            {/* Mobile Select Dropdown (Ensures options are NEVER hidden on smaller screens) */}
            <div className="block sm:hidden">
              <select
                value={selectedTable}
                onChange={(e) => {
                  setSelectedTable(e.target.value);
                  setPage(1);
                  setSearch('');
                }}
                className="w-full px-3 py-2 rounded-xl border border-border bg-cream-50 text-xs font-bold text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20"
              >
                {tables.map((t) => (
                  <option key={t.name} value={t.name}>
                    {t.name} ({t.row_count} rows)
                  </option>
                ))}
              </select>
            </div>

            {/* Desktop Table Selector Pills */}
            <div className="hidden sm:flex items-center gap-2 overflow-x-auto pb-1 custom-scrollbar">
              {tables.map((t) => {
                const isSelected = selectedTable === t.name;
                return (
                  <button
                    key={t.name}
                    onClick={() => {
                      setSelectedTable(t.name);
                      setPage(1);
                      setSearch('');
                    }}
                    className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-xs font-bold shrink-0 transition-all border ${
                      isSelected
                        ? 'bg-terracotta-500 text-white border-terracotta-600 shadow-card'
                        : 'bg-surface text-text-muted border-border hover:bg-cream-100 hover:text-text-main'
                    }`}
                  >
                    <Database className="w-3.5 h-3.5" />
                    <span>{t.name}</span>
                    <span
                      className={`px-1.5 py-0.2 rounded-full text-[10px] font-bold ${
                        isSelected ? 'bg-white/25 text-white' : 'bg-cream-200 text-text-soft'
                      }`}
                    >
                      {t.row_count}
                    </span>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Table Controls (Search Filter, Insert Record, Refresh) */}
          <div className="flex flex-col sm:flex-row justify-between items-stretch sm:items-center gap-3">
            <form onSubmit={handleSearchSubmit} className="flex-1 relative">
              <Search className="w-4 h-4 text-text-soft absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={`Search records across all columns in ${selectedTable}...`}
                className="w-full pl-9 pr-24 py-2.5 rounded-xl border border-border bg-surface text-xs font-medium text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500 shadow-card"
              />
              <div className="absolute right-1.5 top-1/2 -translate-y-1/2 flex items-center gap-1">
                {search && (
                  <button
                    type="button"
                    onClick={handleClearSearch}
                    className="p-1 rounded-lg text-text-soft hover:bg-cream-200 transition-colors"
                    title="Clear Search"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
                <button
                  type="submit"
                  className="px-3 py-1 rounded-lg bg-cream-200 hover:bg-cream-300 text-xs font-bold text-text-main transition-colors shadow-xs"
                >
                  Filter
                </button>
              </div>
            </form>

            <div className="flex items-center gap-2 shrink-0">
              <button
                onClick={loadRecords}
                className="p-2.5 rounded-xl border border-border bg-surface text-text-muted hover:text-text-main hover:bg-cream-100 transition-colors shadow-card"
                title="Refresh Table Data"
              >
                <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
              </button>

              <button
                onClick={() => {
                  const q = `SELECT * FROM ${selectedTable} LIMIT 25;`;
                  setActiveTab('sql');
                  setSqlQuery(q);
                  runQueryString(q);
                }}
                className="flex items-center gap-1.5 px-3.5 py-2.5 rounded-xl bg-cream-200 hover:bg-cream-300 text-text-main text-xs font-bold shadow-card transition-all cursor-pointer border border-border"
                title="Open and run query in SQL Console"
              >
                <Play className="w-3.5 h-3.5 text-terracotta-600 fill-current" />
                <span>Run SQL Query</span>
              </button>

              <button
                onClick={handleOpenInsert}
                className="flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-terracotta-500 hover:bg-terracotta-600 text-white text-xs font-bold shadow-card transition-all cursor-pointer"
              >
                <Plus className="w-4 h-4" />
                <span>Insert Record</span>
              </button>
            </div>
          </div>

          {/* Interactive Data Grid with STICKY Action Buttons */}
          <div className="bg-surface border border-border rounded-2xl shadow-card overflow-hidden">
            {loading ? (
              <div className="p-16 text-center text-xs text-text-muted flex flex-col items-center justify-center gap-2">
                <RefreshCw className="w-6 h-6 animate-spin text-terracotta-500" />
                <span>Loading records from <strong className="text-text-main">{selectedTable}</strong>...</span>
              </div>
            ) : records.length > 0 ? (
              <div className="overflow-x-auto max-h-[600px] custom-scrollbar relative">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-cream-100/90 sticky top-0 border-b border-border z-20">
                    <tr>
                      {/* Sticky Actions Header (Never hidden during horizontal scroll) */}
                      <th className="p-3 font-bold text-text-main w-24 text-center sticky left-0 bg-cream-100/95 z-30 border-r border-border shadow-xs">
                        Actions
                      </th>
                      {columns.map((col) => (
                        <th key={col.name} className="p-3 font-bold text-text-main whitespace-nowrap">
                          <div className="flex items-center gap-1.5">
                            {col.pk && (
                              <span title="Primary Key">
                                <Key className="w-3.5 h-3.5 text-amber-500 shrink-0" />
                              </span>
                            )}
                            <span className={col.pk ? 'text-amber-700 font-extrabold' : ''}>{col.name}</span>
                            <span className="text-[10px] font-normal text-text-soft uppercase">
                              ({col.type})
                            </span>
                          </div>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {records.map((row, idx) => {
                      const rowPk = primaryKey ? row[primaryKey] : idx;
                      return (
                        <tr key={rowPk} className="hover:bg-cream-50/70 transition-colors group">
                          {/* Sticky Actions Column Cell (Always visible on the left) */}
                          <td className="p-2.5 text-center whitespace-nowrap sticky left-0 bg-surface group-hover:bg-cream-50/90 transition-colors z-10 border-r border-border shadow-xs">
                            <div className="flex items-center justify-center gap-1">
                              <button
                                onClick={() => handleOpenEdit(row)}
                                className="p-1.5 rounded-lg text-text-soft hover:bg-cream-200 hover:text-text-main transition-colors"
                                title="Edit Record"
                              >
                                <Edit3 className="w-3.5 h-3.5 text-terracotta-600" />
                              </button>
                              <button
                                onClick={() => handleDeleteRow(row)}
                                className="p-1.5 rounded-lg text-text-soft hover:bg-crimson-50 hover:text-crimson-600 transition-colors"
                                title="Delete Record"
                              >
                                <Trash2 className="w-3.5 h-3.5 text-crimson-500" />
                              </button>
                            </div>
                          </td>

                          {columns.map((col) => {
                            const val = row[col.name];
                            return (
                              <td
                                key={col.name}
                                className="p-3 text-text-main max-w-xs truncate font-mono text-[11px]"
                                title={String(val !== null && val !== undefined ? val : '')}
                              >
                                {val === null || val === undefined ? (
                                  <span className="text-text-soft italic bg-cream-100/60 px-1.5 py-0.5 rounded text-[10px]">null</span>
                                ) : typeof val === 'boolean' ? (
                                  <span className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${val ? 'bg-sage-50 text-sage-600' : 'bg-crimson-50 text-crimson-600'}`}>
                                    {val ? 'true' : 'false'}
                                  </span>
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
              <div className="p-14 text-center text-xs text-text-muted space-y-3">
                <Database className="w-8 h-8 text-text-soft mx-auto" />
                <p>No records found in table <code className="font-bold text-text-main">{selectedTable}</code>.</p>
                {search && (
                  <button
                    onClick={handleClearSearch}
                    className="px-3 py-1.5 rounded-xl border border-border bg-cream-100 text-xs font-bold text-text-main hover:bg-cream-200 transition-colors"
                  >
                    Clear Filter
                  </button>
                )}
              </div>
            )}

            {/* Pagination Controls */}
            <div className="p-3.5 border-t border-border bg-cream-50/50 flex flex-col sm:flex-row justify-between items-center gap-3 text-xs">
              <span className="text-text-muted">
                Showing <strong className="text-text-main">{records.length}</strong> of <strong className="text-text-main">{total}</strong> records • Page <strong className="text-text-main">{page}</strong> of <strong className="text-text-main">{totalPages}</strong>
              </span>
              <div className="flex items-center gap-2">
                <button
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="px-3 py-1.5 rounded-lg border border-border bg-surface disabled:opacity-40 text-text-main font-semibold hover:bg-cream-100 transition-colors shadow-xs"
                >
                  Previous
                </button>
                <button
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                  className="px-3 py-1.5 rounded-lg border border-border bg-surface disabled:opacity-40 text-text-main font-semibold hover:bg-cream-100 transition-colors shadow-xs"
                >
                  Next
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ========================================================================= */}
      {/* TAB 2: INTERACTIVE SQL CONSOLE                                            */}
      {/* ========================================================================= */}
      {activeTab === 'sql' && (
        <div className="space-y-4">
          <div className="bg-surface border border-border rounded-2xl p-4 sm:p-5 shadow-card space-y-4">
            {/* Console Header & Action Buttons */}
            <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-3">
              <label className="text-xs font-bold text-text-main flex items-center gap-1.5">
                <Terminal className="w-4 h-4 text-terracotta-500" />
                <span>SQL Query Editor</span>
                <span className="text-[10px] font-normal text-text-soft ml-2">Press <kbd className="px-1.5 py-0.5 rounded bg-cream-200 border border-border text-[9px] font-mono font-bold">Ctrl + Enter</kbd> to run</span>
              </label>

              <div className="flex items-center gap-2 w-full sm:w-auto justify-end">
                <button
                  type="button"
                  onClick={() => {
                    setSqlQuery('');
                    setSqlResult(null);
                    setSqlError(null);
                    setActiveTemplate(null);
                  }}
                  className="px-3 py-1.5 rounded-xl border border-border bg-cream-100 hover:bg-cream-200 text-text-muted hover:text-text-main text-xs font-bold transition-colors"
                >
                  Clear
                </button>

                <button
                  onClick={handleRunQuery}
                  disabled={sqlLoading || !sqlQuery.trim()}
                  className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-terracotta-500 hover:bg-terracotta-600 disabled:opacity-50 text-white text-xs font-bold shadow-card transition-all"
                >
                  <Play className={`w-3.5 h-3.5 fill-current ${sqlLoading ? 'animate-spin' : ''}`} />
                  <span>{sqlLoading ? 'Executing...' : 'Run Query'}</span>
                </button>
              </div>
            </div>

            {/* Query Textarea with Ctrl+Enter Hotkey */}
            <div className="relative">
              <textarea
                ref={queryTextareaRef}
                rows={4}
                value={sqlQuery}
                onChange={(e) => setSqlQuery(e.target.value)}
                onKeyDown={(e) => {
                  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                    e.preventDefault();
                    handleRunQuery();
                  }
                }}
                placeholder="Enter SQL statement (e.g. SELECT * FROM transactions LIMIT 20;)..."
                className="w-full font-mono text-xs p-3.5 rounded-xl border border-border bg-cream-50/60 text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500 leading-relaxed"
              />
            </div>

            {/* Primary Action Bar Directly Below Query Textarea */}
            <div className="flex flex-col sm:flex-row justify-between items-stretch sm:items-center gap-3 pt-1 pb-1 border-b border-border/60">
              <div className="flex items-center gap-2 text-xs text-text-muted">
                <span className="flex items-center gap-1.5 font-mono text-[11px] bg-cream-100 text-text-main px-3 py-1.5 rounded-xl border border-border">
                  <span className="w-2 h-2 rounded-full bg-sage-500 animate-pulse" />
                  SQLite Connected
                </span>
                <span className="hidden sm:inline text-text-soft text-[11px]">
                  Shortcut: <kbd className="px-1.5 py-0.5 rounded bg-cream-200 border border-border text-[10px] font-mono font-bold text-text-main">Ctrl + Enter</kbd>
                </span>
              </div>

              <div className="flex items-center gap-2 justify-end">
                <button
                  type="button"
                  onClick={() => {
                    setSqlQuery('');
                    setSqlResult(null);
                    setSqlError(null);
                    setActiveTemplate(null);
                  }}
                  className="px-3.5 py-2.5 rounded-xl border border-border bg-cream-100 hover:bg-cream-200 text-text-muted hover:text-text-main text-xs font-bold transition-colors cursor-pointer"
                >
                  Clear Query
                </button>

                {/* Big, High-Contrast Run Query Button */}
                <button
                  type="button"
                  onClick={handleRunQuery}
                  disabled={sqlLoading || !sqlQuery.trim()}
                  className="flex-1 sm:flex-initial flex items-center justify-center gap-2 px-6 py-2.5 rounded-xl bg-terracotta-500 hover:bg-terracotta-600 disabled:opacity-50 text-white text-xs sm:text-sm font-extrabold shadow-md hover:shadow-lg hover:-translate-y-0.5 active:translate-y-0 transition-all cursor-pointer"
                >
                  <Play className={`w-4 h-4 fill-current ${sqlLoading ? 'animate-spin' : ''}`} />
                  <span>{sqlLoading ? 'Running Query...' : 'Run Query ▶'}</span>
                </button>
              </div>
            </div>

            {/* Quick Starter Templates with Direct Execution */}
            <div className="space-y-1.5 pt-1">
              <span className="text-text-soft text-[11px] font-bold flex items-center gap-1">
                <Sparkles className="w-3 h-3 text-amber-500" />
                <span>Quick Templates (Click to Run):</span>
              </span>
              <div className="flex flex-wrap items-center gap-2">
                <button
                  onClick={() => applyTemplate('recent_txns', 'SELECT txn_id, transaction_date, merchant, category, final_amount, payment_mode FROM transactions ORDER BY transaction_date DESC LIMIT 15;')}
                  className={`px-3 py-1.5 rounded-xl text-xs font-medium transition-all border ${
                    activeTemplate === 'recent_txns'
                      ? 'bg-terracotta-500 text-white border-terracotta-600 shadow-xs font-bold'
                      : 'bg-cream-100 hover:bg-cream-200 text-text-main border-border'
                  }`}
                >
                  Recent Transactions
                </button>

                <button
                  onClick={() => applyTemplate('cat_totals', 'SELECT category, count(*) as tx_count, round(sum(final_amount), 2) as total_spent FROM transactions GROUP BY category ORDER BY total_spent DESC;')}
                  className={`px-3 py-1.5 rounded-xl text-xs font-medium transition-all border ${
                    activeTemplate === 'cat_totals'
                      ? 'bg-terracotta-500 text-white border-terracotta-600 shadow-xs font-bold'
                      : 'bg-cream-100 hover:bg-cream-200 text-text-main border-border'
                  }`}
                >
                  Category Totals
                </button>

                <button
                  onClick={() => applyTemplate('category_rules', 'SELECT id, keyword_or_vpa, default_category, enabled, auto_ignore FROM category_rules ORDER BY id DESC;')}
                  className={`px-3 py-1.5 rounded-xl text-xs font-medium transition-all border ${
                    activeTemplate === 'category_rules'
                      ? 'bg-terracotta-500 text-white border-terracotta-600 shadow-xs font-bold'
                      : 'bg-cream-100 hover:bg-cream-200 text-text-main border-border'
                  }`}
                >
                  Category Rules
                </button>

                <button
                  onClick={() => applyTemplate('bill_items', 'SELECT item_id, txn_id, item_name, quantity, price, total_amount FROM bill_items LIMIT 25;')}
                  className={`px-3 py-1.5 rounded-xl text-xs font-medium transition-all border ${
                    activeTemplate === 'bill_items'
                      ? 'bg-terracotta-500 text-white border-terracotta-600 shadow-xs font-bold'
                      : 'bg-cream-100 hover:bg-cream-200 text-text-main border-border'
                  }`}
                >
                  Micro-Item Bills
                </button>

                <button
                  onClick={() => applyTemplate('sync_logs', 'SELECT id, txn_id, operation, direction, status, error_message, created_at FROM sync_logs ORDER BY id DESC LIMIT 15;')}
                  className={`px-3 py-1.5 rounded-xl text-xs font-medium transition-all border ${
                    activeTemplate === 'sync_logs'
                      ? 'bg-terracotta-500 text-white border-terracotta-600 shadow-xs font-bold'
                      : 'bg-cream-100 hover:bg-cream-200 text-text-main border-border'
                  }`}
                >
                  Sync Logs
                </button>
              </div>
            </div>

            {/* Quick Schema Reference Chips (Insert SELECT into editor) */}
            <div className="pt-2 border-t border-border flex flex-wrap items-center gap-1.5 text-[11px] text-text-muted">
              <span className="font-bold text-text-soft">Quick Select:</span>
              {tables.map((t) => (
                <button
                  key={t.name}
                  onClick={() => {
                    const q = `SELECT * FROM ${t.name} LIMIT 25;`;
                    setSqlQuery(q);
                    runQueryString(q);
                  }}
                  className="px-2 py-0.5 rounded-lg bg-cream-50 hover:bg-cream-200 text-text-main font-mono border border-border/80 transition-colors"
                  title={`Query ${t.name} (${t.row_count} rows)`}
                >
                  {t.name}
                </button>
              ))}
            </div>
          </div>

          {/* SQL Error Banner */}
          {sqlError && (
            <div className="p-4 rounded-2xl bg-crimson-50 text-crimson-600 text-xs font-semibold border border-crimson-100 flex items-start gap-2 shadow-xs">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <div className="flex-1">
                <span className="font-bold">Execution Error:</span> {sqlError}
              </div>
            </div>
          )}

          {/* SQL Result Table View */}
          {sqlResult && (
            <div className="bg-surface border border-border rounded-2xl shadow-card overflow-hidden">
              <div className="p-3.5 border-b border-border bg-cream-100/70 flex flex-col sm:flex-row justify-between items-start sm:items-center gap-2 text-xs">
                <div className="flex items-center gap-2">
                  <span className="font-bold text-text-main flex items-center gap-1.5">
                    <Clock className="w-3.5 h-3.5 text-text-soft" />
                    {sqlResult.type === 'SELECT'
                      ? `Execution: ${sqlResult.elapsed_ms}ms • ${sqlResult.count} rows returned`
                      : `Execution: ${sqlResult.elapsed_ms}ms • ${sqlResult.rows_affected} rows affected`}
                  </span>
                  <span className="text-[10px] font-extrabold text-sage-600 bg-sage-50 px-2 py-0.5 rounded-full border border-sage-500/20">
                    SUCCESS
                  </span>
                </div>

                {sqlResult.type === 'SELECT' && sqlResult.rows && sqlResult.rows.length > 0 && (
                  <div className="flex items-center gap-2">
                    {copiedNotification && (
                      <span className="text-[11px] font-bold text-sage-600 animate-fade-in">
                        {copiedNotification}
                      </span>
                    )}
                    <button
                      onClick={handleCopyResultsCsv}
                      className="flex items-center gap-1 px-2.5 py-1 rounded-lg bg-surface border border-border text-text-muted hover:text-text-main hover:bg-cream-100 text-[11px] font-bold transition-colors shadow-xs"
                    >
                      <Copy className="w-3 h-3" />
                      <span>Copy as CSV</span>
                    </button>
                  </div>
                )}
              </div>

              {sqlResult.type === 'SELECT' && sqlResult.columns && sqlResult.rows && (
                sqlResult.rows.length > 0 ? (
                  <div className="overflow-x-auto max-h-[500px] custom-scrollbar">
                    <table className="w-full text-left border-collapse text-xs font-mono">
                      <thead className="bg-cream-50 sticky top-0 border-b border-border z-10">
                        <tr>
                          <th className="p-2.5 font-bold text-text-soft w-10 text-center border-r border-border bg-cream-50">
                            #
                          </th>
                          {sqlResult.columns.map((col) => (
                            <th key={col} className="p-2.5 font-bold text-text-main whitespace-nowrap">
                              {col}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {sqlResult.rows.map((r, i) => (
                          <tr key={i} className="hover:bg-cream-50/70 transition-colors">
                            <td className="p-2.5 text-center text-text-soft text-[10px] border-r border-border bg-cream-50/30">
                              {i + 1}
                            </td>
                            {sqlResult.columns!.map((col) => {
                              const val = r[col];
                              return (
                                <td key={col} className="p-2.5 text-text-main whitespace-nowrap text-[11px]">
                                  {val === null || val === undefined ? (
                                    <span className="text-text-soft italic bg-cream-100 px-1 rounded text-[10px]">null</span>
                                  ) : typeof val === 'boolean' ? (
                                    <span className={`px-1 rounded text-[10px] font-bold ${val ? 'text-sage-600 bg-sage-50' : 'text-crimson-600 bg-crimson-50'}`}>
                                      {val ? 'true' : 'false'}
                                    </span>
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
                  <div className="p-8 text-center text-xs text-text-muted">
                    Query completed successfully with <strong>0 rows returned</strong>.
                  </div>
                )
              )}
            </div>
          )}
        </div>
      )}

      {/* ========================================================================= */}
      {/* MODAL: INSERT RECORD (PINNED HEADER & PINNED FOOTER)                      */}
      {/* ========================================================================= */}
      {isInsertModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-xs">
          <div className="bg-surface w-full max-w-2xl rounded-2xl border border-border shadow-2xl overflow-hidden flex flex-col max-h-[85vh]">
            {/* 1. Pinned Header */}
            <div className="flex items-center justify-between p-4 sm:p-5 border-b border-border bg-cream-50/60 sticky top-0 z-10 shrink-0">
              <div>
                <h4 className="font-bold text-text-main text-sm">Insert Record into {selectedTable}</h4>
                <p className="text-[11px] text-text-muted">Fill in the fields below. Timestamps & IDs auto-generate if blank.</p>
              </div>
              <button
                onClick={() => setIsInsertModalOpen(false)}
                className="p-1.5 rounded-lg text-text-soft hover:bg-cream-200 transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* 2. Scrollable 2-Column Responsive Body */}
            <form id="insert-record-form" onSubmit={handleSubmitInsert} className="p-4 sm:p-6 overflow-y-auto space-y-4 custom-scrollbar flex-1">
              {actionError && (
                <div className="p-3 rounded-xl bg-crimson-50 text-crimson-600 text-xs font-semibold border border-crimson-100 flex items-center gap-2">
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
                      <label className="block text-xs font-bold text-text-muted">
                        <span>{col.name}</span>
                        {col.notnull && <span className="text-crimson-500 ml-0.5">*</span>}
                        <span className="text-[10px] font-normal text-text-soft ml-1">({col.type})</span>
                      </label>
                      <input
                        type={col.type.toUpperCase().includes('INT') || col.type.toUpperCase().includes('REAL') ? 'number' : 'text'}
                        step="any"
                        required={col.notnull && !col.dflt_value}
                        value={formData[col.name] !== undefined ? formData[col.name] : ''}
                        onChange={(e) =>
                          setFormData({
                            ...formData,
                            [col.name]: e.target.value,
                          })
                        }
                        placeholder={col.dflt_value ? `Default: ${col.dflt_value}` : ''}
                        className="w-full px-3 py-2 rounded-xl border border-border bg-cream-50/40 text-xs font-medium text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500"
                      />
                    </div>
                  );
                })}
              </div>
            </form>

            {/* 3. Pinned Footer (Action buttons are NEVER hidden) */}
            <div className="p-4 border-t border-border bg-cream-50/80 sticky bottom-0 z-10 flex justify-end gap-2 shrink-0">
              <button
                type="button"
                onClick={() => setIsInsertModalOpen(false)}
                className="px-4 py-2 rounded-xl border border-border text-xs font-bold text-text-muted hover:bg-cream-100 transition-colors"
              >
                Cancel
              </button>
              <button
                type="submit"
                form="insert-record-form"
                disabled={actionLoading}
                className="flex items-center gap-1.5 px-5 py-2 rounded-xl bg-terracotta-500 hover:bg-terracotta-600 disabled:opacity-50 text-white text-xs font-bold shadow-card transition-all"
              >
                <Check className="w-4 h-4" />
                <span>{actionLoading ? 'Inserting...' : 'Insert Record'}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {/* ========================================================================= */}
      {/* MODAL: EDIT RECORD (PINNED HEADER & PINNED FOOTER)                        */}
      {/* ========================================================================= */}
      {editingRow && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-xs">
          <div className="bg-surface w-full max-w-2xl rounded-2xl border border-border shadow-2xl overflow-hidden flex flex-col max-h-[85vh]">
            {/* 1. Pinned Header */}
            <div className="flex items-center justify-between p-4 sm:p-5 border-b border-border bg-cream-50/60 sticky top-0 z-10 shrink-0">
              <div>
                <h4 className="font-bold text-text-main text-sm">Edit Record in {selectedTable}</h4>
                {primaryKey && (
                  <p className="text-[11px] text-text-muted mt-0.5">
                    Primary Key ({primaryKey}): <span className="font-mono font-bold text-amber-600">{editingRow[primaryKey]}</span>
                  </p>
                )}
              </div>
              <button
                onClick={() => setEditingRow(null)}
                className="p-1.5 rounded-lg text-text-soft hover:bg-cream-200 transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* 2. Scrollable 2-Column Responsive Body */}
            <form id="edit-record-form" onSubmit={handleSubmitUpdate} className="p-4 sm:p-6 overflow-y-auto space-y-4 custom-scrollbar flex-1">
              {actionError && (
                <div className="p-3 rounded-xl bg-crimson-50 text-crimson-600 text-xs font-semibold border border-crimson-100 flex items-center gap-2">
                  <AlertCircle className="w-4 h-4 shrink-0" />
                  <span>{actionError}</span>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                {columns.map((col) => {
                  const isPk = col.pk;
                  return (
                    <div key={col.name} className="space-y-1">
                      <label className="block text-xs font-bold text-text-muted">
                        <span>{col.name}</span>
                        {isPk && <span className="text-amber-500 font-bold ml-1">(Primary Key)</span>}
                        <span className="text-[10px] font-normal text-text-soft ml-1">({col.type})</span>
                      </label>
                      <input
                        type={col.type.toUpperCase().includes('INT') || col.type.toUpperCase().includes('REAL') ? 'number' : 'text'}
                        step="any"
                        disabled={isPk}
                        value={formData[col.name] !== undefined && formData[col.name] !== null ? formData[col.name] : ''}
                        onChange={(e) =>
                          setFormData({
                            ...formData,
                            [col.name]: e.target.value,
                          })
                        }
                        className={`w-full px-3 py-2 rounded-xl border border-border text-xs font-medium ${
                          isPk
                            ? 'bg-cream-200/50 text-text-soft cursor-not-allowed border-dashed'
                            : 'bg-cream-50/40 text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500'
                        }`}
                      />
                    </div>
                  );
                })}
              </div>
            </form>

            {/* 3. Pinned Footer (Action buttons are NEVER hidden) */}
            <div className="p-4 border-t border-border bg-cream-50/80 sticky bottom-0 z-10 flex justify-end gap-2 shrink-0">
              <button
                type="button"
                onClick={() => setEditingRow(null)}
                className="px-4 py-2 rounded-xl border border-border text-xs font-bold text-text-muted hover:bg-cream-100 transition-colors"
              >
                Cancel
              </button>
              <button
                type="submit"
                form="edit-record-form"
                disabled={actionLoading}
                className="flex items-center gap-1.5 px-5 py-2 rounded-xl bg-terracotta-500 hover:bg-terracotta-600 disabled:opacity-50 text-white text-xs font-bold shadow-card transition-all"
              >
                <Check className="w-4 h-4" />
                <span>{actionLoading ? 'Saving...' : 'Save Changes'}</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
