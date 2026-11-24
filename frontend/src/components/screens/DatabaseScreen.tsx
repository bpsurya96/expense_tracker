import React, { useState, useEffect } from 'react';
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
  Key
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
  const [pageSize] = useState<number>(25);

  // Modals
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
      // Don't prefill autoincrement primary keys
      if (!col.pk || col.type.toUpperCase() !== 'INTEGER') {
        initial[col.name] = '';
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
  const handleRunQuery = async () => {
    if (!sqlQuery.trim()) return;
    try {
      setSqlLoading(true);
      setSqlError(null);
      const res = await api.executeSqlQuery(sqlQuery.trim());
      setSqlResult(res);
      // Reload tables in case a table was created or altered
      loadTables();
    } catch (err: any) {
      setSqlError(err.message || 'SQL execution failed.');
      setSqlResult(null);
    } finally {
      setSqlLoading(false);
    }
  };

  const totalPages = Math.ceil(total / pageSize) || 1;

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
      {/* 1. Header Toolbar */}
      <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4 bg-surface p-4 sm:p-5 rounded-2xl border border-border shadow-card">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="text-lg font-bold text-text-main">SQL Studio & Database Manager</h3>
            <span className="flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-sage-50 text-sage-600 border border-sage-500/20">
              <span className="w-1.5 h-1.5 rounded-full bg-sage-500 animate-pulse" />
              SQLite WAL
            </span>
          </div>
          <p className="text-xs text-text-muted mt-0.5">
            Direct real-time CRUD management and query runner on <code className="text-terracotta-600 font-mono">data/expense_tracker.db</code>
          </p>
        </div>

        {/* View Switcher Tabs */}
        <div className="flex items-center gap-1.5 bg-cream-200/80 p-1 rounded-xl border border-border shrink-0">
          <button
            onClick={() => setActiveTab('browser')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all ${
              activeTab === 'browser'
                ? 'bg-surface text-terracotta-600 shadow-xs'
                : 'text-text-muted hover:text-text-main'
            }`}
          >
            <Table className="w-3.5 h-3.5" />
            <span>Table Browser</span>
          </button>
          <button
            onClick={() => setActiveTab('sql')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all ${
              activeTab === 'sql'
                ? 'bg-surface text-terracotta-600 shadow-xs'
                : 'text-text-muted hover:text-text-main'
            }`}
          >
            <Terminal className="w-3.5 h-3.5" />
            <span>SQL Console</span>
          </button>
        </div>
      </div>

      {/* ========================================================================= */}
      {/* TAB 1: TABLE BROWSER & CRUD                                               */}
      {/* ========================================================================= */}
      {activeTab === 'browser' && (
        <div className="space-y-4">
          {/* Table Selector Pills */}
          <div className="flex items-center gap-2 overflow-x-auto pb-1 custom-scrollbar">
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
                    className={`px-1.5 py-0.2 rounded-full text-[10px] ${
                      isSelected ? 'bg-white/20 text-white' : 'bg-cream-200 text-text-soft'
                    }`}
                  >
                    {t.row_count}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Table Controls (Search, Insert, Refresh) */}
          <div className="flex flex-col sm:flex-row justify-between items-stretch sm:items-center gap-3">
            <form onSubmit={handleSearchSubmit} className="flex-1 relative">
              <Search className="w-4 h-4 text-text-soft absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={`Search records in ${selectedTable}...`}
                className="w-full pl-9 pr-20 py-2.5 rounded-xl border border-border bg-surface text-xs font-medium text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500 shadow-card"
              />
              <button
                type="submit"
                className="absolute right-2 top-1/2 -translate-y-1/2 px-3 py-1 rounded-lg bg-cream-200 hover:bg-cream-300 text-xs font-bold text-text-main transition-colors"
              >
                Filter
              </button>
            </form>

            <div className="flex items-center gap-2 shrink-0">
              <button
                onClick={loadRecords}
                className="p-2.5 rounded-xl border border-border bg-surface text-text-muted hover:text-text-main hover:bg-cream-100 transition-colors shadow-card"
                title="Refresh Table"
              >
                <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
              </button>

              <button
                onClick={handleOpenInsert}
                className="flex items-center gap-1.5 px-4 py-2.5 rounded-xl bg-terracotta-500 hover:bg-terracotta-600 text-white text-xs font-bold shadow-card transition-all"
              >
                <Plus className="w-4 h-4" />
                <span>Insert Record</span>
              </button>
            </div>
          </div>

          {/* Interactive Data Grid */}
          <div className="bg-surface border border-border rounded-2xl shadow-card overflow-hidden">
            {loading ? (
              <div className="p-16 text-center text-xs text-text-muted">Loading records from {selectedTable}...</div>
            ) : records.length > 0 ? (
              <div className="overflow-x-auto max-h-[600px] custom-scrollbar">
                <table className="w-full text-left border-collapse text-xs">
                  <thead className="bg-cream-100/80 sticky top-0 border-b border-border z-10">
                    <tr>
                      <th className="p-3 font-bold text-text-muted w-24 text-center">Actions</th>
                      {columns.map((col) => (
                        <th key={col.name} className="p-3 font-bold text-text-main whitespace-nowrap">
                          <div className="flex items-center gap-1.5">
                            {col.pk && (
                              <span title="Primary Key">
                                <Key className="w-3 h-3 text-amber-500 shrink-0" />
                              </span>
                            )}
                            <span>{col.name}</span>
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
                        <tr key={rowPk} className="hover:bg-cream-50/70 transition-colors">
                          <td className="p-3 text-center whitespace-nowrap">
                            <div className="flex items-center justify-center gap-1">
                              <button
                                onClick={() => handleOpenEdit(row)}
                                className="p-1.5 rounded-lg text-text-soft hover:bg-cream-200 hover:text-text-main transition-colors"
                                title="Edit Record"
                              >
                                <Edit3 className="w-3.5 h-3.5" />
                              </button>
                              <button
                                onClick={() => handleDeleteRow(row)}
                                className="p-1.5 rounded-lg text-text-soft hover:bg-crimson-50 hover:text-crimson-600 transition-colors"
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
                                className="p-3 text-text-main max-w-xs truncate font-mono text-[11px]"
                                title={String(val !== null && val !== undefined ? val : '')}
                              >
                                {val === null || val === undefined ? (
                                  <span className="text-text-soft italic">null</span>
                                ) : typeof val === 'boolean' ? (
                                  val ? 'true' : 'false'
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
              <div className="p-12 text-center text-xs text-text-muted">
                No records found in table <code className="font-bold">{selectedTable}</code>.
              </div>
            )}

            {/* Pagination Controls */}
            <div className="p-3.5 border-t border-border bg-cream-50/40 flex justify-between items-center text-xs">
              <span className="text-text-muted">
                Showing {records.length} of {total} records • Page {page} of {totalPages}
              </span>
              <div className="flex items-center gap-2">
                <button
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                  className="px-3 py-1.5 rounded-lg border border-border bg-surface disabled:opacity-40 text-text-main font-semibold hover:bg-cream-100 transition-colors"
                >
                  Previous
                </button>
                <button
                  disabled={page >= totalPages}
                  onClick={() => setPage((p) => p + 1)}
                  className="px-3 py-1.5 rounded-lg border border-border bg-surface disabled:opacity-40 text-text-main font-semibold hover:bg-cream-100 transition-colors"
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
          <div className="bg-surface border border-border rounded-2xl p-4 sm:p-5 shadow-card space-y-3">
            <div className="flex items-center justify-between">
              <label className="text-xs font-bold text-text-main flex items-center gap-1.5">
                <Terminal className="w-4 h-4 text-terracotta-500" />
                <span>SQL Query Editor</span>
              </label>

              <button
                onClick={handleRunQuery}
                disabled={sqlLoading}
                className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-terracotta-500 hover:bg-terracotta-600 disabled:opacity-50 text-white text-xs font-bold shadow-card transition-all"
              >
                <Play className="w-3.5 h-3.5 fill-current" />
                <span>{sqlLoading ? 'Executing...' : 'Execute Query'}</span>
              </button>
            </div>

            {/* Query Textarea */}
            <textarea
              rows={4}
              value={sqlQuery}
              onChange={(e) => setSqlQuery(e.target.value)}
              placeholder="Enter SELECT, UPDATE, INSERT, or DELETE query..."
              className="w-full font-mono text-xs p-3.5 rounded-xl border border-border bg-cream-50/50 text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500"
            />

            {/* Starter Query Chips */}
            <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
              <span className="text-text-soft text-[11px] font-bold">Quick Templates:</span>
              <button
                onClick={() => setSqlQuery('SELECT * FROM transactions ORDER BY transaction_date DESC LIMIT 10;')}
                className="px-2.5 py-1 rounded-lg bg-cream-200/80 hover:bg-cream-300 text-text-muted text-[11px] font-mono transition-colors"
              >
                Recent Transactions
              </button>
              <button
                onClick={() => setSqlQuery('SELECT category, count(*) as count, sum(final_amount) as total FROM transactions GROUP BY category;')}
                className="px-2.5 py-1 rounded-lg bg-cream-200/80 hover:bg-cream-300 text-text-muted text-[11px] font-mono transition-colors"
              >
                Category Totals
              </button>
              <button
                onClick={() => setSqlQuery('SELECT * FROM category_rules;')}
                className="px-2.5 py-1 rounded-lg bg-cream-200/80 hover:bg-cream-300 text-text-muted text-[11px] font-mono transition-colors"
              >
                Category Rules
              </button>
              <button
                onClick={() => setSqlQuery('SELECT * FROM bill_items LIMIT 20;')}
                className="px-2.5 py-1 rounded-lg bg-cream-200/80 hover:bg-cream-300 text-text-muted text-[11px] font-mono transition-colors"
              >
                Micro-Item Bills
              </button>
            </div>
          </div>

          {/* SQL Error Banner */}
          {sqlError && (
            <div className="p-4 rounded-2xl bg-crimson-50 text-crimson-600 text-xs font-semibold border border-crimson-100 flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{sqlError}</span>
            </div>
          )}

          {/* SQL Result Table */}
          {sqlResult && (
            <div className="bg-surface border border-border rounded-2xl shadow-card overflow-hidden">
              <div className="p-3.5 border-b border-border bg-cream-100/60 flex justify-between items-center text-xs">
                <span className="font-bold text-text-main">
                  {sqlResult.type === 'SELECT'
                    ? `Query executed in ${sqlResult.elapsed_ms}ms (${sqlResult.count} rows returned)`
                    : `Query executed in ${sqlResult.elapsed_ms}ms (${sqlResult.rows_affected} rows affected)`}
                </span>
                <span className="text-[11px] font-bold text-sage-600 bg-sage-50 px-2.5 py-0.5 rounded-full border border-sage-500/20">
                  SUCCESS
                </span>
              </div>

              {sqlResult.type === 'SELECT' && sqlResult.columns && sqlResult.rows && (
                <div className="overflow-x-auto max-h-[500px] custom-scrollbar">
                  <table className="w-full text-left border-collapse text-xs font-mono">
                    <thead className="bg-cream-50 sticky top-0 border-b border-border">
                      <tr>
                        {sqlResult.columns.map((col) => (
                          <th key={col} className="p-3 font-bold text-text-main whitespace-nowrap">
                            {col}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {sqlResult.rows.map((r, i) => (
                        <tr key={i} className="hover:bg-cream-50/50">
                          {sqlResult.columns!.map((col) => (
                            <td key={col} className="p-3 text-text-main whitespace-nowrap text-[11px]">
                              {String(r[col] !== null && r[col] !== undefined ? r[col] : '')}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* ========================================================================= */}
      {/* MODAL: INSERT RECORD                                                      */}
      {/* ========================================================================= */}
      {isInsertModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-xs">
          <div className="bg-surface w-full max-w-lg rounded-2xl border border-border shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
            <div className="flex items-center justify-between p-4 border-b border-border bg-cream-50/50">
              <h4 className="font-bold text-text-main text-sm">Insert into {selectedTable}</h4>
              <button
                onClick={() => setIsInsertModalOpen(false)}
                className="p-1 rounded-lg text-text-soft hover:bg-cream-200 transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSubmitInsert} className="p-4 sm:p-6 overflow-y-auto space-y-3 custom-scrollbar">
              {actionError && (
                <div className="p-3 rounded-xl bg-crimson-50 text-crimson-600 text-xs font-semibold border border-crimson-100">
                  {actionError}
                </div>
              )}

              {columns.map((col) => {
                const isAutoPk = col.pk && col.type.toUpperCase() === 'INTEGER';
                if (isAutoPk) return null;

                return (
                  <div key={col.name}>
                    <label className="block text-xs font-bold text-text-muted mb-1">
                      {col.name} {col.notnull && <span className="text-crimson-500">*</span>}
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
                      className="w-full px-3 py-2 rounded-xl border border-border bg-cream-50/40 text-xs font-medium text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500"
                    />
                  </div>
                );
              })}

              <div className="pt-3 flex justify-end gap-2 border-t border-border">
                <button
                  type="button"
                  onClick={() => setIsInsertModalOpen(false)}
                  className="px-4 py-2 rounded-xl border border-border text-xs font-bold text-text-muted hover:bg-cream-100 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={actionLoading}
                  className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-terracotta-500 hover:bg-terracotta-600 disabled:opacity-50 text-white text-xs font-bold shadow-card transition-all"
                >
                  <Check className="w-4 h-4" />
                  <span>{actionLoading ? 'Inserting...' : 'Insert Record'}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ========================================================================= */}
      {/* MODAL: EDIT RECORD                                                        */}
      {/* ========================================================================= */}
      {editingRow && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/40 backdrop-blur-xs">
          <div className="bg-surface w-full max-w-lg rounded-2xl border border-border shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
            <div className="flex items-center justify-between p-4 border-b border-border bg-cream-50/50">
              <div>
                <h4 className="font-bold text-text-main text-sm">Edit Record in {selectedTable}</h4>
                {primaryKey && (
                  <p className="text-[11px] text-text-muted">
                    {primaryKey}: <span className="font-mono font-bold">{editingRow[primaryKey]}</span>
                  </p>
                )}
              </div>
              <button
                onClick={() => setEditingRow(null)}
                className="p-1 rounded-lg text-text-soft hover:bg-cream-200 transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <form onSubmit={handleSubmitUpdate} className="p-4 sm:p-6 overflow-y-auto space-y-3 custom-scrollbar">
              {actionError && (
                <div className="p-3 rounded-xl bg-crimson-50 text-crimson-600 text-xs font-semibold border border-crimson-100">
                  {actionError}
                </div>
              )}

              {columns.map((col) => {
                const isPk = col.pk;
                return (
                  <div key={col.name}>
                    <label className="block text-xs font-bold text-text-muted mb-1">
                      {col.name} {isPk && <span className="text-amber-500 font-bold">(Primary Key - Read Only)</span>}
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
                          ? 'bg-cream-200/50 text-text-soft cursor-not-allowed'
                          : 'bg-cream-50/40 text-text-main focus:outline-none focus:ring-2 focus:ring-terracotta-500/20 focus:border-terracotta-500'
                      }`}
                    />
                  </div>
                );
              })}

              <div className="pt-3 flex justify-end gap-2 border-t border-border">
                <button
                  type="button"
                  onClick={() => setEditingRow(null)}
                  className="px-4 py-2 rounded-xl border border-border text-xs font-bold text-text-muted hover:bg-cream-100 transition-colors"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={actionLoading}
                  className="flex items-center gap-1.5 px-4 py-2 rounded-xl bg-terracotta-500 hover:bg-terracotta-600 disabled:opacity-50 text-white text-xs font-bold shadow-card transition-all"
                >
                  <Check className="w-4 h-4" />
                  <span>{actionLoading ? 'Saving...' : 'Save Changes'}</span>
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
