import React from "react";
import { LayoutDashboard, StickyNote, FileText, BarChart3, Activity, CheckSquare, Settings, Info, Images, FolderKanban } from "lucide-react";
import type { ReportType } from "@/lib/pywebview";

// ==================== 视图键 ====================
export type ViewKey = "dashboard" | "quicknote" | "projects" | "report" | "stats" | "activity" | "screenshots" | "todo" | "settings" | "about";

// 导航分组结构
export interface NavGroup {
  group: string;
  items: { key: ViewKey; icon: typeof FileText; label: string }[];
}

export const navGroups: NavGroup[] = [
  {
    group: "工作台",
    items: [
      { key: "dashboard", icon: LayoutDashboard, label: "驾驶舱" },
      { key: "quicknote", icon: StickyNote, label: "速记" },
      { key: "projects", icon: FolderKanban, label: "项目" },
    ],
  },
  {
    group: "记录与报告",
    items: [
      { key: "report", icon: FileText, label: "报告" },
      { key: "stats", icon: BarChart3, label: "统计" },
      { key: "activity", icon: Activity, label: "活动" },
      { key: "screenshots", icon: Images, label: "截图回看" },
      { key: "todo", icon: CheckSquare, label: "待办" },
    ],
  },
  {
    group: "系统",
    items: [
      { key: "settings", icon: Settings, label: "设置" },
      { key: "about", icon: Info, label: "关于" },
    ],
  },
];

// 兼容旧代码的 flat navItems
export const navItems: { key: ViewKey; icon: typeof FileText; label: string }[] =
  navGroups.flatMap((g) => g.items);

export type ReportTabKey = ReportType | "insight";

export const REPORT_TABS: { key: ReportTabKey; label: string; title: string }[] = [
  { key: "daily", label: "日", title: "日报" },
  { key: "weekly", label: "周", title: "周报" },
  { key: "monthly", label: "月", title: "月报" },
  { key: "insight", label: "洞察", title: "AI 周度洞察" },
];

// ==================== 通用组件 ====================

export function StatusDot({ status }: { status: "ok" | "warn" | "error" | "idle" }) {
  const colors = {
    ok: "var(--wt-success)",
    warn: "var(--wt-warning)",
    error: "var(--wt-danger)",
    idle: "var(--wt-gray)",
  };
  return <span className="inline-block w-2 h-2 rounded-full shrink-0" style={{ background: colors[status] }} />;
}

export function Badge({
  children,
  variant = "default",
}: {
  children: React.ReactNode;
  variant?: "default" | "blue" | "green" | "yellow" | "red";
}) {
  const styles = {
    default: "bg-[var(--wt-fill)] text-[var(--wt-text)]",
    blue: "bg-[var(--wt-accent-bg)] text-[var(--wt-accent)]",
    green: "bg-[var(--wt-success-bg)] text-[var(--wt-success-text)]",
    yellow: "bg-[var(--wt-warning-bg)] text-[var(--wt-warning-text)]",
    red: "bg-[var(--wt-danger-bg)] text-[var(--wt-danger-text)]",
  };
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-medium ${styles[variant]}`}>
      {children}
    </span>
  );
}

// ==================== 工具函数 ====================

export function fmtDuration(sec: number): string {
  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (h > 0) return `${h}h ${m}m`;
  if (m > 0) return `${m}m`;
  return `${Math.floor(sec)}s`;
}

// 日期工具：与后端 _week_range/_month_range 对齐（周一为周首）
export function pad(n: number) {
  return String(n).padStart(2, "0");
}
export function parseDate(s: string): Date {
  return new Date(s + "T00:00:00");
}
export function toDateStr(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}
export function weekRange(s: string): [string, string] {
  const d = parseDate(s);
  const day = (d.getDay() + 6) % 7; // 周一=0 … 周日=6
  const mon = new Date(d);
  mon.setDate(d.getDate() - day);
  const sun = new Date(mon);
  sun.setDate(mon.getDate() + 6);
  return [toDateStr(mon), toDateStr(sun)];
}
export function addDays(s: string, n: number): string {
  const d = parseDate(s);
  d.setDate(d.getDate() + n);
  return toDateStr(d);
}
export function addMonths(s: string, n: number): string {
  const d = parseDate(s);
  d.setMonth(d.getMonth() + n);
  return toDateStr(d);
}

// ==================== 通用展示组件 ====================

export function Empty({ icon: Icon, text, hint }: { icon: typeof FileText; text: string; hint?: string }) {
  return (
    <div className="py-10 text-center">
      <Icon className="w-8 h-8 text-[var(--wt-text-faint)] mx-auto mb-2" />
      <p className="text-[12px] text-[var(--wt-text-muted)]">{text}</p>
      {hint && <p className="text-[11px] text-[var(--wt-text-faint)] mt-1">{hint}</p>}
    </div>
  );
}

export function LabelText({ children }: { children: React.ReactNode }) {
  return <label className="text-[10px] text-[var(--wt-text-muted)]">{children}</label>;
}
