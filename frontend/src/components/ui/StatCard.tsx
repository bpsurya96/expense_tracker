import React from 'react';
import { Card } from './Card';

interface StatCardProps {
  label: string;
  value: string | number;
  icon: React.ReactNode;
  iconTone?: 'brand' | 'action' | 'teal' | 'warning' | 'danger' | 'success';
  footer?: React.ReactNode;
  onClick?: () => void;
}

const ICON_TONE_CLASSES: Record<NonNullable<StatCardProps['iconTone']>, string> = {
  brand: 'bg-brand-subtle text-brand',
  action: 'bg-action-subtle text-action',
  teal: 'bg-accent-subtle text-accent',
  warning: 'bg-warning-bg text-warning',
  danger: 'bg-danger-bg text-danger',
  success: 'bg-success-bg text-success',
};

export const StatCard: React.FC<StatCardProps> = ({
  label,
  value,
  icon,
  iconTone = 'brand',
  footer,
  onClick,
}) => {
  return (
    <Card
      padding="md"
      hoverable={Boolean(onClick)}
      onClick={onClick}
      className={`flex flex-col justify-between ${onClick ? 'cursor-pointer group' : ''}`}
    >
      <div>
        <div className="flex items-center justify-between gap-2 mb-3">
          <span className="text-[11px] font-semibold text-slate uppercase tracking-wider">{label}</span>
          <div className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${ICON_TONE_CLASSES[iconTone]}`}>
            {icon}
          </div>
        </div>
        <div className="text-2xl font-bold text-ink tracking-tight tabular-nums">{value}</div>
      </div>
      {footer && <div className="mt-3.5 pt-3 border-t border-border-subtle">{footer}</div>}
    </Card>
  );
};
