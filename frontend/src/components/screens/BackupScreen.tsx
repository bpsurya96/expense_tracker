import React, { useState, useEffect, useCallback } from 'react';
import {
  ShieldCheck,
  ShieldAlert,
  HardDrive,
  Cloud,
  FileArchive,
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  XCircle,
} from 'lucide-react';
import { api } from '../../lib/api';
import { friendlyErrorMessage } from '../../lib/format';
import { BackupStatus } from '../../types';
import { Card, Badge, Button, StatusIndicator, LoadingSkeleton, useToast } from '../ui';

interface BackupScreenProps {
  currentMonth: string;
  onBackupCompleted?: () => void;
}

export const BackupScreen: React.FC<BackupScreenProps> = ({
  currentMonth,
  onBackupCompleted,
}) => {
  const { showToast } = useToast();
  const [status, setStatus] = useState<BackupStatus | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [backingUp, setBackingUp] = useState<boolean>(false);
  const [banner, setBanner] = useState<{
    tone: 'success' | 'warning' | 'danger';
    title: string;
    detail: string;
  } | null>(null);

  const loadStatus = useCallback(async () => {
    try {
      setLoading(true);
      const res = await api.getBackupStatus();
      setStatus(res);
    } catch (err) {
      showToast(friendlyErrorMessage(err, 'Failed to load backup status.'), 'danger');
    } finally {
      setLoading(false);
    }
  }, [showToast]);

  useEffect(() => {
    void loadStatus();
  }, [loadStatus]);

  const handleBackupNow = async () => {
    try {
      setBackingUp(true);
      setBanner(null);
      const res = await api.triggerBackup(currentMonth, true);

      if (res.current_status) {
        setStatus(res.current_status);
      } else {
        await loadStatus();
      }

      if (res.ok && res.status === 'COMPLETED') {
        setBanner({
          tone: 'success',
          title: `Backup completed and verified for ${currentMonth}`,
          detail:
            'Local SQLite copy passed integrity & row-count checks, Google Sheets snapshot saved, receipt archive verified, and Drive uploads confirmed. Operational sheets were not modified.',
        });
        showToast('Backup completed and verified.', 'success');
      } else if (res.status === 'PARTIAL') {
        const errors = Array.isArray(res.validation_errors) ? res.validation_errors.join(' ') : '';
        setBanner({
          tone: 'warning',
          title: `Partial backup completed for ${currentMonth}`,
          detail:
            errors ||
            'Local SQLite backup passed integrity checks, but cloud upload or receipt verification was incomplete.',
        });
        showToast('Local backup succeeded; cloud or receipt checks were incomplete.', 'warning');
      } else {
        const errors = Array.isArray(res.validation_errors) ? res.validation_errors.join(' ') : '';
        setBanner({
          tone: 'danger',
          title: `Backup failed for ${currentMonth}`,
          detail:
            errors ||
            'Verification checks did not pass. No operational Google Sheets data was cleared.',
        });
        showToast('Backup verification failed. Check details on screen.', 'danger');
      }

      onBackupCompleted?.();
    } catch (err) {
      const msg = friendlyErrorMessage(err, 'Backup operation could not be completed.');
      setBanner({
        tone: 'danger',
        title: 'Backup operation failed',
        detail: msg,
      });
      showToast(msg, 'danger');
    } finally {
      setBackingUp(false);
    }
  };

  if (loading && !status) {
    return (
      <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-5xl mx-auto">
        <LoadingSkeleton className="h-36" />
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <LoadingSkeleton className="h-44" />
          <LoadingSkeleton className="h-44" />
          <LoadingSkeleton className="h-44" />
        </div>
      </div>
    );
  }

  const badgeTone =
    status?.status_color === 'sage'
      ? 'success'
      : status?.status_color === 'crimson'
      ? 'danger'
      : 'warning';

  const localTone = status?.local_backup_status === 'Completed' ? 'success' : 'warning';
  const integrityTone =
    status?.db_integrity_status === 'Verified'
      ? 'success'
      : status?.db_integrity_status === 'Not Checked'
      ? 'neutral'
      : 'warning';
  const driveTone =
    status?.drive_backup_status === 'Verified'
      ? 'success'
      : status?.drive_backup_status === 'Incomplete / Failed'
      ? 'danger'
      : 'warning';
  const receiptTone =
    status?.receipt_archive_status === 'Completed'
      ? 'success'
      : status?.missing_receipts_count
      ? 'danger'
      : 'warning';

  return (
    <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-5xl mx-auto">
      {/* 1. Protection Overview */}
      <Card className="space-y-4">
        <div className="flex flex-col sm:flex-row justify-between items-start sm:items-center gap-4">
          <div className="flex items-start gap-3.5">
            <div
              className={`w-12 h-12 rounded-2xl flex items-center justify-center shrink-0 ${
                badgeTone === 'success'
                  ? 'bg-success-bg text-success'
                  : badgeTone === 'danger'
                  ? 'bg-danger-bg text-danger'
                  : 'bg-warning-bg text-warning'
              }`}
            >
              {badgeTone === 'danger' ? (
                <ShieldAlert className="w-6 h-6" />
              ) : (
                <ShieldCheck className="w-6 h-6" />
              )}
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-lg font-bold text-ink">Data Protection Centre</h3>
                <Badge tone={badgeTone}>{status?.status || 'Unknown'}</Badge>
              </div>
              <div className="text-xs text-slate mt-1 space-y-0.5">
                <p>
                  Last successful backup:{' '}
                  <strong className="text-ink">{status?.last_successful_backup_time || 'Never'}</strong>
                </p>
                <p>
                  Last execution status:{' '}
                  <strong className="text-ink">{status?.last_execution_status || 'NEVER'}</strong>
                  {status?.last_run_time && status.last_run_time !== 'Never'
                    ? ` (${status.last_run_time})`
                    : ''}
                </p>
              </div>
            </div>
          </div>

          <Button
            variant="primary"
            size="md"
            loading={backingUp}
            icon={<RefreshCw className={`w-4 h-4 ${backingUp ? 'animate-spin' : ''}`} />}
            onClick={handleBackupNow}
          >
            {backingUp ? 'Running Verified Backup...' : `Backup Now (${currentMonth})`}
          </Button>
        </div>

        {banner && (
          <div
            className={`p-4 rounded-xl border text-xs flex items-start gap-3 ${
              banner.tone === 'success'
                ? 'bg-success-bg border-success-border text-success'
                : banner.tone === 'warning'
                ? 'bg-warning-bg border-warning-border text-warning'
                : 'bg-danger-bg border-danger-border text-danger'
            }`}
          >
            {banner.tone === 'success' ? (
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
            ) : banner.tone === 'warning' ? (
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
            ) : (
              <XCircle className="w-4 h-4 shrink-0 mt-0.5" />
            )}
            <div>
              <p className="font-bold">{banner.title}</p>
              <p className="mt-0.5 leading-relaxed">{banner.detail}</p>
            </div>
          </div>
        )}

        {!banner && status?.validation_errors && status.validation_errors.length > 0 && (
          <div className="p-3.5 rounded-xl bg-warning-bg border border-warning-border text-xs text-warning space-y-1">
            <p className="font-bold">Last Run Verification Notes</p>
            {status.validation_errors.map((errMsg, idx) => (
              <p key={idx}>• {errMsg}</p>
            ))}
          </div>
        )}
      </Card>

      {/* 2. Verification Breakdown Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Card className="space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-brand">
              <HardDrive className="w-4 h-4" />
              <h4 className="font-bold text-sm text-ink">Local SQLite Backup</h4>
            </div>
            <StatusIndicator tone={localTone} label={status?.local_backup_status || 'Unknown'} />
          </div>
          <p className="text-xs text-slate leading-relaxed">
            Point-in-time WAL backup verified with <code className="font-mono">PRAGMA quick_check</code>,
            table row-count matching, and SHA-256 checksum.
          </p>
          <div className="pt-2 border-t border-border-subtle space-y-1 text-xs">
            <div className="flex justify-between">
              <span className="text-slate">DB Integrity:</span>
              <StatusIndicator tone={integrityTone} label={status?.db_integrity_status || 'Unknown'} />
            </div>
            <div className="flex justify-between text-slate">
              <span>Local snapshots:</span>
              <strong className="text-ink tabular-nums">
                {status?.available_snapshots_count || 0} total ({status?.available_db_snapshots || 0} DB,{' '}
                {status?.available_json_snapshots || 0} JSON)
              </strong>
            </div>
          </div>
        </Card>

        <Card className="space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-brand">
              <Cloud className="w-4 h-4" />
              <h4 className="font-bold text-sm text-ink">Google Drive Backup</h4>
            </div>
            <StatusIndicator tone={driveTone} label={status?.drive_backup_status || 'Unknown'} />
          </div>
          <p className="text-xs text-slate leading-relaxed">
            Uploads SQLite backup, spreadsheet copy, and monthly receipt ZIP to{' '}
            <strong className="text-ink">{status?.cloud_destination || 'Google Drive'}</strong> and
            verifies file presence.
          </p>
          <div className="pt-2 border-t border-border-subtle text-xs flex justify-between text-slate">
            <span>Sheet ID:</span>
            <span className="font-mono text-ink">
              {status?.active_spreadsheet_id
                ? `${status.active_spreadsheet_id.slice(0, 10)}...`
                : 'Not configured'}
            </span>
          </div>
        </Card>

        <Card className="space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-brand">
              <FileArchive className="w-4 h-4" />
              <h4 className="font-bold text-sm text-ink">Receipt Archive (ZIP)</h4>
            </div>
            <StatusIndicator tone={receiptTone} label={status?.receipt_archive_status || 'Pending'} />
          </div>
          <p className="text-xs text-slate leading-relaxed">
            Packages monthly receipt images with a manifest and validates archive CRC32 integrity.
          </p>
          <div className="pt-2 border-t border-border-subtle space-y-1 text-xs">
            <div className="flex justify-between text-slate">
              <span>Archived receipts:</span>
              <strong className="text-ink tabular-nums">{status?.archived_receipts_count || 0}</strong>
            </div>
            <div className="flex justify-between text-slate">
              <span>Missing receipts:</span>
              <strong
                className={`tabular-nums ${
                  (status?.missing_receipts_count || 0) > 0 ? 'text-danger' : 'text-success'
                }`}
              >
                {status?.missing_receipts_count || 0}
              </strong>
            </div>
            <div className="flex justify-between text-slate">
              <span>ZIP archives stored:</span>
              <strong className="text-ink tabular-nums">{status?.available_bill_archives || 0}</strong>
            </div>
          </div>
        </Card>
      </div>

      {/* 3. Non-Destructive Guarantee */}
      <Card padding="sm" className="bg-surface-muted">
        <p className="text-xs font-bold text-ink">Safe On-Demand Backup Guarantee</p>
        <p className="text-xs text-slate mt-1 leading-relaxed">
          On-demand backups triggered from the web app never clear or modify rows in your operational
          Google Sheets. Operational sheet cleansing is strictly reserved for verified month-end
          archival runs where all database, receipt, and cloud checks pass.
        </p>
      </Card>
    </div>
  );
};
