import React, { useState, useEffect, useCallback } from 'react';
import {
  Settings as SettingsIcon,
  Bot,
  Globe,
  Check,
  RotateCcw,
  Link2,
  ScanText,
  Cpu,
  RefreshCw,
  ChevronDown,
  ChevronUp,
  Terminal,
  AlertTriangle,
} from 'lucide-react';
import { api } from '../../lib/api';
import { friendlyErrorMessage } from '../../lib/format';
import { SettingsData, SystemStatusResponse } from '../../types';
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
  const [systemStatus, setSystemStatus] = useState<SystemStatusResponse | null>(null);

  // Basic preferences
  const [currency, setCurrency] = useState<string>('₹');

  // Ollama settings
  const [ollamaHost, setOllamaHost] = useState<string>('http://localhost:11434');
  const [chatModel, setChatModel] = useState<string>('qwen3.5:4b');
  const [visionModel, setVisionModel] = useState<string>('qwen3.5:4b');
  const [embedModel, setEmbedModel] = useState<string>('qwen3-embedding:0.6b');

  // PaddleOCR settings
  const [enablePaddleOcr, setEnablePaddleOcr] = useState<boolean>(true);
  const [ocrDevice, setOcrDevice] = useState<string>('cpu');
  const [ocrModelName, setOcrModelName] = useState<string>('PP-OCRv6_small');

  // Advanced settings
  const [showAdvanced, setShowAdvanced] = useState<boolean>(false);
  const [enableVision, setEnableVision] = useState<boolean>(true);
  const [enableEmbeddings, setEnableEmbeddings] = useState<boolean>(true);
  const [timeoutSec, setTimeoutSec] = useState<string>('60');
  const [keepAlive, setKeepAlive] = useState<string>('5m');
  const [contextWindow, setContextWindow] = useState<string>('8192');
  const [maxRetries, setMaxRetries] = useState<string>('2');
  const [maxPages, setMaxPages] = useState<string>('6');
  const [maxDim, setMaxDim] = useState<string>('1280');
  const [maxFileMb, setMaxFileMb] = useState<string>('15');

  const [loading, setLoading] = useState<boolean>(true);
  const [saving, setSaving] = useState<boolean>(false);
  const [testingOllama, setTestingOllama] = useState<boolean>(false);
  const [testingOcr, setTestingOcr] = useState<boolean>(false);

  const hydrateFromSettings = (data: SettingsData) => {
    setSavedSettings(data);
    setCurrency(data.currency || '₹');
    const ai = data.ai_config;
    setOllamaHost(ai?.ollama_host || 'http://localhost:11434');
    setChatModel(ai?.ollama_chat_model || data.ollama_model || 'qwen3.5:4b');
    setVisionModel(ai?.ollama_vision_model || data.ollama_model || 'qwen3.5:4b');
    setEmbedModel(ai?.ollama_embed_model || 'qwen3-embedding:0.6b');
    setEnableVision(ai?.enable_vision ?? true);
    setEnableEmbeddings(ai?.enable_embeddings ?? true);
    setTimeoutSec(String(ai?.ollama_timeout_seconds ?? 60));
    setKeepAlive(ai?.ollama_keep_alive || '5m');
    setContextWindow(String(ai?.ollama_context_window ?? 8192));
    setMaxRetries(String(ai?.ollama_max_retries ?? 2));

    const ocr = data.ocr_config;
    setEnablePaddleOcr(ocr?.enable_paddleocr ?? true);
    setOcrDevice(ocr?.ocr_device || 'cpu');
    setOcrModelName(ocr?.ocr_model_name || 'PP-OCRv6_small');

    const lim = data.receipt_limits;
    setMaxPages(String(lim?.max_pages ?? 6));
    setMaxDim(String(lim?.max_image_dimension ?? 1280));
    setMaxFileMb(String(lim?.max_file_size_mb ?? 15));
  };

  const loadAll = useCallback(async () => {
    try {
      setLoading(true);
      const [settingsRes, statusRes] = await Promise.all([
        api.getSettings(),
        api.getSystemStatus().catch(() => null),
      ]);
      hydrateFromSettings(settingsRes);
      if (statusRes) setSystemStatus(statusRes);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load settings.'), 'danger');
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const isDirty = Boolean(savedSettings) && (
    currency !== savedSettings?.currency ||
    ollamaHost.trim() !== (savedSettings?.ai_config?.ollama_host || 'http://localhost:11434') ||
    chatModel.trim() !== (savedSettings?.ai_config?.ollama_chat_model || savedSettings?.ollama_model || '') ||
    visionModel.trim() !== (savedSettings?.ai_config?.ollama_vision_model || savedSettings?.ollama_model || '') ||
    embedModel.trim() !== (savedSettings?.ai_config?.ollama_embed_model || 'qwen3-embedding:0.6b') ||
    enablePaddleOcr !== (savedSettings?.ocr_config?.enable_paddleocr ?? true) ||
    ocrDevice !== (savedSettings?.ocr_config?.ocr_device || 'cpu') ||
    ocrModelName.trim() !== (savedSettings?.ocr_config?.ocr_model_name || 'PP-OCRv6_small') ||
    enableVision !== (savedSettings?.ai_config?.enable_vision ?? true) ||
    enableEmbeddings !== (savedSettings?.ai_config?.enable_embeddings ?? true) ||
    Number(timeoutSec) !== (savedSettings?.ai_config?.ollama_timeout_seconds ?? 60) ||
    keepAlive.trim() !== (savedSettings?.ai_config?.ollama_keep_alive || '5m') ||
    Number(contextWindow) !== (savedSettings?.ai_config?.ollama_context_window ?? 8192) ||
    Number(maxRetries) !== (savedSettings?.ai_config?.ollama_max_retries ?? 2) ||
    Number(maxPages) !== (savedSettings?.receipt_limits?.max_pages ?? 6) ||
    Number(maxDim) !== (savedSettings?.receipt_limits?.max_image_dimension ?? 1280) ||
    Number(maxFileMb) !== (savedSettings?.receipt_limits?.max_file_size_mb ?? 15)
  );

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!chatModel.trim() || !visionModel.trim() || !embedModel.trim()) {
      showToast('Please enter valid model names for Chat, Vision, and Embedding.', 'warning');
      return;
    }

    try {
      setSaving(true);
      const res = await api.updateSettings({
        currency,
        ollama_model: chatModel.trim(),
        ollama_host: ollamaHost.trim(),
        ollama_chat_model: chatModel.trim(),
        ollama_vision_model: visionModel.trim(),
        ollama_embed_model: embedModel.trim(),
        enable_vision: enableVision,
        enable_embeddings: enableEmbeddings,
        enable_paddleocr: enablePaddleOcr,
        ocr_device: ocrDevice,
        ocr_model_name: ocrModelName.trim(),
        ollama_timeout_seconds: Number(timeoutSec) || 60,
        ollama_keep_alive: keepAlive.trim() || '5m',
        ollama_context_window: Number(contextWindow) || 8192,
        ollama_max_retries: Number(maxRetries) >= 0 ? Number(maxRetries) : 2,
        receipt_max_pages: Number(maxPages) || 6,
        receipt_max_image_dimension: Number(maxDim) || 1280,
        receipt_max_file_size_mb: Number(maxFileMb) || 15,
      });
      hydrateFromSettings(res.settings);
      onSettingsSaved?.(res.settings);
      const freshStatus = await api.getSystemStatus().catch(() => null);
      if (freshStatus) setSystemStatus(freshStatus);
      showToast('Settings saved and applied.', 'success');
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to save settings.'), 'danger');
    } finally {
      setSaving(false);
    }
  };

  const handleTestOllama = async () => {
    try {
      setTestingOllama(true);
      const res = await api.testOllamaConnection(ollamaHost.trim());
      setSystemStatus((prev) => (prev ? { ...prev, ollama: res } : null));
      if (res.connected) {
        showToast(
          res.status === 'Ready'
            ? `Ollama is ready (${res.latency_ms}ms).`
            : `Connected to Ollama (${res.status}).`,
          res.status === 'Ready' ? 'success' : 'warning'
        );
      } else {
        showToast(res.error || 'Could not reach Ollama.', 'warning');
      }
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to test Ollama connection.'), 'danger');
    } finally {
      setTestingOllama(false);
    }
  };

  const handleTestOcr = async () => {
    try {
      setTestingOcr(true);
      const res = await api.testPaddleOcr();
      setSystemStatus((prev) => (prev ? { ...prev, ocr: res } : null));
      showToast(
        res.available ? `PaddleOCR is ready (${res.device.toUpperCase()}).` : res.message || 'OCR environment unavailable.',
        res.available ? 'success' : 'warning'
      );
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to check PaddleOCR.'), 'danger');
    } finally {
      setTestingOcr(false);
    }
  };

  if (loading && !savedSettings) {
    return (
      <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-4xl mx-auto">
        <LoadingSkeleton className="h-44" />
        <LoadingSkeleton className="h-44" />
      </div>
    );
  }

  const ollamaHealth = systemStatus?.ollama;
  const ocrHealth = systemStatus?.ocr;
  const resources = systemStatus?.resources;

  const ollamaTone =
    ollamaHealth?.status === 'Ready'
      ? 'success'
      : ollamaHealth?.connected
      ? 'warning'
      : 'danger';

  const ocrTone =
    !enablePaddleOcr
      ? 'neutral'
      : ocrHealth?.available
      ? 'success'
      : 'warning';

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
      desc: 'Receipt archiving and verified backup uploads',
      connected: Boolean(savedSettings?.integrations?.google_drive),
    },
    {
      name: 'Android MacroDroid Relay',
      desc: 'Bank debit SMS capture via Apps Script webhook',
      connected: Boolean(savedSettings?.integrations?.macro_droid),
    },
  ];

  const roleBadge = (installed?: boolean, enabled?: boolean) => {
    if (enabled === false) return <Badge tone="neutral">Disabled</Badge>;
    if (!ollamaHealth?.connected) return <Badge tone="neutral">Not Checked</Badge>;
    return installed ? <Badge tone="success">Installed</Badge> : <Badge tone="warning">Missing</Badge>;
  };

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
                <p className="text-xs text-slate">Persisted across sessions in your local SQLite database</p>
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

        {/* 2. Ollama Local AI Card */}
        <Card className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl bg-accent-subtle text-accent flex items-center justify-center">
                <Bot className="w-4 h-4" />
              </div>
              <div>
                <h3 className="font-bold text-ink text-base">Ollama Local AI</h3>
                <p className="text-xs text-slate">
                  Private AI running on your PC (Windows Ollama reachable from WSL2)
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <StatusIndicator
                tone={ollamaTone}
                label={ollamaHealth?.status || 'Checking...'}
              />
              <Button
                type="button"
                variant="outline"
                size="sm"
                loading={testingOllama}
                icon={<RefreshCw className="w-3.5 h-3.5" />}
                onClick={handleTestOllama}
              >
                Test Connection
              </Button>
            </div>
          </div>

          <Input
            label="Ollama Server Address"
            type="text"
            value={ollamaHost}
            onChange={(e) => setOllamaHost(e.target.value)}
            placeholder="http://localhost:11434 or http://<WINDOWS_HOST_IP>:11434"
            helperText={
              ollamaHealth?.wsl_windows_gateway_ip
                ? `Detected WSL2 Windows gateway IP: ${ollamaHealth.wsl_windows_gateway_ip} (try http://${ollamaHealth.wsl_windows_gateway_ip}:11434 if localhost is unreachable)`
                : 'Use http://localhost:11434 or your Windows host IP from WSL2.'
            }
          />

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div className="p-3 rounded-xl bg-surface-muted border border-border space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold text-ink">Chat & Reasoning</span>
                {roleBadge(ollamaHealth?.roles?.chat?.installed, true)}
              </div>
              <input
                type="text"
                value={chatModel}
                onChange={(e) => setChatModel(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-surface text-xs text-ink"
              />
              <p className="text-[11px] text-slate">Used for SMS & expense questions</p>
            </div>

            <div className="p-3 rounded-xl bg-surface-muted border border-border space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold text-ink">Receipt Vision</span>
                {roleBadge(ollamaHealth?.roles?.vision?.installed, enableVision)}
              </div>
              <input
                type="text"
                value={visionModel}
                onChange={(e) => setVisionModel(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-surface text-xs text-ink"
              />
              <p className="text-[11px] text-slate">Inspects complex bill photos</p>
            </div>

            <div className="p-3 rounded-xl bg-surface-muted border border-border space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-bold text-ink">Product Matching</span>
                {roleBadge(ollamaHealth?.roles?.embed?.installed, enableEmbeddings)}
              </div>
              <input
                type="text"
                value={embedModel}
                onChange={(e) => setEmbedModel(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-surface text-xs text-ink"
              />
              <p className="text-[11px] text-slate">Matches similar product names</p>
            </div>
          </div>

          {ollamaHealth && !ollamaHealth.connected && (
            <div className="p-3.5 rounded-xl bg-warning-bg border border-warning-border text-xs text-warning space-y-1.5">
              <p className="font-bold flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4" />
                Ollama is currently unreachable — non-AI features continue working normally
              </p>
              <p>
                Make sure Ollama is running on Windows. If connecting from WSL2, allow local WSL access on port 11434 or set OLLAMA_HOST to{' '}
                <code className="font-mono">
                  http://{ollamaHealth.wsl_windows_gateway_ip || '<WINDOWS_HOST_IP>'}:11434
                </code>.
              </p>
            </div>
          )}

          {ollamaHealth && ollamaHealth.connected && ollamaHealth.missing_install_commands.length > 0 && (
            <div className="p-3.5 rounded-xl bg-warning-bg border border-warning-border text-xs text-warning space-y-1.5">
              <p className="font-bold flex items-center gap-1.5">
                <Terminal className="w-4 h-4" />
                Install missing model(s) in Windows Terminal / PowerShell:
              </p>
              <div className="space-y-1 font-mono text-[11px]">
                {ollamaHealth.missing_install_commands.map((cmd) => (
                  <div key={cmd} className="px-2.5 py-1 rounded bg-surface border border-border text-ink">
                    {cmd}
                  </div>
                ))}
              </div>
            </div>
          )}
        </Card>

        {/* 3. PaddleOCR Card */}
        <Card className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl bg-brand-subtle text-brand flex items-center justify-center">
                <ScanText className="w-4 h-4" />
              </div>
              <div>
                <h3 className="font-bold text-ink text-base">PaddleOCR Receipt Reader</h3>
                <p className="text-xs text-slate">
                  Optional text reader in an isolated environment; falls back safely to Vision AI when unavailable
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2">
              <StatusIndicator
                tone={ocrTone}
                label={!enablePaddleOcr ? 'Disabled' : (ocrHealth?.status || 'Checking...')}
              />
              <Button
                type="button"
                variant="outline"
                size="sm"
                loading={testingOcr}
                icon={<RefreshCw className="w-3.5 h-3.5" />}
                onClick={handleTestOcr}
              >
                Test OCR
              </Button>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 items-end">
            <label className="flex items-center gap-2.5 p-3 rounded-xl border border-border bg-surface-muted cursor-pointer text-xs font-semibold text-ink">
              <input
                type="checkbox"
                checked={enablePaddleOcr}
                onChange={(e) => setEnablePaddleOcr(e.target.checked)}
              />
              <span>Enable PaddleOCR pre-extraction</span>
            </label>

            <Input
              label="OCR Model Tier"
              value={ocrModelName}
              onChange={(e) => setOcrModelName(e.target.value)}
              placeholder="PP-OCRv6_small"
            />

            <Select
              label="OCR Inference Device"
              value={ocrDevice}
              onChange={(e) => setOcrDevice(e.target.value)}
            >
              <option value="cpu">CPU (Default, low VRAM)</option>
              <option value="gpu">GPU (Requires CUDA PaddlePaddle)</option>
            </Select>
          </div>

          {enablePaddleOcr && ocrHealth && !ocrHealth.available && (
            <div className="p-3.5 rounded-xl bg-surface-muted border border-border text-xs text-slate space-y-1.5">
              <p className="font-semibold text-ink">{ocrHealth.message}</p>
              {ocrHealth.setup_command && (
                <p>
                  To enable PaddleOCR in its own WSL2 environment, run:{' '}
                  <code className="px-2 py-0.5 rounded bg-surface border border-border font-mono text-ink">
                    {ocrHealth.setup_command}
                  </code>
                </p>
              )}
            </div>
          )}
        </Card>

        {/* 4. Advanced Settings (Collapsible) */}
        <Card className="space-y-4">
          <button
            type="button"
            onClick={() => setShowAdvanced((v) => !v)}
            className="w-full flex items-center justify-between text-left"
          >
            <div>
              <h3 className="font-bold text-ink text-sm">Advanced AI & Receipt Limits</h3>
              <p className="text-xs text-slate">
                Context window, timeouts, keep-alive, feature toggles, and upload limits
              </p>
            </div>
            {showAdvanced ? <ChevronUp className="w-4 h-4 text-slate" /> : <ChevronDown className="w-4 h-4 text-slate" />}
          </button>

          {showAdvanced && (
            <div className="space-y-4 pt-3 border-t border-border">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <label className="flex items-center gap-2.5 p-3 rounded-xl border border-border bg-surface-muted cursor-pointer text-xs font-semibold text-ink">
                  <input
                    type="checkbox"
                    checked={enableVision}
                    onChange={(e) => setEnableVision(e.target.checked)}
                  />
                  <span>Enable Qwen Vision image inspection</span>
                </label>

                <label className="flex items-center gap-2.5 p-3 rounded-xl border border-border bg-surface-muted cursor-pointer text-xs font-semibold text-ink">
                  <input
                    type="checkbox"
                    checked={enableEmbeddings}
                    onChange={(e) => setEnableEmbeddings(e.target.checked)}
                  />
                  <span>Enable embedding-based product similarity</span>
                </label>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
                <Input
                  label="Timeout (sec)"
                  type="number"
                  value={timeoutSec}
                  onChange={(e) => setTimeoutSec(e.target.value)}
                />
                <Input
                  label="Keep-Alive"
                  value={keepAlive}
                  onChange={(e) => setKeepAlive(e.target.value)}
                />
                <Input
                  label="Context Window"
                  type="number"
                  value={contextWindow}
                  onChange={(e) => setContextWindow(e.target.value)}
                />
                <Input
                  label="Max Retries"
                  type="number"
                  value={maxRetries}
                  onChange={(e) => setMaxRetries(e.target.value)}
                />
                <Input
                  label="Max PDF Pages"
                  type="number"
                  value={maxPages}
                  onChange={(e) => setMaxPages(e.target.value)}
                />
                <Input
                  label="Max Image Px"
                  type="number"
                  value={maxDim}
                  onChange={(e) => setMaxDim(e.target.value)}
                />
                <Input
                  label="Max File Size (MB)"
                  type="number"
                  value={maxFileMb}
                  onChange={(e) => setMaxFileMb(e.target.value)}
                />
              </div>
            </div>
          )}

          {/* Save / Cancel Bar */}
          <div className="flex flex-wrap items-center justify-end gap-2.5 pt-3 border-t border-border">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={!isDirty || saving}
              icon={<RotateCcw className="w-3.5 h-3.5" />}
              onClick={() => savedSettings && hydrateFromSettings(savedSettings)}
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

      {/* 5. System Resources Card */}
      <Card className="space-y-4">
        <CardHeader
          title="System Resources & AI Queue"
          subtitle="Live hardware metrics when detectable and sequential inference status"
          action={<Cpu className="w-4 h-4 text-slate" />}
        />

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <div className="p-3.5 rounded-xl bg-surface-muted border border-border space-y-1">
            <p className="text-slate">Memory (RAM)</p>
            <p className="font-bold text-ink text-sm">
              {resources?.ram_available_gb != null && resources?.ram_total_gb != null
                ? `${resources.ram_available_gb} GB free / ${resources.ram_total_gb} GB`
                : 'Not detectable'}
            </p>
          </div>

          <div className="p-3.5 rounded-xl bg-surface-muted border border-border space-y-1">
            <p className="text-slate">GPU Availability</p>
            <p className="font-bold text-ink text-sm">
              {resources?.gpu_available && resources?.gpu_name
                ? `${resources.gpu_name}${resources.gpu_vram_total_mb ? ` (${resources.gpu_vram_total_mb} MB)` : ''}`
                : 'Not detected from WSL2'}
            </p>
          </div>

          <div className="p-3.5 rounded-xl bg-surface-muted border border-border space-y-1">
            <p className="text-slate">AI Queue & Active Model</p>
            <p className="font-bold text-ink text-sm">
              {resources?.queue?.busy
                ? `Running ${resources.queue.active_model || 'model'} (${resources.queue.queued_count} queued)`
                : ollamaHealth?.running_models?.length
                ? `Loaded: ${ollamaHealth.running_models.join(', ')}`
                : 'Idle (0 queued)'}
            </p>
          </div>
        </div>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div className="p-3 rounded-xl bg-surface-muted border border-border">
            <span className="text-slate">Last Successful AI Request: </span>
            <span className="font-semibold text-ink">
              {resources?.queue?.last_success_at || 'None yet in this session'}
            </span>
          </div>
          <div className="p-3 rounded-xl bg-surface-muted border border-border">
            <span className="text-slate">Last AI Error: </span>
            <span className="font-semibold text-ink">
              {resources?.queue?.last_error || 'None'}
            </span>
          </div>
        </div>
      </Card>

      {/* 6. Integration Connection Status */}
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
