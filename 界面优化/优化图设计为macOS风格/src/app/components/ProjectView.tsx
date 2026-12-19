import { useEffect, useMemo, useRef, useState } from "react";
import {
  Plus, ChevronLeft, Sparkles, Share2, Check, Trash2, Bot,
} from "lucide-react";
import type {
  BlackboxApi, Project, ProjectDetail, BreakdownItem, GanttNode, ProjectTodo,
} from "@/lib/pywebview";
import { fmtDuration, Badge } from "@/app/lib/utils";

const ICONS = ["📁", "🎧", "📻", "🛠️", "📐", "💼"];
const COLORS = ["#007AFF", "#34C759", "#FF9500", "#AF52DE", "#FF3B30", "#5856D6"];

export function ProjectView({ api }: { api: BlackboxApi | null }) {
  const [list, setList] = useState<Project[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [detail, setDetail] = useState<ProjectDetail | null>(null);
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ name: "", description: "", icon: "📁", color: "#007AFF" });
  const [breakdownOpen, setBreakdownOpen] = useState(false);
  const [publishOpen, setPublishOpen] = useState(false);
  const [notice, setNotice] = useState("");

  const reloadList = async () => {
    if (!api) return;
    const items = api.get_project_list ? await api.get_project_list() : await api.get_projects();
    setList(items);
  };
  const reloadDetail = async (id: number) => {
    if (!api?.get_project_detail) return;
    const d = await api.get_project_detail(id);
    if (d && d.project) setDetail(d);
  };

  useEffect(() => { reloadList(); }, [api]);
  useEffect(() => { if (activeId) reloadDetail(activeId); }, [api, activeId]);

  const flash = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(""), 2800);
  };

  if (!api) {
    return <div className="p-4 text-[12px] text-[var(--wt-text-muted)]">正在连接…</div>;
  }

  if (publishOpen && activeId && detail) {
    return (
      <PublishPage
        api={api}
        detail={detail}
        onBack={() => setPublishOpen(false)}
        onExported={(name) => flash(`已导出 ${name}`)}
      />
    );
  }

  if (activeId && detail) {
    return (
      <>
        <ProjectDetailPane
          api={api}
          detail={detail}
          notice={notice}
          onBack={() => { setActiveId(null); setDetail(null); reloadList(); }}
          onReload={() => { reloadDetail(activeId); reloadList(); }}
          onBreakdown={() => setBreakdownOpen(true)}
          onPublish={() => setPublishOpen(true)}
          flash={flash}
        />
        {breakdownOpen && (
          <BreakdownWindow
            api={api}
            projectId={activeId}
            detail={detail}
            onClose={() => setBreakdownOpen(false)}
            onConfirmed={() => { setBreakdownOpen(false); reloadDetail(activeId); reloadList(); flash("已写入正式待办和子任务"); }}
          />
        )}
      </>
    );
  }

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="wt-toolbar">
        <p className="text-[13px] font-semibold text-[var(--wt-text)]">项目</p>
        <div className="flex-1" />
        <button className="wt-btn wt-btn-primary" onClick={() => setCreating(true)}>
          <Plus className="w-3.5 h-3.5" /> 新建项目
        </button>
      </div>
      <div className="flex-1 overflow-y-auto px-3 py-3 space-y-2">
        <p className="text-[11px] text-[var(--wt-text-muted)] px-0.5">
          个人、Agent 和团队共用同一份项目。列表只统计已确认的待办，拆分草案不计入。
        </p>
        {creating && (
          <div className="wt-card p-3 space-y-2">
            <input className="wt-field px-2 py-1 text-[12px] w-full" placeholder="项目名称" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
            <input className="wt-field px-2 py-1 text-[12px] w-full" placeholder="简介" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
            <div className="flex gap-1.5 flex-wrap">
              {ICONS.map((ic) => (
                <button key={ic} className={`w-7 h-7 rounded-md ${form.icon === ic ? "bg-[var(--wt-accent-bg)]" : "bg-[var(--wt-fill)]"}`} onClick={() => setForm({ ...form, icon: ic })}>{ic}</button>
              ))}
              {COLORS.map((c) => (
                <button key={c} className="w-5 h-5 rounded-full border border-[var(--wt-border)]" style={{ background: c, outline: form.color === c ? "2px solid var(--wt-accent)" : undefined }} onClick={() => setForm({ ...form, color: c })} />
              ))}
            </div>
            <div className="flex gap-2">
              <button className="wt-btn wt-btn-primary" onClick={async () => {
                if (!form.name.trim()) return;
                const r = await api.add_project(form.name.trim(), form.color, form.icon, form.description);
                if (r.ok) { setCreating(false); setForm({ name: "", description: "", icon: "📁", color: "#007AFF" }); reloadList(); }
              }}>保存</button>
              <button className="wt-btn" onClick={() => setCreating(false)}>取消</button>
            </div>
          </div>
        )}
        {list.map((p) => (
          <button key={p.id} className="wt-card wt-card-interactive w-full text-left p-3" onClick={() => setActiveId(p.id)}>
            <div className="flex items-start gap-2.5">
              <span className="text-[18px] leading-none mt-0.5">{p.icon}</span>
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className="w-2 h-2 rounded-full shrink-0" style={{ background: p.color }} />
                  <p className="text-[13px] font-semibold text-[var(--wt-text)] truncate">{p.name}</p>
                  {p.blocked && <Badge variant="red">受阻</Badge>}
                </div>
                <p className="text-[11px] text-[var(--wt-text-muted)] mt-0.5 truncate">{p.description || "无简介"}</p>
                <p className="text-[11px] text-[var(--wt-text-tertiary)] mt-1">
                  本周 {fmtDuration(p.week_seconds || 0)} · 未完成 {p.open_todo_count ?? 0}
                </p>
              </div>
            </div>
          </button>
        ))}
        {list.length === 0 && !creating && (
          <p className="text-[12px] text-[var(--wt-text-muted)] px-1">还没有项目。先给一件事起名。</p>
        )}
      </div>
    </div>
  );
}

