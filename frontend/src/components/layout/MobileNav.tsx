import React, { useState } from 'react';
import {
  LayoutDashboard,
  Receipt,
  Inbox,
  Wallet,
  Menu,
  X,
} from 'lucide-react';
import { NAV_ITEMS } from './Sidebar';

interface MobileNavProps {
  currentTab: string;
  onSelectTab: (tab: string) => void;
  pendingCount: number;
}

export const MobileNav: React.FC<MobileNavProps> = ({ currentTab, onSelectTab, pendingCount }) => {
  const [moreOpen, setMoreOpen] = useState(false);

  const primaryTabs = [
    { id: 'dashboard', label: 'Home', icon: LayoutDashboard },
    { id: 'expenses', label: 'Expenses', icon: Receipt },
    { id: 'inbox', label: 'Inbox', icon: Inbox, badge: pendingCount },
    { id: 'budgets', label: 'Budgets', icon: Wallet },
  ];

  const secondaryTabs = NAV_ITEMS.filter(
    (item) => !primaryTabs.some((p) => p.id === item.id)
  );
  const isSecondaryActive = secondaryTabs.some((t) => t.id === currentTab);

  return (
    <>
      {moreOpen && (
        <div
          className="md:hidden fixed inset-0 z-40 bg-brand/40 backdrop-blur-xs flex items-end"
          onClick={(e) => {
            if (e.target === e.currentTarget) setMoreOpen(false);
          }}
        >
          <div className="w-full bg-surface rounded-t-2xl border-t border-border p-4 pb-20 space-y-2 shadow-modal">
            <div className="flex items-center justify-between px-2 pb-2 border-b border-border-subtle">
              <span className="text-xs font-bold uppercase tracking-wider text-slate">
                More Tools & Settings
              </span>
              <button
                type="button"
                onClick={() => setMoreOpen(false)}
                className="p-1 rounded-lg text-slate hover:text-ink"
                aria-label="Close menu"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="grid grid-cols-2 gap-2 pt-1">
              {secondaryTabs.map((item) => {
                const Icon = item.icon;
                const active = currentTab === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => {
                      onSelectTab(item.id);
                      setMoreOpen(false);
                    }}
                    className={`flex items-center gap-2.5 p-3 rounded-xl border text-xs font-semibold text-left transition-colors ${
                      active
                        ? 'bg-action-subtle border-action/30 text-action'
                        : 'bg-surface-muted border-border text-ink hover:bg-border-subtle'
                    }`}
                  >
                    <Icon className="w-4 h-4 shrink-0" />
                    <span className="truncate">{item.label}</span>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}

      <nav
        className="md:hidden fixed bottom-0 left-0 right-0 bg-surface border-t border-border px-2 py-1.5 flex justify-around items-center z-40 shadow-card"
        aria-label="Mobile navigation"
      >
        {primaryTabs.map((tab) => {
          const Icon = tab.icon;
          const isActive = currentTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => {
                setMoreOpen(false);
                onSelectTab(tab.id);
              }}
              className={`flex flex-col items-center gap-0.5 py-1.5 px-3 rounded-xl text-[11px] font-medium transition-colors ${
                isActive ? 'text-action font-bold' : 'text-slate hover:text-ink'
              }`}
            >
              <div className="relative">
                <Icon className={`w-5 h-5 ${isActive ? 'text-action' : 'text-slate'}`} />
                {tab.badge !== undefined && tab.badge > 0 && (
                  <span className="absolute -top-1.5 -right-2 min-w-4 h-4 px-1 bg-warning text-white rounded-full text-[9px] font-bold flex items-center justify-center tabular-nums">
                    {tab.badge}
                  </span>
                )}
              </div>
              <span>{tab.label}</span>
            </button>
          );
        })}

        <button
          type="button"
          onClick={() => setMoreOpen((v) => !v)}
          className={`flex flex-col items-center gap-0.5 py-1.5 px-3 rounded-xl text-[11px] font-medium transition-colors ${
            moreOpen || isSecondaryActive ? 'text-action font-bold' : 'text-slate hover:text-ink'
          }`}
        >
          <Menu className="w-5 h-5" />
          <span>More</span>
        </button>
      </nav>
    </>
  );
};
