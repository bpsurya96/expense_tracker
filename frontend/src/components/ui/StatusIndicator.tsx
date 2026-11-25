import React from 'react';

interface StatusIndicatorProps {
  tone: 'success' | 'warning' | 'danger' | 'neutral';
  label: string;
  pulse?: boolean;
}

const DOT_COLOR = {
  success: 'bg-success',
  warning: 'bg-warning',
  danger: 'bg-danger',
  neutral: 'bg-muted',
};

const TEXT_COLOR = {
  success: 'text-success',
  warning: 'text-warning',
  danger: 'text-danger',
  neutral: 'text-slate',
};

export const StatusIndicator: React.FC<StatusIndicatorProps> = ({ tone, label, pulse = false }) => (
  <span className={`inline-flex items-center gap-2 text-xs font-semibold ${TEXT_COLOR[tone]}`}>
    <span className={`w-2 h-2 rounded-full ${DOT_COLOR[tone]} ${pulse ? 'animate-pulse' : ''}`} />
    <span>{label}</span>
  </span>
);