function ProjectDetailPane({
  api, detail, notice, onBack, onReload, onBreakdown, onPublish, flash,
}: {
  api: BlackboxApi; detail: ProjectDetail; notice: string;
  onBack: () => void; onReload: () => void; onBreakdown: () => void; onPublish: () => void; flash: (s: string) => void;
}) {
  const p = detail.project;
  const [msName, setMsName] = useState("");
  const [msDate, setMsDate] = useState("");
  const [todoTitle, setTodoTitle] = useState("");
  const [ruleTitle, setRuleTitle] = useState("");
  const [ruleProc, setRuleProc] = useState("");
  const [editName, setEditName] = useState(p.name);
  const [editDesc, setEditDesc] = useState(p.description);
  const [editBg, setEditBg] = useState(p.background || "");

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="wt-toolbar">
        <button className="wt-btn shrink-0" onClick={onBack}><ChevronLeft className="w-3.5 h-3.5" /> 项目</button>
        <p className="text-[13px] font-semibold text-[var(--wt-text)] truncate min-w-0">{p.icon} {p.name}</p>
        {detail.blocked && <span className="shrink-0"><Badge variant="red">受阻</Badge></span>}
        <div className="flex-1" />
        <button className="wt-btn shrink-0" onClick={async () => {
          const r = await api.run_project_agent(p.id);
          flash(r.ok ? "Agent 已写简报" : (r.error || "Agent 失败"));
          onReload();
        }}><Bot className="w-3.5 h-3.5" /> Agent</button>
        <button className="wt-btn shrink-0" onClick={onBreakdown}><Sparkles className="w-3.5 h-3.5" /> 拆分任务</button>
        <button className="wt-btn wt-btn-primary shrink-0" onClick={onPublish}><Share2 className="w-3.5 h-3.5" /> 发布</button>
      </div>
      {notice && <p className="px-3 py-1 text-[11px] text-[var(--wt-accent)]">{notice}</p>}
      <div className="flex-1 overflow-y-auto px-3 py-2.5 space-y-2.5">
        <div className="wt-card p-3 space-y-2">
          <div className="flex gap-2">
            <input className="wt-field px-2 py-1 text-[12px] flex-1" value={editName} onChange={(e) => setEditName(e.target.value)} />
            <button className="wt-btn" onClick={async () => { await api.update_project(p.id, { name: editName, description: editDesc }); await api.set_project_background(p.id, editBg); onReload(); }}>保存</button>
            <button className="wt-btn" onClick={async () => { await api.delete_project(p.id); onBack(); }}>归档</button>
          </div>
          <input className="wt-field px-2 py-1 text-[12px] w-full" value={editDesc} onChange={(e) => setEditDesc(e.target.value)} placeholder="简介" />
          <textarea className="wt-field px-2 py-1 text-[12px] w-full min-h-[52px]" value={editBg} onChange={(e) => setEditBg(e.target.value)} placeholder="项目背景：目标、约束、客户要求。拆分任务前需要文件或这段背景。" />
          <p className="text-[11px] text-[var(--wt-text-muted)]">本周有效时长 {fmtDuration(detail.week_seconds)} · {detail.week_start} 至 {detail.week_end}</p>
        </div>

        <section className="wt-card p-3">
          <p className="text-[12px] font-semibold mb-2">里程碑</p>
          <div className="space-y-1.5">
            {detail.milestones.map((m) => (
              <NodeRow
                key={m.id}
                title={m.name}
                meta={m.due_date || "未定日期"}
                done={m.completed}
                blocked={m.blocked}
                feedback={m.feedback}
                onToggle={async () => { await api.update_milestone(m.id, { completed: !m.completed }); onReload(); }}
                onBlock={async (text) => { await api.set_node_blocked(p.id, "milestone", m.id, !m.blocked, text); onReload(); }}
              />
            ))}
          </div>
          <div className="flex gap-1.5 mt-2 items-center">
            <input className="wt-field px-2 py-1 text-[12px] flex-1 min-w-0" placeholder="里程碑名称" value={msName} onChange={(e) => setMsName(e.target.value)} />
            <input className="wt-field px-2 py-1 text-[12px] w-[132px] shrink-0" type="date" value={msDate} onChange={(e) => setMsDate(e.target.value)} />
            <button className="wt-btn shrink-0" onClick={async () => { if (!msName.trim()) return; await api.add_milestone(p.id, msName.trim(), msDate); setMsName(""); onReload(); }}>添加</button>
          </div>
        </section>

        <section className="wt-card p-3">
          <p className="text-[12px] font-semibold mb-2">甘特图</p>
          <GanttChart nodes={detail.gantt} />
        </section>

        <section className="wt-card p-3">
          <p className="text-[12px] font-semibold mb-2">已确认的待办和子任务</p>
          <div className="space-y-2">
            {detail.todos.map((t) => (
              <TodoBlock key={t.id} api={api} projectId={p.id} todo={t} onReload={onReload} />
            ))}
          </div>
          <div className="flex gap-1.5 mt-2">
            <input className="wt-field px-2 py-1 text-[12px] flex-1" placeholder="手加一条正式待办" value={todoTitle} onChange={(e) => setTodoTitle(e.target.value)} />
            <button className="wt-btn" onClick={async () => { if (!todoTitle.trim()) return; await api.add_project_todo(p.id, todoTitle.trim()); setTodoTitle(""); onReload(); }}>添加</button>
          </div>
          {detail.unlinked_todos.length > 0 && (
            <div className="mt-2">
              <p className="text-[11px] text-[var(--wt-text-muted)] mb-1">归入已有待办</p>
              {detail.unlinked_todos.slice(0, 4).map((t) => (
                <button key={t.id} className="block text-[11px] text-[var(--wt-accent)]" onClick={async () => { await api.link_todo_to_project(t.id, p.id); onReload(); }}>+ {t.title}</button>
              ))}
            </div>
          )}
        </section>

        <section className="wt-card p-3">
          <p className="text-[12px] font-semibold mb-2">归集规则</p>
          <p className="text-[11px] text-[var(--wt-text-muted)] mb-1.5">窗口标题包含或进程名。一条会话只进一个项目。</p>
          {detail.rules.map((r) => (
            <div key={r.id} className="flex items-center justify-between text-[12px] py-0.5">
              <span>{r.title_contains ? `标题含「${r.title_contains}」` : ""} {r.process_name ? `进程 ${r.process_name}` : ""}</span>
              <button className="text-[var(--wt-text-muted)]" onClick={async () => { await api.delete_project_rule(r.id); onReload(); }}><Trash2 className="w-3 h-3" /></button>
            </div>
          ))}
          <div className="flex gap-1.5 mt-1.5">
            <input className="wt-field px-2 py-1 text-[12px] flex-1" placeholder="窗口标题包含" value={ruleTitle} onChange={(e) => setRuleTitle(e.target.value)} />
            <input className="wt-field px-2 py-1 text-[12px] w-[110px]" placeholder="进程名" value={ruleProc} onChange={(e) => setRuleProc(e.target.value)} />
            <button className="wt-btn" onClick={async () => { await api.add_project_rule(p.id, ruleTitle, ruleProc); setRuleTitle(""); setRuleProc(""); onReload(); }}>添加</button>
          </div>
        </section>

        <section className="wt-card p-3">
          <p className="text-[12px] font-semibold mb-2">归入的速记与活动</p>
          {detail.notes.map((n) => (
            <div key={n.id} className="flex items-start justify-between gap-2 py-1 border-b border-[var(--wt-separator)] last:border-0">
              <p className="text-[12px] text-[var(--wt-text)] whitespace-pre-wrap">{n.pinned ? "📌 " : ""}{n.content}</p>
              <button className="text-[11px] text-[var(--wt-text-muted)] shrink-0" onClick={async () => { await api.link_note_to_project(n.id, null); onReload(); }}>移出</button>
            </div>
          ))}
          {detail.unlinked_notes.slice(0, 3).map((n) => (
            <button key={n.id} className="block text-[11px] text-[var(--wt-accent)]" onClick={async () => { await api.link_note_to_project(n.id, p.id); onReload(); }}>+ 归入：{n.content.slice(0, 24)}</button>
          ))}
          <div className="mt-2 space-y-0.5">
            {detail.sessions.slice(0, 5).map((s) => (
              <p key={s.id} className="text-[11px] text-[var(--wt-text-tertiary)] truncate">{s.start_time.slice(5, 16).replace("T", " ")} · {s.window_title || s.process_name} · {fmtDuration(s.active_seconds)}</p>
            ))}
          </div>
        </section>

        <section className="wt-card p-3">
          <p className="text-[12px] font-semibold mb-1">三类角色</p>
          <p className="text-[11px] text-[var(--wt-text-muted)] leading-relaxed">
            个人审阅拆分草案并确认后才落库。Agent 拆任务只提案；简报、勾选已确认子任务和受阻反馈可直接写入。团队只看发布件里已确认的进度，第一版不能改。
          </p>
        </section>
      </div>
    </div>
  );
}

