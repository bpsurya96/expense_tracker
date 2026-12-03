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
  Activity,
  Play,
} from 'lucide-react';
import { api } from '../../lib/api';
import { friendlyErrorMessage } from '../../lib/format';
import {
  SettingsData,
  SystemStatusResponse,
  OllamaRoleStatus,
  OllamaModelTestResponse,
  AIObservabilitySummary,
} from '../../types';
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

const MODEL_TAG_PATTERN = /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}$/;

export const SettingsScreen: React.FC<SettingsScreenProps> = ({ onSettingsSaved }) => {
  const { showToast } = useToast();
  const [savedSettings, setSavedSettings] = useState<SettingsData | null>(null);
  const [systemStatus, setSystemStatus] = useState<SystemStatusResponse | null>(null);
  const [observability, setObservability] = useState<AIObservabilitySummary | null>(null);

  // Basic preferences
  const [currency, setCurrency] = useState<string>('₹');

  // 5-Role Ollama settings
  const [ollamaHost, setOllamaHost] = useState<string>('http://localhost:11434');
  const [chatModel, setChatModel] = useState<string>('qwen2.5:7b');
  const [reasoningModel, setReasoningModel] = useState<string>('deepseek-r1:8b');
  const [fastModel, setFastModel] = useState<string>('qwen3.5:4b');
  const [visionModel, setVisionModel] = useState<string>('qwen2.5vl:7b');
  const [embedModel, setEmbedModel] = useState<string>('qwen3-embedding:0.6b');

  // Optional explicit fallbacks
  const [chatFallback, setChatFallback] = useState<string>('');
  const [reasoningFallback, setReasoningFallback] = useState<string>('');
  const [fastFallback, setFastFallback] = useState<string>('');
  const [visionFallback, setVisionFallback] = useState<string>('');

  // PaddleOCR settings
  const [enablePaddleOcr, setEnablePaddleOcr] = useState<boolean>(true);
  const [ocrDevice, setOcrDevice] = useState<string>('cpu');
  const [ocrModelName, setOcrModelName] = useState<string>('PP-OCRv6_small');

  // Advanced settings
  const [showAdvanced, setShowAdvanced] = useState<boolean>(false);
  const [enableVision, setEnableVision] = useState<boolean>(true);
  const [enableEmbeddings, setEnableEmbeddings] = useState<boolean>(true);
  const [timeoutSec, setTimeoutSec] = useState<string>('180');
  const [keepAlive, setKeepAlive] = useState<string>('5m');
  const [contextWindow, setContextWindow] = useState<string>('8192');
  const [maxRetries, setMaxRetries] = useState<string>('2');
  const [maxPages, setMaxPages] = useState<string>('6');
  const [maxDim, setMaxDim] = useState<string>('1280');
  const [maxFileMb, setMaxFileMb] = useState<string>('15');

  const [loading, setLoading] = useState<boolean>(true);
  const [saving, setSaving] = useState<boolean>(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [testingOllama, setTestingOllama] = useState<boolean>(false);
  const [testingOcr, setTestingOcr] = useState<boolean>(false);
  const [testingRole, setTestingRole] = useState<string | null>(null);
  const [roleTestResults, setRoleTestResults] = useState<Record<string, OllamaModelTestResponse>>({});
  const [refreshingObs, setRefreshingObs] = useState<boolean>(false);

  const hydrateFromSettings = (data: SettingsData) => {
    setSavedSettings(data);
    setCurrency(data.currency || '₹');
    const ai = data.ai_config;
    setOllamaHost(ai?.ollama_host || 'http://localhost:11434');
    setChatModel(ai?.ollama_chat_model || 'qwen2.5:7b');
    setReasoningModel(ai?.ollama_reasoning_model || 'deepseek-r1:8b');
    setFastModel(ai?.ollama_fast_model || 'qwen3.5:4b');
    setVisionModel(ai?.ollama_vision_model || 'qwen2.5vl:7b');
    setEmbedModel(ai?.ollama_embed_model || 'qwen3-embedding:0.6b');

    setChatFallback(ai?.ollama_chat_fallback_model || '');
    setReasoningFallback(ai?.ollama_reasoning_fallback_model || '');
    setFastFallback(ai?.ollama_fast_fallback_model || '');
    setVisionFallback(ai?.ollama_vision_fallback_model || '');

    setEnableVision(ai?.enable_vision ?? true);
    setEnableEmbeddings(ai?.enable_embeddings ?? true);
    setTimeoutSec(String(ai?.ollama_timeout_seconds ?? 180));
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
    setValidationError(null);
  };

  const loadAll = useCallback(async () => {
    try {
      setLoading(true);
      const [settingsRes, statusRes] = await Promise.all([
        api.getSettings(),
        api.getSystemStatus().catch(() => null),
      ]);
      hydrateFromSettings(settingsRes);
      if (statusRes) {
        setSystemStatus(statusRes);
        if (statusRes.observability) {
          setObservability(statusRes.observability);
        }
      }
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
    chatModel.trim() !== (savedSettings?.ai_config?.ollama_chat_model || 'qwen2.5:7b') ||
    reasoningModel.trim() !== (savedSettings?.ai_config?.ollama_reasoning_model || 'deepseek-r1:8b') ||
    fastModel.trim() !== (savedSettings?.ai_config?.ollama_fast_model || 'qwen3.5:4b') ||
    visionModel.trim() !== (savedSettings?.ai_config?.ollama_vision_model || 'qwen2.5vl:7b') ||
    embedModel.trim() !== (savedSettings?.ai_config?.ollama_embed_model || 'qwen3-embedding:0.6b') ||
    chatFallback.trim() !== (savedSettings?.ai_config?.ollama_chat_fallback_model || '') ||
    reasoningFallback.trim() !== (savedSettings?.ai_config?.ollama_reasoning_fallback_model || '') ||
    fastFallback.trim() !== (savedSettings?.ai_config?.ollama_fast_fallback_model || '') ||
    visionFallback.trim() !== (savedSettings?.ai_config?.ollama_vision_fallback_model || '') ||
    enablePaddleOcr !== (savedSettings?.ocr_config?.enable_paddleocr ?? true) ||
    ocrDevice !== (savedSettings?.ocr_config?.ocr_device || 'cpu') ||
    ocrModelName.trim() !== (savedSettings?.ocr_config?.ocr_model_name || 'PP-OCRv6_small') ||
    enableVision !== (savedSettings?.ai_config?.enable_vision ?? true) ||
    enableEmbeddings !== (savedSettings?.ai_config?.enable_embeddings ?? true) ||
    Number(timeoutSec) !== (savedSettings?.ai_config?.ollama_timeout_seconds ?? 180) ||
    keepAlive.trim() !== (savedSettings?.ai_config?.ollama_keep_alive || '5m') ||
    Number(contextWindow) !== (savedSettings?.ai_config?.ollama_context_window ?? 8192) ||
    Number(maxRetries) !== (savedSettings?.ai_config?.ollama_max_retries ?? 2) ||
    Number(maxPages) !== (savedSettings?.receipt_limits?.max_pages ?? 6) ||
    Number(maxDim) !== (savedSettings?.receipt_limits?.max_image_dimension ?? 1280) ||
    Number(maxFileMb) !== (savedSettings?.receipt_limits?.max_file_size_mb ?? 15)
  );

  const validateBeforeSave = (): string | null => {
    try {
      const parsed = new URL(ollamaHost.trim());
      if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
        return 'Ollama host must start with http:// or https://.';
      }
    } catch {
      return 'Ollama host must be a valid URL (e.g. http://localhost:11434).';
    }

    const requiredModels = [
      { label: 'Main Chat', value: chatModel.trim() },
      { label: 'Reasoning', value: reasoningModel.trim() },
      { label: 'Fast Classifier', value: fastModel.trim() },
      { label: 'Vision', value: visionModel.trim() },
      { label: 'Embedding', value: embedModel.trim() },
    ];
    for (const m of requiredModels) {
      if (!m.value || !MODEL_TAG_PATTERN.test(m.value)) {
        return `Invalid model tag for ${m.label}: '${m.value || '(empty)'}'.`;
      }
    }

    if (reasoningFallback.trim() && reasoningFallback.trim().toLowerCase() === fastModel.trim().toLowerCase()) {
      return 'Reasoning fallback cannot be set to the Fast Classifier model.';
    }

    const tNum = Number(timeoutSec);
    if (!Number.isFinite(tNum) || tNum < 5 || tNum > 600) {
      return 'Request timeout must be between 5 and 600 seconds.';
    }
    const ka = keepAlive.trim();
    if (!ka || !/^(?:-1|\d+(?:\.\d+)?(?:ns|us|µs|ms|s|m|h)?)$/.test(ka)) {
      return "Keep-alive must be a valid duration (e.g. '5m', '30s', '1h', '0', or '-1').";
    }
    const ctxNum = Number(contextWindow);
    if (!Number.isInteger(ctxNum) || ctxNum < 1024 || ctxNum > 131072) {
      return 'Context window must be an integer between 1024 and 131072.';
    }
    const retriesNum = Number(maxRetries);
    if (!Number.isInteger(retriesNum) || retriesNum < 0 || retriesNum > 5) {
      return 'Max retries must be an integer between 0 and 5.';
    }
    return null;
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    const errText = validateBeforeSave();
    if (errText) {
      setValidationError(errText);
      showToast(errText, 'warning');
      return;
    }
    setValidationError(null);

    try {
      setSaving(true);
      const res = await api.updateSettings({
        currency,
        ollama_host: ollamaHost.trim(),
        ollama_chat_model: chatModel.trim(),
        ollama_reasoning_model: reasoningModel.trim(),
        ollama_fast_model: fastModel.trim(),
        ollama_vision_model: visionModel.trim(),
        ollama_embed_model: embedModel.trim(),
        ollama_chat_fallback_model: chatFallback.trim(),
        ollama_reasoning_fallback_model: reasoningFallback.trim(),
        ollama_fast_fallback_model: fastFallback.trim(),
        ollama_vision_fallback_model: visionFallback.trim(),
        enable_vision: enableVision,
        enable_embeddings: enableEmbeddings,
        enable_paddleocr: enablePaddleOcr,
        ocr_device: ocrDevice,
        ocr_model_name: ocrModelName.trim(),
        ollama_timeout_seconds: Number(timeoutSec) || 180,
        ollama_keep_alive: keepAlive.trim() || '5m',
        ollama_context_window: Number(contextWindow) || 8192,
        ollama_max_retries: Number(maxRetries) >= 0 ? Number(maxRetries) : 2,
        receipt_max_pages: Number(maxPages) || 6,
        receipt_max_image_dimension: Number(maxDim) || 1280,
        receipt_max_file_size_mb: Number(maxFileMb) || 15,
      });
      if (!res?.ok || !res?.settings) {
        throw new Error('Failed to save settings.');
      }
      setRoleTestResults({});
      const [reloadedSettings, freshStatus] = await Promise.all([
        api.getSettings().catch(() => res.settings),
        api.getSystemStatus().catch(() => null),
      ]);
      hydrateFromSettings(reloadedSettings);
      onSettingsSaved?.(reloadedSettings);
      if (freshStatus) {
        setSystemStatus(freshStatus);
        if (freshStatus.observability) setObservability(freshStatus.observability);
      }
      showToast('Settings saved and applied immediately without restart.', 'success');
    } catch (err) {
      const msg = friendlyErrorMessage(err, 'Failed to save settings.');
      setValidationError(msg);
      showToast(msg, 'danger');
    } finally {
      setSaving(false);
    }
  };

  const handleTestOllama = async () => {
    try {
      setTestingOllama(true);
      const res = await api.testOllamaConnection(ollamaHost.trim());
      setSystemStatus((prev) =>
        prev
          ? { ...prev, ollama: res }
          : {
              ollama: res,
              ocr: {
                enabled: enablePaddleOcr,
                available: false,
                status: enablePaddleOcr ? 'Not Checked' : 'Disabled',
                device: ocrDevice,
                model_name: ocrModelName,
                python_path: '.venv-ocr/bin/python',
              },
              resources: {
                ram_total_gb: null,
                ram_available_gb: null,
                ram_used_pct: null,
                gpu_available: null,
                gpu_name: null,
                gpu_vram_total_mb: null,
                gpu_vram_free_mb: null,
                queue: {
                  queued_count: 0,
                  busy: false,
                  active_task: null,
                  active_model: null,
                  last_success_at: null,
                  last_error: null,
                  last_error_at: null,
                  total_requests: 0,
                },
              },
            }
      );
      if (res.connected) {
        showToast(
          res.status === 'Ready'
            ? `Ollama is ready (${res.latency_ms}ms) with ${res.installed_models.length} model(s).`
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

  const handleTestRoleModel = async (roleKey: string, modelName: string) => {
    try {
      setTestingRole(roleKey);
      const res = await api.testOllamaRoleModel(roleKey, modelName.trim(), ollamaHost.trim());
      setRoleTestResults((prev) => ({ ...prev, [roleKey]: res }));
      if (res.ok) {
        showToast(`${roleKey}: '${res.resolved_model}' responded in ${res.elapsed_ms}ms.`, 'success');
      } else {
        showToast(res.error || `Model test failed for ${roleKey}.`, 'warning');
      }
      const obs = await api.getAiObservability().catch(() => null);
      if (obs) setObservability(obs);
    } catch (err) {
      showToast(friendlyErrorMessage(err, `Failed to test ${roleKey} model.`), 'danger');
    } finally {
      setTestingRole(null);
    }
  };

  const handleRefreshObservability = async () => {
    try {
      setRefreshingObs(true);
      const [statusRes, obsRes] = await Promise.all([
        api.getSystemStatus().catch(() => null),
        api.getAiObservability().catch(() => null),
      ]);
      if (statusRes) setSystemStatus(statusRes);
      if (obsRes) setObservability(obsRes);
    } finally {
      setRefreshingObs(false);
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
      <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-5xl mx-auto">
        <LoadingSkeleton className="h-44" />
        <LoadingSkeleton className="h-64" />
      </div>
    );
  }

  const ollamaHealth = systemStatus?.ollama;
  const ocrHealth = systemStatus?.ocr;
  const resources = systemStatus?.resources;
  const installedModels = ollamaHealth?.installed_models || [];
  const roleResolutions = savedSettings?.ai_config?.role_resolutions || {};

  const ollamaTone =
    ollamaHealth?.status === 'Ready'
      ? 'success'
      : ollamaHealth?.status === 'Incompatible Model'
      ? 'danger'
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

  const roleBadge = (roleStatus?: OllamaRoleStatus, enabled?: boolean) => {
    if (enabled === false) return <Badge tone="neutral">Disabled</Badge>;
    if (!ollamaHealth?.connected) return <Badge tone="neutral">Not Checked</Badge>;
    if (roleStatus?.installed && roleStatus?.compatible === false) {
      return <Badge tone="danger">Incompatible</Badge>;
    }
    if (roleStatus?.loaded) return <Badge tone="teal">Loaded</Badge>;
    return roleStatus?.installed ? <Badge tone="success">Installed</Badge> : <Badge tone="warning">Missing</Badge>;
  };

  const roleCards = [
    {
      key: 'main_chat',
      title: 'Main Chat',
      value: chatModel,
      setter: setChatModel,
      fallbackValue: chatFallback,
      fallbackSetter: setChatFallback,
      enabled: true,
      desc: 'General conversation, spending summaries, explanations, and simple SQL',
      placeholder: 'qwen2.5:7b',
    },
    {
      key: 'reasoning',
      title: 'Reasoning',
      value: reasoningModel,
      setter: setReasoningModel,
      fallbackValue: reasoningFallback,
      fallbackSetter: setReasoningFallback,
      enabled: true,
      desc: 'Multi-step analysis, month comparisons, anomaly detection, and complex SQL',
      placeholder: 'deepseek-r1:8b',
    },
    {
      key: 'fast_classifier',
      title: 'Fast Classifier',
      value: fastModel,
      setter: setFastModel,
      fallbackValue: fastFallback,
      fallbackSetter: setFastFallback,
      enabled: true,
      desc: 'SMS categorisation, merchant classification, and lightweight text extraction',
      placeholder: 'qwen3.5:4b',
    },
    {
      key: 'vision',
      title: 'Vision',
      value: visionModel,
      setter: setVisionModel,
      fallbackValue: visionFallback,
      fallbackSetter: setVisionFallback,
      enabled: enableVision,
      desc: 'Receipt photos, line items, discounts, taxes, and visual verification',
      placeholder: 'qwen2.5vl:7b',
    },
    {
      key: 'embedding',
      title: 'Embedding',
      value: embedModel,
      setter: setEmbedModel,
      fallbackValue: '',
      fallbackSetter: undefined,
      enabled: enableEmbeddings,
      desc: 'Semantic retrieval, product matching, and vector embeddings (/api/embed)',
      placeholder: 'qwen3-embedding:0.6b',
    },
  ];

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-5xl mx-auto">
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

        {/* 2. Role-Based Ollama Local AI Card */}
        <Card className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="w-9 h-9 rounded-xl bg-accent-subtle text-accent flex items-center justify-center">
                <Bot className="w-4 h-4" />
              </div>
              <div>
                <h3 className="font-bold text-ink text-base">Role-Based Ollama Local AI</h3>
                <p className="text-xs text-slate">
                  5 logical roles sharing 1 active GPU model slot at a time (sequential switching, no restart required)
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
                ? `Detected WSL2 Windows gateway IP: ${ollamaHealth.wsl_windows_gateway_ip} (use http://${ollamaHealth.wsl_windows_gateway_ip}:11434 if localhost is unreachable)`
                : 'Use http://localhost:11434 or your Windows host IP from WSL2.'
            }
          />

          {installedModels.length > 0 && (
            <div className="p-3 rounded-xl bg-surface-muted border border-border text-xs flex flex-wrap items-center gap-1.5">
              <span className="font-semibold text-ink mr-1">Discovered in Ollama:</span>
              {installedModels.map((m) => (
                <Badge key={m} tone="neutral">
                  {m}
                </Badge>
              ))}
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
            {roleCards.map((rc) => {
              const roleStatus = ollamaHealth?.roles?.[rc.key];
              const resMeta = roleResolutions[rc.key];
              const configuredModel = roleStatus?.configured_model || resMeta?.configured_model || rc.value;
              const resolvedModel = roleStatus?.resolved_model || resMeta?.resolved_model || rc.value;
              const sourceLabel = roleStatus?.source || resMeta?.source || 'default';
              const testRes = roleTestResults[rc.key];

              return (
                <div key={rc.key} className="p-3.5 rounded-xl bg-surface-muted border border-border space-y-2.5 flex flex-col justify-between">
                  <div className="space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-ink">{rc.title}</span>
                      {roleBadge(roleStatus, rc.enabled)}
                    </div>

                    {installedModels.length > 0 && (
                      <select
                        aria-label={`${rc.title} installed model selector`}
                        value={installedModels.includes(rc.value) ? rc.value : '__custom__'}
                        onChange={(e) => {
                          if (e.target.value !== '__custom__') {
                            rc.setter(e.target.value);
                          }
                        }}
                        className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-surface text-xs text-ink"
                      >
                        {installedModels.map((m) => (
                          <option key={m} value={m}>
                            {m}
                          </option>
                        ))}
                        {!installedModels.includes(rc.value) && (
                          <option value="__custom__">Custom: {rc.value}</option>
                        )}
                      </select>
                    )}

                    <input
                      type="text"
                      aria-label={`${rc.title} model name`}
                      value={rc.value}
                      onChange={(e) => rc.setter(e.target.value)}
                      placeholder={rc.placeholder}
                      className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-surface text-xs font-mono text-ink"
                    />

                    <div className="text-[11px] text-slate space-y-0.5">
                      <p>{rc.desc}</p>
                      <p className="text-[10px]">
                        Configured: <code className="font-mono text-ink">{configuredModel}</code>
                      </p>
                      <p className="text-[10px]">
                        Active resolved: <code className="font-mono text-ink">{resolvedModel}</code> ({sourceLabel})
                      </p>
                      {rc.fallbackValue && (
                        <p className="text-[10px]">
                          Explicit fallback: <code className="font-mono text-ink">{rc.fallbackValue}</code>
                        </p>
                      )}
                      {roleStatus?.installed && roleStatus?.compatible === false && (
                        <p className="text-[10px] text-danger font-semibold pt-0.5">
                          {roleStatus.compatibility_error || `Incompatible model for ${rc.title}.`}
                        </p>
                      )}
                    </div>
                  </div>

                  <div className="pt-1 flex items-center justify-between gap-2">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      loading={testingRole === rc.key}
                      icon={<Play className="w-3 h-3" />}
                      onClick={() => handleTestRoleModel(rc.key, rc.value)}
                    >
                      Test Model
                    </Button>
                    {testRes && (
                      <span className={`text-[10px] font-semibold ${testRes.ok ? 'text-brand' : 'text-danger'}`}>
                        {testRes.ok ? `OK (${testRes.elapsed_ms}ms)` : testRes.error_type || 'Failed'}
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          {validationError && (
            <div className="p-3 rounded-xl bg-danger-bg border border-danger-border text-xs text-danger font-medium">
              {validationError}
            </div>
          )}

          {ollamaHealth && !ollamaHealth.connected && (
            <div className="p-3.5 rounded-xl bg-warning-bg border border-warning-border text-xs text-warning space-y-1.5">
              <p className="font-bold flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4" />
                Ollama is currently unreachable — deterministic rules & non-AI features continue working normally
              </p>
              <p>
                Make sure Ollama is running on Windows. If connecting from WSL2, allow local WSL access on port 11434 or set OLLAMA_HOST to{' '}
                <code className="font-mono">
                  http://{ollamaHealth.wsl_windows_gateway_ip || '<WINDOWS_HOST_IP>'}:11434
                </code>.
              </p>
            </div>
          )}

          {ollamaHealth && ollamaHealth.connected && ollamaHealth.incompatible_roles && ollamaHealth.incompatible_roles.length > 0 && (
            <div className="p-3.5 rounded-xl bg-danger-bg border border-danger-border text-xs text-danger space-y-1.5">
              <p className="font-bold flex items-center gap-1.5">
                <AlertTriangle className="w-4 h-4" />
                Incompatible model capability detected — assign a compatible model for each flagged role:
              </p>
              <div className="space-y-1 text-[11px]">
                {ollamaHealth.incompatible_roles.map((inc) => (
                  <div key={inc.role} className="px-2.5 py-1.5 rounded bg-surface border border-danger-border text-ink">
                    <span className="font-semibold">{inc.label}</span> (<code className="font-mono">{inc.model}</code>):{' '}
                    {inc.error || `Requires '${inc.required_capability}' capability.`}
                  </div>
                ))}
              </div>
            </div>
          )}

          {ollamaHealth && ollamaHealth.connected && ollamaHealth.missing_install_commands.length > 0 && (
            <div className="p-3.5 rounded-xl bg-warning-bg border border-warning-border text-xs text-warning space-y-1.5">
              <p className="font-bold flex items-center gap-1.5">
                <Terminal className="w-4 h-4" />
                Missing configured model(s) — pull manually in Windows Terminal / PowerShell (never auto-downloaded):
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
              <h3 className="font-bold text-ink text-sm">Advanced AI, Explicit Fallbacks & Receipt Limits</h3>
              <p className="text-xs text-slate">
                Context window, timeouts, explicit role fallbacks, feature toggles, and upload limits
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
                  <span>Enable Vision receipt image inspection</span>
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

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                <Input
                  label="Main Chat Fallback (Optional)"
                  value={chatFallback}
                  onChange={(e) => setChatFallback(e.target.value)}
                  placeholder="Optional fallback tag"
                />
                <Input
                  label="Reasoning Fallback (Optional)"
                  value={reasoningFallback}
                  onChange={(e) => setReasoningFallback(e.target.value)}
                  placeholder="Never classifier"
                />
                <Input
                  label="Fast Classifier Fallback (Optional)"
                  value={fastFallback}
                  onChange={(e) => setFastFallback(e.target.value)}
                  placeholder="Optional fallback tag"
                />
                <Input
                  label="Vision Fallback (Optional)"
                  value={visionFallback}
                  onChange={(e) => setVisionFallback(e.target.value)}
                  placeholder="Optional vision tag"
                />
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

              <p className="text-[11px] text-slate">
                Note: Model selections, timeouts, and toggles apply immediately without restarting the app. Changing server-side{' '}
                <code className="font-mono">OLLAMA_NUM_PARALLEL</code> or{' '}
                <code className="font-mono">OLLAMA_MAX_LOADED_MODELS</code> in Windows environment variables requires restarting the Ollama service.
              </p>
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

      {/* 5. AI Model Usage & Observability Card */}
      <Card className="space-y-4">
        <CardHeader
          title="AI Model Usage & Observability"
          subtitle="Live invocation telemetry across models and agents (raw prompts and financial payloads are never stored)"
          action={
            <Button
              type="button"
              variant="outline"
              size="sm"
              loading={refreshingObs}
              icon={<RefreshCw className="w-3.5 h-3.5" />}
              onClick={handleRefreshObservability}
            >
              Refresh
            </Button>
          }
        />

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs">
          <div className="p-3 rounded-xl bg-surface-muted border border-border">
            <p className="text-slate">Total Model Calls</p>
            <p className="font-bold text-ink text-base mt-0.5">{observability?.total_calls ?? 0}</p>
          </div>
          <div className="p-3 rounded-xl bg-surface-muted border border-border">
            <p className="text-slate">Succeeded</p>
            <p className="font-bold text-brand text-base mt-0.5">{observability?.success_count ?? 0}</p>
          </div>
          <div className="p-3 rounded-xl bg-surface-muted border border-border">
            <p className="text-slate">Failed</p>
            <p className="font-bold text-danger text-base mt-0.5">{observability?.failure_count ?? 0}</p>
          </div>
          <div className="p-3 rounded-xl bg-surface-muted border border-border">
            <p className="text-slate">Avg Response</p>
            <p className="font-bold text-ink text-base mt-0.5">{observability?.avg_duration_ms ?? 0} ms</p>
          </div>
          <div className="p-3 rounded-xl bg-surface-muted border border-border">
            <p className="text-slate">Fallback Events</p>
            <p className="font-bold text-ink text-base mt-0.5">{observability?.fallback_count ?? 0}</p>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div className="p-3.5 rounded-xl bg-surface-muted border border-border space-y-2">
            <p className="font-bold text-ink flex items-center gap-1.5">
              <Activity className="w-3.5 h-3.5 text-accent" />
              Calls by Model
            </p>
            {observability?.calls_by_model?.length ? (
              <div className="space-y-1.5">
                {observability.calls_by_model.map((row) => (
                  <div key={row.model} className="flex items-center justify-between gap-2 py-1 border-b border-border-subtle last:border-0">
                    <code className="font-mono text-ink truncate">{row.model}</code>
                    <span className="text-slate shrink-0">
                      {row.calls} calls ({row.success_count} ok / {row.failure_count} err) • {row.avg_duration_ms}ms
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-slate">No model invocations recorded yet.</p>
            )}
          </div>

          <div className="p-3.5 rounded-xl bg-surface-muted border border-border space-y-2">
            <p className="font-bold text-ink flex items-center gap-1.5">
              <Bot className="w-3.5 h-3.5 text-brand" />
              Calls by Agent
            </p>
            {observability?.calls_by_agent?.length ? (
              <div className="space-y-1.5">
                {observability.calls_by_agent.map((row) => (
                  <div key={row.agent_name} className="flex items-center justify-between gap-2 py-1 border-b border-border-subtle last:border-0">
                    <span className="font-medium text-ink truncate">{row.agent_name}</span>
                    <span className="text-slate shrink-0">
                      {row.calls} calls ({row.success_count} ok) • {row.avg_duration_ms}ms
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-slate">No agent invocations recorded yet.</p>
            )}
          </div>
        </div>

        {observability?.recent_errors && observability.recent_errors.length > 0 && (
          <div className="p-3.5 rounded-xl bg-warning-bg border border-warning-border text-xs space-y-2">
            <p className="font-bold text-warning">Recent Model Errors</p>
            <div className="space-y-1.5">
              {observability.recent_errors.slice(0, 5).map((err) => (
                <div key={err.request_id} className="p-2 rounded-lg bg-surface border border-border text-[11px] flex flex-wrap justify-between gap-2">
                  <span className="font-semibold text-ink">
                    {err.agent_name} [{err.model_role}] • <code className="font-mono">{err.actual_model_name}</code>
                  </span>
                  <span className="text-danger">{err.error_category || 'error'}: {err.error_message || 'Failed'}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </Card>

      {/* 6. System Resources Card */}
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

      {/* 7. Integration Connection Status */}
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
