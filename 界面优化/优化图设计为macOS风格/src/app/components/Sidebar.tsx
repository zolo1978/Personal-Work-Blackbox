import React from "react";
import { Search, X } from "lucide-react";
import { navGroups, type ViewKey } from "@/app/lib/utils";
import type { Status } from "@/lib/pywebview";
import logo from "@/assets/logo.png";

// ==================== Sidebar（浅色左导航：分组结构，驾驶舱+速记新增） ====================

export function Sidebar({
  view,
  onNavigate,
  search,
  onSearchChange,
  onSearchSubmit,
  onClearSearch,
  status,
}: {
  view: ViewKey;
  onNavigate: (k: ViewKey) => void;
  search: string;
  onSearchChange: (v: string) => void;
  onSearchSubmit: () => void;
  onClearSearch: () => void;
  status: Status | null;
}) {
  return (
    <aside className="wt-sidebar w-[216px] shrink-0 flex flex-col h-full select-none">
      <div className="px-3.5 pt-3.5 pb-2">
        <div className="flex items-center gap-2.5">
          <img src={logo} alt="WorkTrace" className="w-8 h-8 rounded-[9px] shrink-0 shadow-sm" />
          <div className="min-w-0">
            <p className="text-[13px] font-semibold text-[var(--wt-text)] leading-tight tracking-tight">职迹 WorkTrace</p>
            <p className="text-[11px] text-[var(--wt-text-muted)] leading-tight">您的私有工作黑盒</p>
          </div>
        </div>
      </div>

      {/* 搜索框：真实 input，回车跳转到活动视图显示结果 */}
      <div className="px-3 pb-2">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            onSearchSubmit();
          }}
          className="wt-search flex items-center gap-2 px-2.5 py-1.5"
        >
          <Search className="w-3.5 h-3.5 text-[var(--wt-text-muted)] shrink-0" />
          <input
            value={search}
            onChange={(e) => onSearchChange(e.target.value)}
            placeholder="搜索..."
            className="bg-transparent outline-none text-[12px] text-[var(--wt-text)] flex-1 min-w-0 placeholder:text-[var(--wt-text-muted)]"
          />
          {search && (
            <button type="button" onClick={onClearSearch} className="text-[var(--wt-text-muted)] hover:text-[var(--wt-text)] shrink-0">
              <X className="w-3 h-3" />
            </button>
          )}
        </form>
      </div>

      <nav className="flex-1 px-2 overflow-y-auto pb-2">
        {navGroups.map((grp) => (
          <div key={grp.group}>
            <p className="wt-sidebar-heading">{grp.group}</p>
            <div className="space-y-px">
              {grp.items.map(({ key, icon: Icon, label }) => {
                const isActive = view === key;
                return (
                  <button
                    key={key}
                    onClick={() => onNavigate(key)}
                    data-active={isActive}
                    className="wt-sidebar-item"
                  >
                    <Icon className={`w-4 h-4 shrink-0 ${isActive ? "text-[var(--wt-accent)]" : "text-[var(--wt-text-tertiary)]"}`} />
                    <span className="truncate">{label}</span>
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </nav>
      <div className="px-3.5 py-2.5 border-t border-[var(--wt-separator)]">
        <div className="flex items-center gap-2.5">
          <span
            className={`w-2.5 h-2.5 rounded-full shrink-0 ${status?.is_running ? "" : "bg-[var(--wt-gray)]"}`}
            style={status?.is_running ? { background: "var(--wt-success)" } : undefined}
          />
          <div className="flex-1 min-w-0">
            <p className="text-[12px] font-medium text-[var(--wt-text)] leading-tight">
              {status?.is_running ? (status.is_paused ? "已暂停" : "采集中") : "已停止"}
            </p>
            <p className="text-[11px] text-[var(--wt-text-muted)] leading-tight mt-0.5">
              {status?.today ? status.today : "—"} · {status?.segment_count?.toLocaleString() ?? 0} 片段
            </p>
          </div>
        </div>
      </div>
    </aside>
  );
}