function TodoBlock({ api, projectId, todo, onReload }: { api: BlackboxApi; projectId: number; todo: ProjectTodo; onReload: () => void }) {
  const [sub, setSub] = useState("");
  return (
    <div className="rounded-lg bg-[var(--wt-fill)] px-2.5 py-2">
      <div className="flex items-center gap-2">
        <span className={`text-[12px] flex-1 ${todo.status === "done" ? "text-[var(--wt-text-muted)]" : "text-[var(--wt-text)]"}`}>{todo.title}</span>
        {todo.blocked && <Badge variant="red">受阻</Badge>}
        <span className="text-[11px] text-[var(--wt-text-muted)]">{todo.due_date || "无截止"} · {todo.progress}%</span>
        <button className="text-[10px] text-[var(--wt-text-muted)]" onClick={async () => {
          if (todo.blocked) { await api.set_node_blocked(projectId, "todo", todo.id, false, ""); onReload(); return; }
          const text = window.prompt("受阻反馈，例如：等客户确认尺寸") || "";
          if (text) { await api.set_node_blocked(projectId, "todo", todo.id, true, text); onReload(); }
        }}>{todo.blocked ? "解除" : "受阻"}</button>
        <button className="text-[10px] text-[var(--wt-text-muted)]" onClick={async () => { await api.link_todo_to_project(todo.id, null); onReload(); }}>移出</button>
      </div>
      {(todo.feedback || []).map((f) => (
        <p key={f.id} className="text-[11px] text-[var(--wt-danger-text)]">{f.feedback}</p>
      ))}
      <div className="pl-1 mt-1 space-y-1">
        {(todo.subtasks || []).map((s) => (
          <label key={s.id} className="flex items-start gap-2 text-[12px]">
            <input
              type="checkbox"
              className="mt-0.5"
              checked={s.completed}
              onChange={async (e) => { await api.toggle_subtask(s.id, e.target.checked); onReload(); }}
            />
            <span className={`flex-1 ${s.completed ? "line-through text-[var(--wt-text-muted)]" : "text-[var(--wt-text)]"}`}>
              {s.title}
              {s.blocked && <span className="text-[var(--wt-danger)]"> · 受阻</span>}
              {(s.feedback || []).map((f) => <span key={f.id} className="block text-[11px] text-[var(--wt-danger-text)]">{f.feedback}</span>)}
            </span>
            <button className="text-[10px] text-[var(--wt-text-muted)]" onClick={async () => {
              const text = s.blocked ? "" : (window.prompt("受阻反馈") || "");
              if (!s.blocked && !text) return;
              await api.set_node_blocked(projectId, "subtask", s.id, !s.blocked, text);
              onReload();
            }}>{s.blocked ? "解除" : "受阻"}</button>
          </label>
        ))}
      </div>
      <div className="flex gap-1.5 mt-1.5">
        <input className="wt-field px-2 py-1 text-[12px] flex-1" placeholder="手加子任务" value={sub} onChange={(e) => setSub(e.target.value)} />
        <button className="wt-btn" onClick={async () => { if (!sub.trim()) return; await api.add_subtask(todo.id, sub.trim()); setSub(""); onReload(); }}>添加</button>
      </div>
    </div>
  );
}

