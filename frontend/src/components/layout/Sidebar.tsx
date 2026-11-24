import React from 'react';
import { 
  LayoutDashboard, 
  Receipt, 
  Inbox, 
  Sparkles, 
  PieChart, 
  Wallet, 
  ShieldCheck, 
  Database,
  Settings 
} from 'lucide-react';

interface SidebarProps {
  currentTab: string;
  onSelectTab: (tab: string) => void;
  pendingCount: number;
}

export const Sidebar: React.FC<SidebarProps> = ({ currentTab, onSelectTab, pendingCount }) => {
  const navItems = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'expenses', label: 'Expenses', icon: Receipt },
    { id: 'inbox', label: 'Inbox', icon: Inbox, badge: pendingCount },
    { id: 'assistant', label: 'AI Assistant', icon: Sparkles, highlight: true },
    { id: 'reports', label: 'Reports', icon: PieChart },
    { id: 'budgets', label: 'Budgets', icon: Wallet },
    { id: 'backup', label: 'Data & Backup', icon: ShieldCheck },
    { id: 'database', label: 'SQL Studio', icon: Database },
    { id: 'settings', label: 'Settings', icon: Settings },
  ];

  return (
    <aside className="hidden md:flex flex-col w-64 bg-cream-200/70 border-r border-border h-screen sticky top-0 p-4 justify-between">
      <div>
        {/* Brand Header */}
        <div className="flex items-center gap-3 px-3 py-3 mb-6 bg-surface rounded-xl border border-border shadow-card">
          <div className="w-10 h-10 rounded-lg bg-terracotta-100 flex items-center justify-center text-terracotta-600 font-bold text-xl">
            📖
          </div>
          <div>
            <h1 className="font-bold text-text-main text-base leading-tight">BPS Expense</h1>
            <p className="text-xs text-text-muted">Personal Finance Hub</p>
          </div>
        </div>

        {/* Navigation Items */}
        <nav className="space-y-1">
          {navItems.map((item) => {
            const Icon = item.icon;
            const isActive = currentTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onSelectTab(item.id)}
                className={`w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-sm font-medium transition-all ${
                  isActive
                    ? 'bg-surface text-terracotta-600 shadow-card font-semibold border border-border'
                    : 'text-text-muted hover:bg-cream-300/60 hover:text-text-main'
                }`}
              >
                <div className="flex items-center gap-3">
                  <Icon className={`w-4 h-4 ${isActive ? 'text-terracotta-500' : 'text-text-soft'}`} />
                  <span>{item.label}</span>
                </div>
                {item.badge !== undefined && item.badge > 0 && (
                  <span className="px-2 py-0.5 text-xs font-bold rounded-full bg-amber-500 text-white">
                    {item.badge}
                  </span>
                )}
                {item.highlight && !isActive && (
                  <span className="px-1.5 py-0.5 text-[10px] font-bold rounded bg-terracotta-100 text-terracotta-600">
                    AI
                  </span>
                )}
              </button>
            );
          })}
        </nav>
      </div>

      {/* Local-First Privacy Badge */}
      <div className="px-3 py-3 rounded-xl bg-surface/70 border border-border-subtle text-xs text-text-muted flex items-center gap-2.5">
        <div className="w-2 h-2 rounded-full bg-sage-500 animate-pulse" />
        <div>
          <p className="font-semibold text-text-main">Local-First Storage</p>
          <p className="text-[11px] text-text-soft">Private • SQLite & Drive</p>
        </div>
      </div>
    </aside>
  );
};
