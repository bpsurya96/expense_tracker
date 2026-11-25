import React from 'react';

interface ProgressBarProps {
  value: number;
  tone?: 'action' | 'teal' | 'warning' | 'danger' | 'brand';
  heightClass?: string;
  ariaLabel?: string;
}

const BAR_TONES: Record<NonNullable<ProgressBarProps['tone']>, string> = {
  action: 'bg-action',
  teal: 'bg-accent',
  warning: 'bg-warning',
  danger: 'bg-danger',
  brand: 'bg-brand',
};

export const ProgressBar: React.FC<ProgressBarProps> = ({
  value,
  tone = 'action',
  heightClass = 'h-2',
  ariaLabel = 'Progress',
}) => {
  const clamped = Math.max(0, Math.min(100, Number.isFinite(value) ? value : 0));
  return (
    <div
      role="progressbar"
      aria-label={ariaLabel}
      aria-valuenow={Math.round(clamped)}
      aria-valuemin={0}
      aria-valuemax={100}
      className={`w-full bg-border-subtle rounded-full overflow-hidden ${heightClass}`}
    >
      <div
        className={`h-full rounded-full transition-all duration-300 ${BAR_TONES[tone]}`}
        style={{ width: `${clamped}%` }}
      />
    </div>
  );
};