function NodeRow({
  title, meta, done, blocked, feedback, onToggle, onBlock, toggleLabel,
}: {
  title: string; meta: string; done: boolean; blocked: boolean;
  feedback?: { id: number; feedback: string }[];
  onToggle: () => void; onBlock: (text: string) => void; toggleLabel?: string;
}) {
  return (
    <div className="py-1">
      <div className="flex items-center gap-2">
        <button onClick={onToggle} className={`w-4 h-4 rounded border flex items-center justify-center ${done ? "bg-[var(--wt-success)] border-[var(--wt-success)] text-white" : "border-[var(--wt-border-input)]"}`}>
          {toggleLabel ? <span className="text-[8px]">↗</span> : (done ? <Check className="w-3 h-3" /> : null)}
        </button>
        <span className={`text-[12px] flex-1 ${done ? "text-[var(--wt-text-muted)]" : "text-[var(--wt-text)]"}`}>{title}</span>
        {blocked && <Badge variant="red">受阻</Badge>}
        <span className="text-[11px] text-[var(--wt-text-muted)]">{meta}</span>
        <button className="text-[10px] text-[var(--wt-text-muted)]" onClick={() => {
          if (blocked) { onBlock(""); return; }
          const text = window.prompt("受阻反馈，例如：等客户确认尺寸") || "";
          if (text) onBlock(text);
        }}>{blocked ? "解除" : "受阻"}</button>
      </div>
      {(feedback || []).map((f) => (
        <p key={f.id} className="text-[11px] text-[var(--wt-danger-text)] pl-6">{f.feedback}</p>
      ))}
    </div>
  );
}

