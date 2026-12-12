import React from 'react';
import {
  LayoutDashboard,
  Receipt,
  Inbox,
  Sparkles,
  PieChart,
  Wallet,
  ShoppingBag,
  Tags,
  CreditCard,
  ShieldCheck,
  Database,
  Settings,
  Lock,
} from 'lucide-react';

interface SidebarProps {
  currentTab: string;
  onSelectTab: (tab: string) => void;
  pendingCount: number;
}

export const NAV_ITEMS = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard, group: 'overview' },
  { id: 'expenses', label: 'Expenses', icon: Receipt, group: 'overview' },
  { id: 'inbox', label: 'Inbox', icon: Inbox, group: 'overview' },
  { id: 'products', label: 'Products & Items', icon: ShoppingBag, group: 'planning' },
  { id: 'cards', label: 'Cards & UPI', icon: CreditCard, group: 'planning' },
  { id: 'categories', label: 'Categories', icon: Tags, group: 'planning' },
  { id: 'budgets', label: 'Monthly Budget', icon: Wallet, group: 'planning' },
  { id: 'reports', label: 'Reports', icon: PieChart, group: 'planning' },
  { id: 'assistant', label: 'AI Assistant', icon: Sparkles, group: 'planning', tag: 'AI' },
  { id: 'backup', label: 'Data & Backup', icon: ShieldCheck, group: 'system' },
  { id: 'database', label: 'SQL Studio', icon: Database, group: 'system' },
  { id: 'settings', label: 'Settings', icon: Settings, group: 'system' },
];

export const Sidebar: React.FC<SidebarProps> = ({ currentTab, onSelectTab, pendingCount }) => {
  const groups: { key: string; title: string }[] = [
    { key: 'overview', title: 'Workspace' },
    { key: 'planning', title: 'Insights & Planning' },
    { key: 'system', title: 'Data & System' },
  ];

  return (
    <aside className="hidden md:flex flex-col w-64 bg-brand text-white h-screen sticky top-0 px-4 py-5 justify-between shrink-0 border-r border-white/10">
      <div className="space-y-6 overflow-y-auto custom-scrollbar pr-0.5">
        {/* Brand Header */}
        <div className="flex items-center gap-3 px-2.5 py-2">
          <div className="w-9 h-9 rounded-xl bg-action flex items-center justify-center text-white font-bold text-base shadow-sm shrink-0">
            ₹
          </div>
          <div className="min-w-0">
            <h1 className="font-bold text-white text-base leading-tight tracking-tight truncate">
              BPS Expense
            </h1>
            <p className="text-[11px] text-white/60 truncate">Personal Finance Suite</p>
          </div>
        </div>

        {/* Grouped Navigation */}
        <nav className="space-y-5" aria-label="Main navigation">
          {groups.map((grp) => (
            <div key={grp.key} className="space-y-1">
              <p className="px-3 text-[10px] font-semibold uppercase tracking-wider text-white/45">
                {grp.title}
              </p>
              {NAV_ITEMS.filter((i) => i.group === grp.key).map((item) => {
                const Icon = item.icon;
                const isActive = currentTab === item.id;
                const badge = item.id === 'inbox' ? pendingCount : 0;

                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => onSelectTab(item.id)}
                    aria-current={isActive ? 'page' : undefined}
                    className={`w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-sm font-medium transition-all duration-150 ${
                      isActive
                        ? 'bg-action text-white font-semibold shadow-sm'
                        : 'text-white/75 hover:bg-white/10 hover:text-white'
                    }`}
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <Icon className={`w-4 h-4 shrink-0 ${isActive ? 'text-white' : 'text-white/60'}`} />
                      <span className="truncate">{item.label}</span>
                    </div>

                    {badge > 0 && (
                      <span className="px-2 py-0.5 text-[11px] font-bold rounded-full bg-warning-bg text-warning border border-warning-border tabular-nums">
                        {badge}
                      </span>
                    )}
                    {item.tag && !isActive && (
                      <span className="px-1.5 py-0.5 text-[10px] font-bold rounded bg-accent/25 text-white/90">
                        {item.tag}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          ))}
        </nav>
      </div>

      {/* Local-First Privacy Footer */}
      <div className="px-3 py-3 rounded-xl bg-white/8 border border-white/10 text-xs flex items-center gap-2.5 mt-4">
        <div className="w-8 h-8 rounded-lg bg-action/25 text-white flex items-center justify-center shrink-0">
          <Lock className="w-3.5 h-3.5" />
        </div>
        <div className="min-w-0">
          <p className="font-semibold text-white text-xs truncate">Local-First Ledger</p>
          <p className="text-[11px] text-white/60 truncate">SQLite WAL • Drive Sync</p>
        </div>
      </div>
    </aside>
  );
};
