import React, { useState, useEffect, useCallback } from 'react';
import {
  Settings as SettingsIcon,
  Bot,
  Globe,
  Check,
  RotateCcw,
  Link2,
} from 'lucide-react';
import { api } from '../../lib/api';
import { friendlyErrorMessage } from '../../lib/format';
import { SettingsData } from '../../types';
import {
  Card,
  CardHeader,
  Badge,
  Button,
  Input,
  Select,
  StatusIndicator,
  LoadingSkeleton,
  useToast,
} from '../ui';

interface SettingsScreenProps {
  onSettingsSaved?: (settings: SettingsData) => void;
}

export const SettingsScreen: React.FC<SettingsScreenProps> = ({ onSettingsSaved }) => {
  const { showToast } = useToast();
  const [savedSettings, setSavedSettings] = useState<SettingsData | null>(null);
  const [currency, setCurrency] = useState<string>('₹');
  const [ollamaModel, setOllamaModel] = useState<string>('qwen3.5:4b');
  const [loading, setLoading] = useState<boolean>(true);
  const [saving, setSaving] = useState<boolean>(false);

  const loadSettings = useCallback(async () => {
    try {
      setLoading(true);
      const data = await api.getSettings();
      setSavedSettings(data);
      setCurrency(data.currency || '₹');
      setOllamaModel(data.ollama_model || 'qwen3.5:4b');
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load settings.'), 'danger');
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const isDirty =
    Boolean(savedSettings) &&
    (currency !== savedSettings?.currency ||
      ollamaModel.trim() !== (savedSettings?.ollama_model || ''));

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ollamaModel.trim()) {
      showToast('Please enter a valid Ollama model name.', 'warning');
      return;
    }

    try {
      setSaving(true);
      const res = await api.updateSettings({
        currency,
        ollama_model: ollamaModel.trim(),
      });
      setSavedSettings(res.settings);
      setCurrency(res.settings.currency);
      setOllamaModel(res.settings.ollama_model);
      onSettingsSaved?.(res.settings);
      showToast('Preferences saved and persisted.', 'success');
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to save settings.'), 'danger');
    } finally {
      setSaving(false);
    }
  };

  const handleCancel = () => {
    if (!savedSettings) return;
    setCurrency(savedSettings.currency);
    setOllamaModel(savedSettings.ollama_model);
  };

  if (loading && !savedSettings) {
    return (
      <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-4xl mx-auto">
        <LoadingSkeleton className="h-44" />
        <LoadingSkeleton className="h-44" />
      </div>
    );
  }

  const integrationList = [
    {
      name: 'Telegram Bot',
      desc: 'Payment alerts, receipt forwarding, and inline approvals',
      connected: Boolean(savedSettings?.integrations?.telegram),
    },
    {
      name: 'Google Sheets (Two-Tab)',
      desc: 'Inbox Queue & Approved spreadsheet sync',
      connected: Boolean(savedSettings?.integrations?.google_sheets),
    },
    {
      name: 'Google Drive',
      desc: 'Receipt archiving and encrypted backup uploads',
      connected: Boolean(savedSettings?.integrations?.google_drive),
    },
    {
      name: 'Android MacroDroid Relay',
      desc: 'Bank debit SMS capture via Apps Script webhook',
      connected: Boolean(savedSettings?.integrations?.macro_droid),
    },
    {
      name: 'Local Ollama AI',
      desc: 'Private SMS categorisation, receipt OCR, and assistant queries',
      connected: Boolean(savedSettings?.integrations?.ollama),
    },
  ];

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-4xl mx-auto">
      <form onSubmit={handleSave} className="space-y-6">
        {/* 1. General Preferences */}
        <Card className="space-y-4">
          <div className="flex items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl bg-brand-subtle text-brand flex items-center justify-center">
                <Globe className="w-4 h-4" />
              </div>
              <div>
                <h3 className="font-bold text-ink text-base">Display & Regional Preferences</h3>
                <p className="text-xs text-slate">
                  Persisted across sessions in your local database
                </p>
              </div>
            </div>
            {isDirty && <Badge tone="warning">Unsaved changes</Badge>}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Select
              label="Primary Currency"
              value={currency}
              onChange={(e) => setCurrency(e.target.value)}
            >
              {(savedSettings?.supported_currencies || [
                { symbol: '₹', code: 'INR', label: 'Indian Rupee (INR)' },
                { symbol: '$', code: 'USD', label: 'US Dollar (USD)' },
                { symbol: '€', code: 'EUR', label: 'Euro (EUR)' },
                { symbol: '£', code: 'GBP', label: 'British Pound (GBP)' },
              ]).map((opt) => (
                <option key={opt.symbol} value={opt.symbol}>
                  {opt.symbol} — {opt.label}
                </option>
              ))}
            </Select>

            <div className="space-y-1.5">
              <span className="block text-xs font-semibold text-ink">Active Timezone</span>
              <div className="px-3.5 py-2.5 rounded-xl border border-border bg-surface-muted text-xs sm:text-sm font-medium text-slate">
                {savedSettings?.timezone || 'Asia/Kolkata'} (IST • UTC+5:30)
              </div>
            </div>
          </div>
        </Card>

        {/* 2. AI Model Settings */}
        <Card className="space-y-4">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-accent-subtle text-accent flex items-center justify-center">
              <Bot className="w-4 h-4" />
            </div>
            <div>
              <h3 className="font-bold text-ink text-base">Local AI Model Configuration</h3>
              <p className="text-xs text-slate">
                Runs locally via Ollama with zero external AI telemetry
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <Input
              label="Ollama Model Tag"
              type="text"
              value={ollamaModel}
              onChange={(e) => setOllamaModel(e.target.value)}
              placeholder="e.g. qwen3.5:4b"
              helperText="Must match an installed model in your local Ollama instance."
            />

            <div className="space-y-1.5">
              <span className="block text-xs font-semibold text-ink">Standard Categories</span>
              <div className="px-3.5 py-2.5 rounded-xl border border-border bg-surface-muted text-xs text-slate">
                {(savedSettings?.categories || []).length} standard expense categories active
              </div>
            </div>
          </div>

          {/* Save / Cancel Bar */}
          <div className="flex flex-wrap items-center justify-end gap-2.5 pt-3 border-t border-border">
            <Button
              variant="outline"
              size="sm"
              disabled={!isDirty || saving}
              icon={<RotateCcw className="w-3.5 h-3.5" />}
              onClick={handleCancel}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              variant="primary"
              size="sm"
              loading={saving}
              disabled={!isDirty}
              icon={<Check className="w-4 h-4" />}
            >
              Save Changes
            </Button>
          </div>
        </Card>
      </form>

      {/* 3. Integration Connection Status */}
      <Card className="space-y-4">
        <CardHeader
          title="Connected Integrations"
          subtitle="Live configuration checks (credentials and tokens are never exposed)"
          action={<Link2 className="w-4 h-4 text-slate" />}
        />

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {integrationList.map((item) => (
            <div
              key={item.name}
              className="p-4 rounded-xl bg-surface-muted border border-border flex items-center justify-between gap-3"
            >
              <div className="min-w-0">
                <p className="font-semibold text-ink text-xs sm:text-sm truncate">{item.name}</p>
                <p className="text-[11px] text-slate mt-0.5">{item.desc}</p>
              </div>
              <StatusIndicator
                tone={item.connected ? 'success' : 'warning'}
                label={item.connected ? 'Connected' : 'Not Configured'}
              />
            </div>
          ))}
        </div>

        <p className="text-[11px] text-slate flex items-center gap-1.5 pt-1">
          <SettingsIcon className="w-3.5 h-3.5 shrink-0" />
          <span>
            Integration credentials are managed securely in your server environment configuration (.env and service_account.json).
          </span>
        </p>
      </Card>
    </div>
  );
};
