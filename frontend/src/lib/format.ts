/**
 * Formatting & user-friendly error translation utilities.
 */

export function formatCurrency(amount: number | null | undefined, currency: string = '₹'): string {
  const num = Number(amount ?? 0);
  const safeNum = Number.isFinite(num) ? num : 0;
  const sign = safeNum < 0 ? '-' : '';
  const abs = Math.abs(safeNum);
  const locale = currency === '₹' ? 'en-IN' : 'en-US';
  return `${sign}${currency}${abs.toLocaleString(locale, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function formatCompactCurrency(amount: number | null | undefined, currency: string = '₹'): string {
  const num = Number(amount ?? 0);
  const safeNum = Number.isFinite(num) ? num : 0;
  const locale = currency === '₹' ? 'en-IN' : 'en-US';
  return `${currency}${safeNum.toLocaleString(locale, {
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  })}`;
}

export function formatDate(dateStr?: string | null): string {
  if (!dateStr) return 'Recent';
  const parsed = new Date(`${dateStr.slice(0, 10)}T00:00:00`);
  if (Number.isNaN(parsed.getTime())) return dateStr;
  return parsed.toLocaleDateString('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  });
}

export function formatMonthLabel(monthKey?: string | null): string {
  if (!monthKey || !/^\d{4}-\d{2}$/.test(monthKey)) return monthKey || '';
  const [y, m] = monthKey.split('-').map(Number);
  const dt = new Date(y, m - 1, 1);
  return dt.toLocaleDateString('en-IN', { month: 'long', year: 'numeric' });
}

export function friendlyErrorMessage(err: unknown, fallback: string = 'Something went wrong. Please try again.'): string {
  const raw = err instanceof Error ? err.message : String(err || '');
  console.error('[App Error]', raw);
  const lower = raw.toLowerCase();

  if (lower.includes('sqlite_busy') || lower.includes('database is locked')) {
    return 'The application is currently processing another operation. Please try again shortly.';
  }
  if (lower.includes('failed to fetch') || lower.includes('networkerror') || lower.includes('load failed')) {
    return 'Unable to reach the local backend server. Please make sure the application server is running.';
  }
  if (lower.includes('http 500') || lower.includes('internal server error')) {
    return 'We could not complete this operation. Your existing transaction data has not been intentionally changed. Please check the operation status.';
  }
  if (lower.includes('http 401') || lower.includes('authentication required')) {
    return 'Authentication is required for this server configuration.';
  }
  if (raw.trim()) {
    return raw;
  }
  return fallback;
}
