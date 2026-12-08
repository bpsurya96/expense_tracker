import React, { useState } from 'react';
import {
  Sparkles,
  Send,
  Bot,
  User,
  Database,
  ChevronDown,
  ChevronUp,
  Info,
} from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, CartesianGrid } from 'recharts';
import { api } from '../../lib/api';
import { formatCurrency, friendlyErrorMessage } from '../../lib/format';
import { Card, Badge, Button } from '../ui';

interface AssistantScreenProps {
  currency: string;
}

interface Message {
  role: 'user' | 'assistant';
  content: string;
  sql?: string;
  rows?: any[];
  chartRec?: any;
  executionMs?: number;
  error?: boolean;
}

const STARTER_PROMPTS = [
  'What is my remaining monthly budget?',
  'Am I exceeding my monthly budget?',
  'Compare my spending against the last three months',
  'How much did I spend in Groceries this month?',
  'What are my top 5 merchants by spending?',
  'Show my spending summary by category',
];

export const AssistantScreen: React.FC<AssistantScreenProps> = ({ currency }) => {
  const [messages, setMessages] = useState<Message[]>([
    {
      role: 'assistant',
      content:
        'Hello! Ask me anything about your expenses, budgets, merchants, or receipts in plain language. I will query your local database and summarize the numbers for you.',
    },
  ]);
  const [input, setInput] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(false);
  const [expandedSql, setExpandedSql] = useState<Record<number, boolean>>({});

  const handleSend = async (queryText?: string) => {
    const text = (queryText || input).trim();
    if (!text || loading) return;

    const userMsg: Message = { role: 'user', content: text };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setLoading(true);

    try {
      const res = await api.askAI(text);
      const botMsg: Message = {
        role: 'assistant',
        content:
          res.answer ||
          (res.result_count !== undefined
            ? `Found ${res.result_count} matching record(s).`
            : 'Here is what I found.'),
        sql: res.safe_sql,
        rows: res.rows,
        chartRec: res.chart_rec,
        executionMs: res.execution_time_ms,
        error: !res.ok,
      };
      setMessages((prev) => [...prev, botMsg]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: friendlyErrorMessage(
            err,
            'I could not complete that query. Please try rephrasing your question.'
          ),
          error: true,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const toggleSql = (idx: number) => {
    setExpandedSql((prev) => ({ ...prev, [idx]: !prev[idx] }));
  };

  const getChartMeta = (rows: any[]) => {
    if (!rows || rows.length < 2) return null;
    const keys = Object.keys(rows[0] || {});
    const labelKey = keys.find((k) => typeof rows[0][k] === 'string');
    const valueKey = keys.find((k) => typeof rows[0][k] === 'number');
    if (!labelKey || !valueKey) return null;
    return { labelKey, valueKey };
  };

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-5xl mx-auto h-[calc(100vh-84px)] flex flex-col justify-between gap-4">
      {/* 1. Header Banner */}
      <Card padding="sm">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-accent-subtle text-accent flex items-center justify-center shrink-0">
              <Sparkles className="w-5 h-5" />
            </div>
            <div>
              <h3 className="font-bold text-ink text-sm sm:text-base">
                Conversational Finance Assistant
              </h3>
              <p className="text-xs text-slate">
                Read-only local database analysis • Verify critical totals against your ledger
              </p>
            </div>
          </div>
          <Badge tone="teal">Local Read-Only AI</Badge>
        </div>
      </Card>

      {/* 2. Messages Feed */}
      <div className="flex-1 overflow-y-auto custom-scrollbar space-y-4 pr-1">
        {messages.map((msg, idx) => {
          const chartMeta = msg.rows ? getChartMeta(msg.rows) : null;
          const sqlOpen = Boolean(expandedSql[idx]);

          return (
            <div
              key={idx}
              className={`flex gap-3 ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
            >
              {msg.role === 'assistant' && (
                <div className="w-8 h-8 rounded-xl bg-brand-subtle text-brand flex items-center justify-center shrink-0 mt-1">
                  <Bot className="w-4 h-4" />
                </div>
              )}

              <div
                className={`p-4 rounded-2xl max-w-2xl text-xs sm:text-sm leading-relaxed shadow-card space-y-3 ${
                  msg.role === 'user'
                    ? 'bg-brand text-white rounded-tr-xs'
                    : msg.error
                    ? 'bg-warning-bg text-ink border border-warning-border rounded-tl-xs'
                    : 'bg-surface text-ink border border-border rounded-tl-xs'
                }`}
              >
                <p className="whitespace-pre-line">{msg.content}</p>

                {/* Data Table Preview */}
                {msg.rows && msg.rows.length > 0 && (
                  <div className="overflow-x-auto custom-scrollbar border border-border rounded-xl bg-surface">
                    <table className="w-full text-xs text-left">
                      <thead className="bg-surface-muted font-semibold text-slate border-b border-border">
                        <tr>
                          {Object.keys(msg.rows[0]).map((key) => (
                            <th key={key} className="px-3 py-2 capitalize">
                              {key.replace(/_/g, ' ')}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border-subtle">
                        {msg.rows.slice(0, 10).map((row, rIdx) => (
                          <tr key={rIdx} className="hover:bg-surface-muted/60">
                            {Object.entries(row).map(([colKey, val]: [string, any], cIdx) => {
                              const isAmountCol =
                                typeof val === 'number' &&
                                /amount|spent|total|price|budget|remaining/i.test(colKey);
                              return (
                                <td key={cIdx} className="px-3 py-2 font-medium text-ink tabular-nums">
                                  {isAmountCol
                                    ? formatCurrency(val, currency)
                                    : typeof val === 'number'
                                    ? val.toLocaleString('en-IN')
                                    : String(val ?? '—')}
                                </td>
                              );
                            })}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}

                {/* Recommended Chart */}
                {chartMeta && msg.rows && (
                  <div className="h-48 w-full bg-surface-muted p-3 rounded-xl border border-border">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart
                        data={msg.rows.slice(0, 6)}
                        margin={{ top: 8, right: 10, left: -12, bottom: 0 }}
                      >
                        <CartesianGrid strokeDasharray="3 3" stroke="#E4E7EC" vertical={false} />
                        <XAxis dataKey={chartMeta.labelKey} tick={{ fontSize: 10, fill: '#667085' }} />
                        <YAxis tick={{ fontSize: 10, fill: '#667085' }} />
                        <Tooltip
                          formatter={(v: any) => [formatCurrency(Number(v), currency), chartMeta.valueKey]}
                        />
                        <Bar dataKey={chartMeta.valueKey} fill="#176B5B" radius={[6, 6, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}

                {/* Collapsible Technical SQL Details */}
                {msg.sql && (
                  <div className="pt-1 border-t border-border-subtle">
                    <button
                      type="button"
                      onClick={() => toggleSql(idx)}
                      className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-slate hover:text-ink transition-colors"
                    >
                      <Database className="w-3.5 h-3.5 text-accent" />
                      <span>{sqlOpen ? 'Hide query details' : 'Show technical query details'}</span>
                      {sqlOpen ? (
                        <ChevronUp className="w-3.5 h-3.5" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5" />
                      )}
                    </button>
                    {sqlOpen && (
                      <div className="mt-2 p-2.5 rounded-xl bg-surface-muted border border-border text-[11px] font-mono text-slate overflow-x-auto custom-scrollbar">
                        {msg.sql}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {msg.role === 'user' && (
                <div className="w-8 h-8 rounded-xl bg-action text-white flex items-center justify-center shrink-0 mt-1">
                  <User className="w-4 h-4" />
                </div>
              )}
            </div>
          );
        })}

        {loading && (
          <div className="flex gap-3 items-center text-xs text-slate">
            <div className="w-8 h-8 rounded-xl bg-brand-subtle text-brand flex items-center justify-center shrink-0 animate-pulse">
              <Bot className="w-4 h-4" />
            </div>
            <div className="bg-surface px-4 py-3 rounded-2xl border border-border flex items-center gap-2 shadow-card">
              <div className="w-2 h-2 rounded-full bg-action animate-bounce" />
              <div className="w-2 h-2 rounded-full bg-action animate-bounce delay-100" />
              <div className="w-2 h-2 rounded-full bg-action animate-bounce delay-200" />
              <span className="font-semibold ml-1 text-ink">Analyzing your financial records...</span>
            </div>
          </div>
        )}
      </div>

      {/* 3. Starter Chips + Input */}
      <div className="space-y-2.5">
        <div className="flex flex-wrap gap-1.5">
          {STARTER_PROMPTS.map((prompt, idx) => (
            <button
              key={idx}
              type="button"
              onClick={() => void handleSend(prompt)}
              className="px-3 py-1.5 rounded-xl bg-surface hover:bg-surface-muted border border-border text-[11px] font-semibold text-ink transition-colors text-left"
            >
              {prompt}
            </button>
          ))}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void handleSend();
          }}
          className="flex items-center gap-2 bg-surface p-2 rounded-2xl border border-border shadow-card"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="Ask a question about your spending, budgets, or receipt items..."
            className="flex-1 px-3 py-2 bg-transparent text-xs sm:text-sm text-ink placeholder:text-muted focus:outline-none"
          />
          <Button
            type="submit"
            variant="primary"
            size="sm"
            disabled={!input.trim() || loading}
            icon={<Send className="w-4 h-4" />}
          >
            Ask
          </Button>
        </form>

        <p className="text-[11px] text-slate flex items-center gap-1.5 px-1">
          <Info className="w-3.5 h-3.5 shrink-0" />
          <span>AI responses are generated from read-only SQL queries and should be verified for tax or accounting filings.</span>
        </p>
      </div>
    </div>
  );
};
