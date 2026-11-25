import React from 'react';

interface EmptyStateProps {
  icon: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
}

export const EmptyState: React.FC<EmptyStateProps> = ({ icon, title, description, action }) => (
  <div className="p-10 sm:p-14 text-center bg-surface border border-dashed border-border rounded-2xl">
    <div className="w-12 h-12 rounded-2xl bg-surface-muted text-slate flex items-center justify-center mx-auto mb-3 border border-border-subtle">
      {icon}
    </div>
    <h4 className="font-bold text-ink text-sm sm:text-base">{title}</h4>
    <p className="text-xs sm:text-sm text-slate mt-1.5 max-w-md mx-auto leading-relaxed">{description}</p>
    {action && <div className="mt-4 flex justify-center">{action}</div>}
  </div>
);
