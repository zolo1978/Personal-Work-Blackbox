"""项目团队发布件：单文件 HTML + 静态 SVG 甘特图。不含拆分草案和采集原文。"""

from __future__ import annotations

import html
from datetime import date, datetime, timedelta


def render_gantt_svg(nodes: list[dict], today: str | None = None, width: int = 720) -> str:
    today = today or date.today().isoformat()
    rows = [n for n in (nodes or []) if n.get("due_date") or n.get("start_date")]
    if not rows:
        rows = list(nodes or [])
    if not rows:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {width} 48">'
            f'<text x="12" y="28" font-size="13" fill="#8e8e93">暂无已确认的时间节点</text></svg>'
        )

    dates = []
    for n in rows:
        for key in ("start_date", "due_date"):
            v = (n.get(key) or "")[:10]
            if v:
                try:
                    dates.append(date.fromisoformat(v))
                except ValueError:
                    pass
    try:
        dates.append(date.fromisoformat(today))
    except ValueError:
        dates.append(date.today())
    start = min(dates) - timedelta(days=1)
    end = max(dates) + timedelta(days=1)
    span = max((end - start).days, 1)

    label_w = 168
    chart_x = label_w + 8
    chart_w = width - chart_x - 12
    row_h = 26
    header_h = 28
    height = header_h + row_h * len(rows) + 12

    def x_of(d: date) -> float:
        return chart_x + chart_w * ((d - start).days / span)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="100%" viewBox="0 0 {width} {height}" '
        f'font-family="-apple-system,BlinkMacSystemFont,\'PingFang SC\',\'Microsoft YaHei\',sans-serif">',
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#ffffff"/>',
    ]
    # 日期刻度
    tick = start
    step = max(1, span // 6)
    while tick <= end:
        x = x_of(tick)
        parts.append(
            f'<text x="{x:.1f}" y="16" font-size="10" fill="#8e8e93">{tick.month}/{tick.day}</text>'
        )
        parts.append(
            f'<line x1="{x:.1f}" y1="{header_h - 4}" x2="{x:.1f}" y2="{height - 6}" '
            f'stroke="#eee" stroke-width="1"/>'
        )
        tick += timedelta(days=step)

    try:
        today_d = date.fromisoformat(today)
        tx = x_of(today_d)
        parts.append(
            f'<line x1="{tx:.1f}" y1="{header_h - 4}" x2="{tx:.1f}" y2="{height - 6}" '
            f'stroke="#ff3b30" stroke-width="1.2"/>'
        )
    except ValueError:
        pass

    for i, n in enumerate(rows):
        y = header_h + i * row_h
        title = html.escape((n.get("title") or "")[:18])
        indent = 10 if n.get("node_type") == "subtask" else 0
        color = "#8e8e93"
        if n.get("blocked"):
            color = "#ff3b30"
        elif n.get("completed"):
            color = "#34c759"
        elif n.get("node_type") == "milestone":
            color = "#007aff"
        parts.append(
            f'<text x="{8 + indent}" y="{y + 16}" font-size="11" fill="#1d1d1f">{title}</text>'
        )
        start_s = (n.get("start_date") or "")[:10]
        due_s = (n.get("due_date") or "")[:10]
        try:
            due_d = date.fromisoformat(due_s) if due_s else None
        except ValueError:
            due_d = None
        try:
            start_d = date.fromisoformat(start_s) if start_s else None
        except ValueError:
            start_d = None
        if start_d and due_d:
            x1 = x_of(start_d)
            x2 = x_of(due_d)
            w = max(x2 - x1, 6)
            parts.append(
                f'<rect x="{x1:.1f}" y="{y + 6}" width="{w:.1f}" height="12" rx="3" fill="{color}"/>'
            )
        elif due_d:
            x = x_of(due_d)
            parts.append(
                f'<polygon points="{x:.1f},{y + 5} {x + 6:.1f},{y + 12} {x:.1f},{y + 19} {x - 6:.1f},{y + 12}" '
                f'fill="{color}"/>'
            )
        if n.get("blocked"):
            parts.append(
                f'<text x="{width - 28}" y="{y + 16}" font-size="10" fill="#ff3b30">受阻</text>'
            )

    parts.append("</svg>")
    return "".join(parts)


def render_project_html(detail: dict, today: str | None = None) -> str:
    """团队发布件。只含已确认进度。"""
    today = today or date.today().isoformat()
    project = detail.get("project") or {}
    name = html.escape(project.get("name") or "项目")
    desc = html.escape(project.get("description") or "")
    color = html.escape(project.get("color") or "#007AFF")
    icon = html.escape(project.get("icon") or "📁")
    gantt = render_gantt_svg(detail.get("gantt") or [], today=today)

    day_rows = []
    for item in detail.get("week_by_day") or []:
        secs = int(item.get("seconds") or 0)
        day_rows.append(
            f"<tr><td>{html.escape(item.get('date') or '')}</td>"
            f"<td>{_fmt_sec(secs)}</td></tr>"
        )
    cat_rows = []
    for item in detail.get("week_by_category") or []:
        cat_rows.append(
            f"<tr><td>{html.escape(item.get('category') or '')}</td>"
            f"<td>{_fmt_sec(int(item.get('seconds') or 0))}</td></tr>"
        )

    ms_html = []
    for m in detail.get("milestones") or []:
        flag = "已完成" if m.get("completed") else "未完成"
        blocked = " · 受阻" if m.get("blocked") else ""
        fb = _feedback_html(m.get("feedback") or [])
        ms_html.append(
            f"<li><strong>{html.escape(m.get('name') or '')}</strong> "
            f"{html.escape(m.get('due_date') or '')} · {flag}{blocked}{fb}</li>"
        )

    todo_html = []
    briefing = ""
    for n in detail.get("notes") or []:
        if n.get("source") == "agent" and n.get("pinned"):
            briefing = html.escape(n.get("content") or "").replace("\n", "<br>")
            break
    for t in detail.get("todos") or []:
        mark = "☑" if t.get("status") == "done" else "☐"
        blocked = " · 受阻" if t.get("blocked") else ""
        fb = _feedback_html(t.get("feedback") or [])
        subs = []
        for s in t.get("subtasks") or []:
            sm = "☑" if s.get("completed") else "☐"
            sb = " · 受阻" if s.get("blocked") else ""
            sfb = _feedback_html(s.get("feedback") or [])
            subs.append(
                f"<li>{sm} {html.escape(s.get('title') or '')} "
                f"{html.escape(s.get('due_date') or '')}{sb}{sfb}</li>"
            )
        sub_block = f"<ul>{''.join(subs)}</ul>" if subs else ""
        todo_html.append(
            f"<li>{mark} {html.escape(t.get('title') or '')} "
            f"{html.escape(t.get('due_date') or '')}{blocked}{fb}{sub_block}</li>"
        )

    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>{name} · 项目进度</title>
<style>
body{{margin:0;background:#f5f5f7;color:#1d1d1f;
  font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;
  padding:28px 16px;}}
.paper{{max-width:860px;margin:0 auto;background:#fff;border-radius:16px;
  box-shadow:0 1px 3px rgba(0,0,0,.06),0 8px 30px rgba(0,0,0,.06);padding:32px 36px;}}
h1{{font-size:24px;margin:0 0 6px;}}
.meta{{color:#6e6e73;font-size:13px;margin-bottom:18px;}}
h2{{font-size:16px;margin:22px 0 8px;}}
table{{border-collapse:collapse;width:100%;font-size:13px;}}
td,th{{border-bottom:1px solid #eee;padding:6px 4px;text-align:left;}}
ul{{padding-left:18px;}}
.dot{{display:inline-block;width:10px;height:10px;border-radius:99px;background:{color};margin-right:6px;}}
.brief{{background:#f5f5f7;border-radius:10px;padding:12px 14px;font-size:13px;line-height:1.6;}}
</style>
</head>
<body>
<div class="paper">
  <h1><span class="dot"></span>{icon} {name}</h1>
  <p class="meta">{desc or "无简介"} · 发布于 {generated}</p>
  <h2>本周时长</h2>
  <table><thead><tr><th>日期</th><th>有效时长</th></tr></thead>
  <tbody>{''.join(day_rows) or '<tr><td colspan="2">本周暂无匹配会话</td></tr>'}</tbody></table>
  <h2>本周分类</h2>
  <table><thead><tr><th>分类</th><th>有效时长</th></tr></thead>
  <tbody>{''.join(cat_rows) or '<tr><td colspan="2">暂无分类时长</td></tr>'}</tbody></table>
  <h2>里程碑</h2>
  <ul>{''.join(ms_html) or '<li>暂无里程碑</li>'}</ul>
  <h2>甘特图</h2>
  {gantt}
  <h2>待办与子任务</h2>
  <ul>{''.join(todo_html) or '<li>暂无已确认待办</li>'}</ul>
  {"<h2>Agent 简报</h2><div class='brief'>" + briefing + "</div>" if briefing else ""}
</div>
</body>
</html>
"""


def _fmt_sec(sec: int) -> str:
    h = sec // 3600
    m = (sec % 3600) // 60
    if h:
        return f"{h}小时{m}分"
    return f"{m}分钟"


def _feedback_html(items: list) -> str:
    if not items:
        return ""
    texts = "；".join(html.escape(i.get("feedback") or "") for i in items)
    return f"<div style='color:#d70015;font-size:12px'>反馈：{texts}</div>"
