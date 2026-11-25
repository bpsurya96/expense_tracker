import React from 'react';

export type BadgeTone = 'neutral' | 'brand' | 'teal' | 'success' | 'warning' | 'danger';

interface BadgeProps {
  tone?: BadgeTone;
  children: React.ReactNode;
  icon?: React.ReactNode;
  className?: string;
}

const TONE_CLASSES: Record<BadgeTone, string> = {
  neutral: 'bg-surface-muted text-slate border-border',
  brand: 'bg-brand-subtle text-brand border-brand/15',
  teal: 'bg-accent-subtle text-accent border-accent/20',
  success: 'bg-success-bg text-success border-success-border',
  warning: 'bg-warning-bg text-warning border-warning-border',
  danger: 'bg-danger-bg text-danger border-danger-border',
};

export const Badge: React.FC<BadgeProps> = ({ tone = 'neutral', children, icon, className = '' }) => {
  return (
    <span
      className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold border ${TONE_CLASSES[tone]} ${className}`}
    >
      {icon && <span className="shrink-0">{icon}</span>}
      <span>{children}</span>
    </span>
  );
};