function GanttChart({ nodes }: { nodes: GanttNode[] }) {
  const svg = useMemo(() => buildGanttSvg(nodes), [nodes]);
  return <div className="overflow-x-auto" dangerouslySetInnerHTML={{ __html: svg }} />;
}

function buildGanttSvg(nodes: GanttNode[]): string {
  const rows = nodes.length ? nodes : [];
  if (!rows.length) return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 40"><text x="8" y="24" font-size="12" fill="#8e8e93">暂无已确认节点</text></svg>`;
  const parse = (s: string) => { const d = new Date((s || "") + "T00:00:00"); return isNaN(d.getTime()) ? null : d; };
  const dates: Date[] = [new Date()];
  rows.forEach((n) => { const a = parse(n.start_date); const b = parse(n.due_date); if (a) dates.push(a); if (b) dates.push(b); });
  const min = new Date(Math.min(...dates.map((d) => d.getTime())));
  const max = new Date(Math.max(...dates.map((d) => d.getTime())));
  min.setDate(min.getDate() - 1); max.setDate(max.getDate() + 1);
  const span = Math.max(1, Math.round((max.getTime() - min.getTime()) / 86400000));
  const width = 640, labelW = 150, chartX = 158, chartW = 460, rowH = 24, header = 22;
  const height = header + rows.length * rowH + 8;
  const xOf = (d: Date) => chartX + chartW * ((d.getTime() - min.getTime()) / 86400000 / span);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  let out = `<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 ${width} ${height}" font-family="-apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif">`;
  out += `<line x1="${xOf(today)}" y1="${header - 4}" x2="${xOf(today)}" y2="${height - 4}" stroke="#ff3b30" stroke-width="1.2"/>`;
  rows.forEach((n, i) => {
    const y = header + i * rowH;
    const color = n.blocked ? "#ff3b30" : n.completed ? "#34c759" : n.node_type === "milestone" ? "#007aff" : "#8e8e93";
    const title = (n.title || "").slice(0, 14);
    out += `<text x="${n.node_type === "subtask" ? 16 : 6}" y="${y + 15}" font-size="11" fill="#1d1d1f">${escapeXml(title)}</text>`;
    const sd = parse(n.start_date), dd = parse(n.due_date);
    if (sd && dd) {
      const x1 = xOf(sd), x2 = xOf(dd);
      out += `<rect x="${x1}" y="${y + 6}" width="${Math.max(x2 - x1, 6)}" height="11" rx="3" fill="${color}"/>`;
    } else if (dd) {
      const x = xOf(dd);
      out += `<polygon points="${x},${y + 5} ${x + 6},${y + 12} ${x},${y + 19} ${x - 6},${y + 12}" fill="${color}"/>`;
    }
    if (n.blocked) out += `<text x="${width - 28}" y="${y + 15}" font-size="10" fill="#ff3b30">受阻</text>`;
  });
  out += `</svg>`;
  return out;
}

