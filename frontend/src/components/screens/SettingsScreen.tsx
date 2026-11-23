import React, { useState, useEffect } from 'react';
import { Settings as SettingsIcon, CheckCircle2, XCircle, Bot, Globe } from 'lucide-react';
import { api } from '../../lib/api';

export const SettingsScreen: React.FC = () => {
  const [settings, setSettings] = useState<any>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [currency, setCurrency] = useState<string>('₹');

  useEffect(() => {
    const load = async () => {
      try {
        setLoading(true);
        const data = await api.getSettings();
        setSettings(data);
        setCurrency(data.currency || '₹');
      } catch (err) {
        console.error(err);
      } finally {
        setLoading(false);
      }
    };
    load();
  }, []);

  if (loading && !settings) {
    return <div className="p-12 text-center text-xs text-text-muted">Loading settings...</div>;
  }

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-4xl mx-auto">
      <div className="bg-surface p-6 rounded-2xl border border-border shadow-card">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-cream-200 flex items-center justify-center text-text-main font-bold">
            <SettingsIcon className="w-5 h-5 text-terracotta-500" />
          </div>
          <div>
            <h3 className="text-lg font-bold text-text-main">Settings & Preferences</h3>
            <p className="text-xs text-text-muted">Configure currency, AI model preferences, and view integration status</p>
          </div>
        </div>
      </div>

      {/* 1. General Preferences */}
      <div className="bg-surface p-6 rounded-2xl border border-border shadow-card space-y-4">
        <h4 className="font-bold text-text-main text-sm flex items-center gap-2">
          <Globe className="w-4 h-4 text-terracotta-500" />
          <span>General Preferences</span>
        </h4>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs font-semibold">
          <div>
            <label className="block text-text-muted mb-1 font-bold">Primary Currency</label>
            <select
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-border bg-cream-50 text-xs font-bold text-text-main"
            >
              <option value="₹">₹ - Indian Rupee (INR)</option>
              <option value="$">$ - US Dollar (USD)</option>
              <option value="€">€ - Euro (EUR)</option>
              <option value="£">£ - British Pound (GBP)</option>
            </select>
          </div>

          <div>
            <label className="block text-text-muted mb-1 font-bold">Active Timezone</label>
            <div className="px-3.5 py-2 rounded-xl border border-border bg-cream-50 text-xs text-text-muted font-bold">
              Asia/Kolkata (IST • UTC+5:30)
            </div>
          </div>
        </div>
      </div>

      {/* 2. AI Model Selection */}
      <div className="bg-surface p-6 rounded-2xl border border-border shadow-card space-y-4">
        <h4 className="font-bold text-text-main text-sm flex items-center gap-2">
          <Bot className="w-4 h-4 text-terracotta-500" />
          <span>Local AI Inference Engine</span>
        </h4>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs font-semibold">
          <div>
            <label className="block text-text-muted mb-1 font-bold">Primary Ollama Model</label>
            <div className="px-3.5 py-2 rounded-xl border border-border bg-cream-50 text-xs text-text-main font-bold">
              {settings?.ollama_model || 'qwen3.5:4b'}
            </div>
            <p className="text-[11px] text-text-soft mt-1">Configured in models.yaml with per-agent tiering</p>
          </div>

          <div>
            <label className="block text-text-muted mb-1 font-bold">Local Host</label>
            <div className="px-3.5 py-2 rounded-xl border border-border bg-cream-50 text-xs text-text-main font-bold">
              {settings?.ollama_host || 'http://localhost:11434'}
            </div>
            <p className="text-[11px] text-text-soft mt-1">Direct local inference with zero third-party telemetry</p>
          </div>
        </div>
      </div>

      {/* 3. Integration Health Cards */}
      <div className="bg-surface p-6 rounded-2xl border border-border shadow-card space-y-4">
        <h4 className="font-bold text-text-main text-sm">Cloud & Relay Integrations</h4>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div className="p-3.5 rounded-xl bg-cream-50 border border-border flex items-center justify-between">
            <div>
              <p className="font-bold text-text-main">Telegram Bot</p>
              <p className="text-[11px] text-text-soft">Instant alerts and interactive review cards</p>
            </div>
            {settings?.integrations?.telegram ? (
              <span className="flex items-center gap-1 font-bold text-sage-600 bg-sage-50 px-2 py-0.5 rounded-full">
                <CheckCircle2 className="w-3.5 h-3.5" /> Connected
              </span>
            ) : (
              <span className="text-amber-600 bg-amber-50 px-2 py-0.5 rounded-full font-bold">Unset</span>
            )}
          </div>

          <div className="p-3.5 rounded-xl bg-cream-50 border border-border flex items-center justify-between">
            <div>
              <p className="font-bold text-text-main">Google Sheets (Two-Tab)</p>
              <p className="text-[11px] text-text-soft">Inbox Queue & Approved tabs sync</p>
            </div>
            {settings?.integrations?.google_sheets ? (
              <span className="flex items-center gap-1 font-bold text-sage-600 bg-sage-50 px-2 py-0.5 rounded-full">
                <CheckCircle2 className="w-3.5 h-3.5" /> Connected
              </span>
            ) : (
              <span className="text-amber-600 bg-amber-50 px-2 py-0.5 rounded-full font-bold">Unset</span>
            )}
          </div>

          <div className="p-3.5 rounded-xl bg-cream-50 border border-border flex items-center justify-between">
            <div>
              <p className="font-bold text-text-main">Google Drive</p>
              <p className="text-[11px] text-text-soft">Receipts/YYYY/MM/ and Backups/</p>
            </div>
            {settings?.integrations?.google_drive ? (
              <span className="flex items-center gap-1 font-bold text-sage-600 bg-sage-50 px-2 py-0.5 rounded-full">
                <CheckCircle2 className="w-3.5 h-3.5" /> Connected
              </span>
            ) : (
              <span className="text-amber-600 bg-amber-50 px-2 py-0.5 rounded-full font-bold">Unset</span>
            )}
          </div>

          <div className="p-3.5 rounded-xl bg-cream-50 border border-border flex items-center justify-between">
            <div>
              <p className="font-bold text-text-main">Android MacroDroid</p>
              <p className="text-[11px] text-text-soft">Bank SMS webhook receiver</p>
            </div>
            {settings?.integrations?.macro_droid ? (
              <span className="flex items-center gap-1 font-bold text-sage-600 bg-sage-50 px-2 py-0.5 rounded-full">
                <CheckCircle2 className="w-3.5 h-3.5" /> Connected
              </span>
            ) : (
              <span className="text-amber-600 bg-amber-50 px-2 py-0.5 rounded-full font-bold">Unset</span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
