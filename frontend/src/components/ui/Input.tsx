import React from 'react';

interface InputProps extends React.InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  helperText?: string;
  error?: string;
  leftAddon?: React.ReactNode;
}

export const Input: React.FC<InputProps> = ({
  label,
  helperText,
  error,
  leftAddon,
  className = '',
  id,
  ...props
}) => {
  const inputId = id || (label ? label.toLowerCase().replace(/\s+/g, '-') : undefined);
  return (
    <div className="space-y-1.5">
      {label && (
        <label htmlFor={inputId} className="block text-xs font-semibold text-ink">
          {label}
        </label>
      )}
      <div className="relative">
        {leftAddon && (
          <div className="absolute left-3 top-1/2 -translate-y-1/2 text-slate pointer-events-none">
            {leftAddon}
          </div>
        )}
        <input
          id={inputId}
          className={`w-full rounded-xl border ${
            error ? 'border-danger focus:border-danger' : 'border-border focus:border-accent'
          } bg-surface text-sm text-ink placeholder:text-muted ${
            leftAddon ? 'pl-9' : 'px-3.5'
          } pr-3.5 py-2.5 transition-colors focus:outline-none focus:ring-2 focus:ring-accent/20 disabled:bg-surface-muted disabled:text-slate ${className}`}
          {...props}
        />
      </div>
      {error ? (
        <p className="text-[11px] font-medium text-danger">{error}</p>
      ) : helperText ? (
        <p className="text-[11px] text-slate">{helperText}</p>
      ) : null}
    </div>
  );
};

interface SelectProps extends React.SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  helperText?: string;
}

export const Select: React.FC<SelectProps> = ({
  label,
  helperText,
  className = '',
  id,
  children,
  ...props
}) => {
  const selectId = id || (label ? label.toLowerCase().replace(/\s+/g, '-') : undefined);
  return (
    <div className="space-y-1.5">
      {label && (
        <label htmlFor={selectId} className="block text-xs font-semibold text-ink">
          {label}
        </label>
      )}
      <select
        id={selectId}
        className={`w-full rounded-xl border border-border bg-surface text-xs sm:text-sm font-medium text-ink px-3.5 py-2.5 focus:outline-none focus:ring-2 focus:ring-accent/20 focus:border-accent transition-colors ${className}`}
        {...props}
      >
        {children}
      </select>
      {helperText && <p className="text-[11px] text-slate">{helperText}</p>}
    </div>
  );
};