function escapeXml(s: string) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function BreakdownWindow({
  api, projectId, detail, onClose, onConfirmed,
}: {
  api: BlackboxApi; projectId: number; detail: ProjectDetail; onClose: () => void; onConfirmed: () => void;
}) {
  const [items, setItems] = useState<BreakdownItem[]>(detail.draft?.items || []);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [background, setBackground] = useState(detail.project.background || "");
  const [analysis, setAnalysis] = useState(detail.project.background_analysis || "");
  const [files, setFiles] = useState(detail.files || []);
  const [pathDraft, setPathDraft] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  const persist = async (next: BreakdownItem[]) => {
    setItems(next);
    await api.save_breakdown_draft(projectId, next);
  };

  const refreshSources = async () => {
    const d = await api.get_project_detail(projectId);
    if (d?.project) {
      setFiles(d.files || []);
      setBackground(d.project.background || "");
      setAnalysis(d.project.background_analysis || "");
    }
  };

  const askAgent = async () => {
    setBusy(true); setErr("");
    try {
      await api.set_project_background(projectId, background);
      if (!background.trim() && files.length === 0) {
        setErr("请先附上项目文件或写下项目背景。没有这些材料时，Agent 不会凭空拆分任务。");
        setBusy(false);
        return;
      }
      const { task_id, error } = await api.request_breakdown(projectId, items);
      if (!task_id) { setErr(error || "无法启动拆分"); setBusy(false); return; }
      for (let i = 0; i < 60; i++) {
        await new Promise((r) => setTimeout(r, 400));
        const t = await api.get_task_status(task_id);
        if (!t) break;
        if (t.status === "done") {
          const next = t.result?.items || (await api.get_breakdown_draft(projectId)).items;
          setItems(next);
          if (t.result?.analysis) setAnalysis(t.result.analysis);
          setBusy(false);
          return;
        }
        if (t.status === "failed") { setErr(t.error || "拆分失败"); setBusy(false); return; }
      }
      setErr("拆分超时");
    } catch (e) {
      setErr(String(e));
    }
    setBusy(false);
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30">
      <div className="wt-card w-[600px] max-h-[90%] flex flex-col shadow-[var(--wt-shadow-popover)]">
        <div className="px-3.5 py-2.5 border-b border-[var(--wt-separator)] flex items-center">
          <p className="text-[13px] font-semibold">拆分任务</p>
          <div className="flex-1" />
          <button className="wt-btn" onClick={async () => { await api.cancel_breakdown_draft(projectId); onClose(); }}>取消</button>
        </div>
        <div className="px-3.5 py-2 text-[11px] text-[var(--wt-text-muted)]">
          Agent 先读项目文件和背景，再提出草案。每条都会标明来源。确认之前，待办、甘特图、看板和团队发布件都不会出现这些条目。
        </div>
        <div className="flex-1 overflow-y-auto px-3.5 pb-2 space-y-2">
          <div className="rounded-lg bg-[var(--wt-fill)] p-2 space-y-1.5">
            <p className="text-[11px] font-semibold text-[var(--wt-text)]">项目背景</p>
            <textarea className="wt-field px-2 py-1 text-[12px] w-full min-h-[56px]" value={background} onChange={(e) => setBackground(e.target.value)} placeholder="写下目标、约束、客户要求。没有文件时，至少要有这段背景。" />
            <button className="wt-btn" onClick={async () => { await api.set_project_background(projectId, background); }}>保存背景</button>
          </div>
          <div className="rounded-lg bg-[var(--wt-fill)] p-2 space-y-1.5">
            <p className="text-[11px] font-semibold text-[var(--wt-text)]">项目文件</p>
            {files.map((f) => (
              <div key={f.id} className="flex items-center justify-between text-[12px]">
                <span className="truncate">{f.name}{f.path && f.path !== f.name ? ` · ${f.path}` : ""}</span>
                <button className="text-[11px] text-[var(--wt-text-muted)]" onClick={async () => { await api.remove_project_file(f.id); refreshSources(); }}>移除</button>
              </div>
            ))}
            {files.length === 0 && <p className="text-[11px] text-[var(--wt-text-muted)]">还没有文件。可附上文本，或指向本机路径。</p>}
            <div className="flex gap-1.5">
              <input className="wt-field px-2 py-1 text-[12px] flex-1" placeholder="本机文件路径" value={pathDraft} onChange={(e) => setPathDraft(e.target.value)} />
              <button className="wt-btn" onClick={async () => {
                if (!pathDraft.trim()) return;
                const r = await api.attach_project_file(projectId, pathDraft.trim());
                if (!r.ok) setErr(r.error || "无法读取该路径");
                setPathDraft("");
                refreshSources();
              }}>指向路径</button>
              <button className="wt-btn" onClick={async () => {
                const r = await api.pick_and_attach_project_file(projectId);
                if (r.ok) refreshSources();
                else if (!r.cancelled) fileRef.current?.click();
              }}>附上文件</button>
              <input ref={fileRef} type="file" className="hidden" onChange={async (e) => {
                const file = e.target.files?.[0];
                if (!file) return;
                const content = await file.text();
                await api.attach_project_file(projectId, "", file.name, content);
                e.target.value = "";
                refreshSources();
              }} />
            </div>
          </div>
          {analysis && (
            <div className="rounded-lg bg-[var(--wt-accent-bg)] p-2">
              <p className="text-[11px] font-semibold text-[var(--wt-text)] mb-1">背景分析</p>
              <p className="text-[11px] text-[var(--wt-text-secondary)] whitespace-pre-wrap">{analysis}</p>
            </div>
          )}
          {items.map((it, idx) => (
            <div key={it.key || idx} className="rounded-lg bg-[var(--wt-fill)] p-2 space-y-1">
              <input className="wt-field px-2 py-1 text-[12px] w-full" value={it.title} onChange={(e) => {
                const next = items.map((x, i) => i === idx ? { ...x, title: e.target.value } : x);
                persist(next);
              }} />
              <div className="flex gap-1.5">
                <select className="wt-field px-2 py-1 text-[12px]" value={it.kind} onChange={(e) => {
                  const next = items.map((x, i) => i === idx ? { ...x, kind: e.target.value as "todo" | "subtask" } : x);
                  persist(next);
                }}>
                  <option value="todo">父待办</option>
                  <option value="subtask">子任务</option>
                </select>
                <input className="wt-field px-2 py-1 text-[12px]" type="date" value={it.due_date || ""} onChange={(e) => {
                  const next = items.map((x, i) => i === idx ? { ...x, due_date: e.target.value } : x);
                  persist(next);
                }} />
                <button className="wt-btn" onClick={() => persist(items.filter((_, i) => i !== idx))}>删除</button>
              </div>
              <p className="text-[11px] text-[var(--wt-text-muted)]">依据：{it.source || "未标明来源"}</p>
            </div>
          ))}
          {items.length === 0 && <p className="text-[12px] text-[var(--wt-text-muted)]">还没有草案。请先准备文件或背景，再请 Agent 拆分。</p>}
        </div>
        {err && <p className="px-3.5 text-[11px] text-[var(--wt-danger)]">{err}</p>}
        <div className="px-3.5 py-2.5 border-t border-[var(--wt-separator)] flex gap-2">
          <button className="wt-btn" disabled={busy} onClick={askAgent}>{busy ? "拆分中…" : "请 Agent 拆分"}</button>
          <button className="wt-btn" onClick={() => persist([...items, { key: `m${Date.now()}`, title: "新条目", kind: "todo", source: "用户手加" }])}>手加一条</button>
          <div className="flex-1" />
          <button className="wt-btn wt-btn-primary" onClick={async () => {
            const r = await api.confirm_breakdown(projectId, items);
            if (r.ok) onConfirmed();
            else setErr(r.error || "确认失败");
          }}>确认拆分</button>
        </div>
      </div>
    </div>
  );
}

