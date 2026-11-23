import React, { useState } from 'react';
import { Sparkles, Send, Bot, User, Database, ArrowRight } from 'lucide-react';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer } from 'recharts';
import { api } from '../../lib/api';

interface Message {
  role: 'user' | 'assistant';
  content: string;
  sql?: string;
  rows?: any[];
  chartRec?: any;
}

const STARTER_PROMPTS = [
  "How much did I spend in Groceries this month?",
  "What are my top 5 merchants by spending?",
  "Show my spending summary by category",
  "How much did I spend on Food versus Travel?",
  "Show all transactions above ₹500",
  "Am I within my monthly budget?"
];

export const AssistantScreen: React.FC = () => {
  const [messages, setMessages] = useState<Message[]>([
    {
      role: 'assistant',
      content:
        'Hello! I am your AI Finance Assistant. I answer questions using your verified local transactions, receipts, and budgets. How can I help you today?',
    },
  ]);
  const [input, setInput] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(false);

  const handleSend = async (queryText?: string) => {
    const text = queryText || input;
    if (!text.trim() || loading) return;

    const userMsg: Message = { role: 'user', content: text.trim() };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setLoading(true);

    try {
      const res = await api.askAI(text.trim());
      const botMsg: Message = {
        role: 'assistant',
        content: res.answer || (res.result_count !== undefined ? `Found ${res.result_count} matching records.` : 'Here are your results.'),
        sql: res.safe_sql,
        rows: res.rows,
        chartRec: res.chart_rec,
      };
      setMessages((prev) => [...prev, botMsg]);
    } catch (err: any) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: `⚠️ Sorry, I encountered an issue: ${err.message || 'Unable to analyze query'}. Please try rephrasing your question.`,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="p-4 sm:p-6 lg:p-8 max-w-4xl mx-auto h-[calc(100vh-80px)] flex flex-col justify-between">
      {/* 1. Header Banner */}
      <div className="bg-surface p-4 rounded-2xl border border-border shadow-card flex items-center justify-between mb-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-terracotta-100 flex items-center justify-center text-terracotta-600 font-bold">
            <Sparkles className="w-5 h-5" />
          </div>
          <div>
            <h3 className="font-bold text-text-main text-base">Conversational Financial Assistant</h3>
            <p className="text-xs text-text-muted">Grounded strictly in your local SQLite records • Zero hallucinations</p>
          </div>
        </div>
        <span className="text-xs font-bold text-sage-600 bg-sage-50 px-2.5 py-1 rounded-full border border-sage-200">
          Ollama Local
        </span>
      </div>

      {/* 2. Messages Scrollable Feed */}
      <div className="flex-1 overflow-y-auto custom-scrollbar space-y-4 pr-1 mb-4">
        {messages.map((msg, idx) => (
          <div
            key={idx}
            className={`flex gap-3 ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
          >
            {msg.role === 'assistant' && (
              <div className="w-8 h-8 rounded-xl bg-terracotta-100 text-terracotta-600 flex items-center justify-center shrink-0 mt-1 font-bold">
                <Bot className="w-4 h-4" />
              </div>
            )}

            <div
              className={`p-4 rounded-2xl max-w-2xl text-xs sm:text-sm leading-relaxed shadow-card space-y-3 ${
                msg.role === 'user'
                  ? 'bg-terracotta-500 text-white font-medium rounded-tr-none'
                  : 'bg-surface text-text-main border border-border rounded-tl-none'
              }`}
            >
              <p className="whitespace-pre-line">{msg.content}</p>

              {/* Verified SQL Expander */}
              {msg.sql && (
                <div className="p-2.5 rounded-xl bg-cream-100 border border-border-subtle text-[11px] font-mono text-text-muted space-y-1">
                  <div className="flex items-center gap-1.5 font-bold text-text-main">
                    <Database className="w-3.5 h-3.5 text-terracotta-500" />
                    <span>Verified Read-Only SQL Query</span>
                  </div>
                  <p className="text-[10px] text-text-soft overflow-x-auto custom-scrollbar">{msg.sql}</p>
                </div>
              )}

              {/* Data Table Preview if rows returned */}
              {msg.rows && msg.rows.length > 0 && (
                <div className="overflow-x-auto custom-scrollbar border border-border rounded-xl mt-2">
                  <table className="w-full text-[11px] text-left">
                    <thead className="bg-cream-100 font-bold border-b border-border">
                      <tr>
                        {Object.keys(msg.rows[0]).map((key) => (
                          <th key={key} className="p-2 capitalize">
                            {key.replace(/_/g, ' ')}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {msg.rows.slice(0, 10).map((row, rIdx) => (
                        <tr key={rIdx} className="hover:bg-cream-50">
                          {Object.values(row).map((val: any, cIdx) => (
                            <td key={cIdx} className="p-2 font-medium">
                              {typeof val === 'number' ? `₹${val.toFixed(2)}` : String(val)}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {/* Embedded Chart if recommended */}
              {msg.rows && msg.rows.length > 1 && msg.rows[0].merchant && (
                <div className="h-44 w-full bg-cream-50 p-2 rounded-xl border border-border mt-2">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={msg.rows.slice(0, 5)} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                      <XAxis dataKey="merchant" tick={{ fontSize: 10 }} />
                      <YAxis tick={{ fontSize: 10 }} />
                      <Tooltip formatter={(v: any) => [`₹${v}`, 'Total']} />
                      <Bar dataKey="total_spent" fill="#c26d3d" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              )}
            </div>

            {msg.role === 'user' && (
              <div className="w-8 h-8 rounded-xl bg-terracotta-600 text-white flex items-center justify-center shrink-0 mt-1 font-bold">
                <User className="w-4 h-4" />
              </div>
            )}
          </div>
        ))}

        {loading && (
          <div className="flex gap-3 items-center text-xs text-text-muted">
            <div className="w-8 h-8 rounded-xl bg-terracotta-100 text-terracotta-600 flex items-center justify-center shrink-0 animate-pulse">
              <Bot className="w-4 h-4" />
            </div>
            <div className="bg-surface p-3 rounded-2xl border border-border flex items-center gap-2">
              <div className="w-2 h-2 rounded-full bg-terracotta-500 animate-bounce" />
              <div className="w-2 h-2 rounded-full bg-terracotta-500 animate-bounce delay-100" />
              <div className="w-2 h-2 rounded-full bg-terracotta-500 animate-bounce delay-200" />
              <span className="font-semibold ml-1">Analyzing database records...</span>
            </div>
          </div>
        )}
      </div>

      {/* 3. Starter Prompt Chips */}
      <div className="flex flex-wrap gap-1.5 mb-3">
        {STARTER_PROMPTS.map((prompt, idx) => (
          <button
            key={idx}
            onClick={() => handleSend(prompt)}
            className="px-3 py-1.5 rounded-xl bg-surface hover:bg-cream-200 border border-border text-[11px] font-semibold text-text-main transition-colors text-left"
          >
            {prompt}
          </button>
        ))}
      </div>

      {/* 4. Input Box */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          handleSend();
        }}
        className="flex items-center gap-2 bg-surface p-2 rounded-2xl border border-border shadow-card"
      >
        <input
          type="text"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Ask anything about your expenses, budgets, or receipts..."
          className="flex-1 px-4 py-2.5 bg-transparent text-xs sm:text-sm text-text-main focus:outline-none"
        />
        <button
          type="submit"
          disabled={!input.trim() || loading}
          className="p-2.5 rounded-xl bg-terracotta-500 hover:bg-terracotta-600 text-white disabled:opacity-40 transition-colors shrink-0"
        >
          <Send className="w-4 h-4" />
        </button>
      </form>
    </div>
  );
};
