import React from 'react';

export const LoadingSkeleton: React.FC<{ className?: string }> = ({ className = 'h-24 w-full' }) => (
  <div className={`animate-pulse rounded-2xl bg-border-subtle ${className}`} />
);

export const DashboardSkeleton: React.FC = () => (
  <div className="p-4 sm:p-6 lg:p-8 space-y-6 max-w-7xl mx-auto">
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
      <LoadingSkeleton className="h-36" />
      <LoadingSkeleton className="h-36" />
      <LoadingSkeleton className="h-36" />
      <LoadingSkeleton className="h-36" />
    </div>
    <LoadingSkeleton className="h-20" />
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <LoadingSkeleton className="h-72 lg:col-span-2" />
      <LoadingSkeleton className="h-72" />
    </div>
  </div>
);