function PublishPage({
  api, detail, onBack, onExported,
}: {
  api: BlackboxApi; detail: ProjectDetail; onBack: () => void; onExported: (name: string) => void;
}) {
  const p = detail.project;
  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="wt-toolbar">
        <button className="wt-btn" onClick={onBack}><ChevronLeft className="w-3.5 h-3.5" /> 返回项目</button>
        <p className="text-[13px] font-semibold">发布给团队</p>
        <div className="flex-1" />
        <button className="wt-btn wt-btn-primary" onClick={async () => {
          const r = await api.export_project_html(p.id);
          if (r.ok) onExported(r.filename || "项目发布件");
        }}>导出 HTML</button>
      </div>
      <div className="flex-1 overflow-y-auto px-3 py-3 space-y-2.5">
        <div className="wt-card p-3">
          <p className="text-[15px] font-semibold">{p.icon} {p.name}</p>
          <p className="text-[12px] text-[var(--wt-text-muted)] mt-1">{p.description || "无简介"}</p>
          <p className="text-[11px] text-[var(--wt-text-tertiary)] mt-1">团队只能阅读这份已确认进度。拆分草案、窗口标题、截图和 OCR 不在这里。</p>
        </div>
        <div className="wt-card p-3">
          <p className="text-[12px] font-semibold mb-1">本周时长</p>
          {detail.week_by_day.map((d) => (
            <p key={d.date} className="text-[12px] flex justify-between"><span>{d.date}</span><span>{fmtDuration(d.seconds)}</span></p>
          ))}
          <p className="text-[12px] font-semibold mt-2 mb-1">按分类</p>
          {detail.week_by_category.map((c) => (
            <p key={c.category} className="text-[12px] flex justify-between"><span>{c.category}</span><span>{fmtDuration(c.seconds)}</span></p>
          ))}
        </div>
        <div className="wt-card p-3">
          <p className="text-[12px] font-semibold mb-1">里程碑</p>
          {detail.milestones.map((m) => (
            <p key={m.id} className="text-[12px]">{m.completed ? "☑" : "☐"} {m.name} · {m.due_date} {m.blocked ? "· 受阻" : ""}</p>
          ))}
        </div>
        <div className="wt-card p-3">
          <p className="text-[12px] font-semibold mb-2">甘特图</p>
          <GanttChart nodes={detail.gantt} />
        </div>
        <div className="wt-card p-3">
          <p className="text-[12px] font-semibold mb-1">待办与子任务</p>
          {detail.todos.map((t) => (
            <div key={t.id} className="mb-1.5">
              <p className="text-[12px]">{t.status === "done" ? "☑" : "☐"} {t.title} {t.blocked ? "· 受阻" : ""}</p>
              {(t.feedback || []).map((f) => <p key={f.id} className="text-[11px] text-[var(--wt-danger-text)] pl-4">{f.feedback}</p>)}
              {(t.subtasks || []).map((s) => (
                <p key={s.id} className="text-[12px] pl-4">{s.completed ? "☑" : "☐"} {s.title}</p>
              ))}
            </div>
          ))}
        </div>
        {detail.notes.filter((n) => n.source === "agent" && n.pinned).map((n) => (
          <div key={n.id} className="wt-card p-3">
            <p className="text-[12px] font-semibold mb-1">Agent 简报</p>
            <p className="text-[12px] whitespace-pre-wrap">{n.content}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
