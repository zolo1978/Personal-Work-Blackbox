"""项目任务拆分：先读项目文件和背景，再提案。确认前只产出草案。"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import date, timedelta

logger = logging.getLogger(__name__)

_MAX_ITEMS = 40
_MAX_TITLE = 200
NEED_SOURCES_MSG = "请先附上项目文件或写下项目背景。没有这些材料时，Agent 不会凭空拆分任务。"


def has_breakdown_sources(evidence: dict) -> bool:
    background = str(evidence.get("background") or "").strip()
    if background:
        return True
    for f in evidence.get("files") or []:
        if str(f.get("content") or "").strip() or str(f.get("name") or "").strip():
            return True
    return False


def analyze_background(evidence: dict) -> str:
    """根据已附文件和用户写下的背景，整理一段项目背景分析。"""
    project = evidence.get("project") or {}
    lines = [f"项目：{project.get('name') or ''}"]
    background = str(evidence.get("background") or "").strip()
    if background:
        lines.append("用户背景：" + background[:600])
    files = evidence.get("files") or []
    if files:
        lines.append("已读文件：")
        for f in files:
            name = f.get("name") or "未命名文件"
            snippet = str(f.get("content") or "").strip().replace("\n", " ")[:180]
            lines.append(f"- {name}：{snippet or '（未能读出正文）'}")
    milestones = evidence.get("milestones") or []
    if milestones:
        names = "、".join(m.get("name") or "" for m in milestones if m.get("name"))
        if names:
            lines.append("已有里程碑：" + names)
    return "\n".join(lines)


def build_breakdown_prompt(evidence: dict, current_draft: list | None = None) -> list[dict[str, str]]:
    project = evidence.get("project") or {}
    payload = {
        "project": {
            "name": project.get("name"),
            "description": project.get("description"),
        },
        "background": evidence.get("background") or "",
        "background_analysis": evidence.get("background_analysis") or analyze_background(evidence),
        "files": evidence.get("files") or [],
        "milestones": evidence.get("milestones") or [],
        "todos": [
            {
                "id": t.get("id"),
                "title": t.get("title"),
                "status": t.get("status"),
                "due_date": t.get("due_date"),
                "subtasks": [
                    {"title": s.get("title"), "completed": s.get("completed")}
                    for s in (t.get("subtasks") or [])
                ],
            }
            for t in (evidence.get("todos") or [])
        ],
        "current_draft": current_draft or [],
    }
    system = (
        "你是职迹里的项目拆分助手。必须先阅读项目文件和项目背景，再提出任务。"
        "只输出 JSON 数组，不要解释。"
        "每条包含字段：key, title, kind, parent_todo_id, parent_key, due_date, start_date, "
        "milestone_id, milestone_name, source。"
        "source 必须写明该条来自哪一份文件名，或背景里的哪一句，禁止空着。"
        "kind 只能是 todo 或 subtask。"
        "subtask 必须挂在已有待办 parent_todo_id，或挂在本草案某条父待办的 parent_key。"
        "不要输出已经存在的正式待办标题。不要编造文件和背景里没有的任务。"
        "日期用 YYYY-MM-DD。条目不超过 12 条。"
    )
    user = "根据以下项目文件和背景提出待办和子任务草案：\n" + json.dumps(payload, ensure_ascii=False)
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def parse_breakdown_json(content: str) -> list[dict]:
    if not content or not content.strip():
        return []
    text = _strip_code_fence(content.strip())
    array_text = _extract_json_array(text)
    if array_text is None:
        logger.warning("拆分结果不是 JSON 数组: %s", content[:200])
        return []
    try:
        data = json.loads(array_text)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    cleaned = []
    for i, item in enumerate(data):
        row = _clean_item(item, i)
        if row:
            cleaned.append(row)
        if len(cleaned) >= _MAX_ITEMS:
            break
    return cleaned


def fallback_draft(evidence: dict) -> list[dict]:
    """无 LLM 或解析失败时，只从文件和背景抽出可审阅草案，并写上来源。"""
    if not has_breakdown_sources(evidence):
        return []
    items: list[dict] = []
    today = date.today()
    due = (today + timedelta(days=7)).isoformat()
    todos = evidence.get("todos") or []
    existing_titles = {str(t.get("title") or "").strip() for t in todos}

    for fi, f in enumerate(evidence.get("files") or []):
        name = str(f.get("name") or "未命名文件")
        points = _extract_points(str(f.get("content") or ""))
        if not points:
            continue
        key = f"f{fi+1}"
        parent_title = f"落实「{name}」中的事项"
        if parent_title not in existing_titles:
            items.append(_item(key, parent_title, "todo", due, today.isoformat(), f"文件 {name}"))
        for pi, point in enumerate(points[:4]):
            items.append(_item(
                f"{key}-s{pi+1}", point[:_MAX_TITLE], "subtask", due, today.isoformat(),
                f"文件 {name}：{point[:40]}", parent_key=key,
            ))

    background = str(evidence.get("background") or "").strip()
    if background:
        points = _extract_points(background) or [background[:80]]
        key = "bg1"
        parent_title = "按项目背景推进交付"
        if parent_title not in existing_titles:
            items.append(_item(key, parent_title, "todo", due, today.isoformat(), "项目背景"))
        for pi, point in enumerate(points[:4]):
            items.append(_item(
                f"{key}-s{pi+1}", point[:_MAX_TITLE], "subtask", due, today.isoformat(),
                f"项目背景：{point[:40]}", parent_key=key,
            ))
    return items[:_MAX_ITEMS]


def generate_breakdown_sync(llm_client, evidence: dict, current_draft: list | None = None) -> dict:
    """返回 {ok, items, analysis, error, need_sources}。无材料时不编造草案。"""
    if not has_breakdown_sources(evidence):
        return {
            "ok": False, "need_sources": True, "items": [],
            "analysis": "", "error": NEED_SOURCES_MSG,
        }
    analysis = analyze_background(evidence)
    evidence = dict(evidence)
    evidence["background_analysis"] = analysis
    items: list[dict] = []
    if llm_client is not None:
        messages = build_breakdown_prompt(evidence, current_draft)
        try:
            content, _model = asyncio.run(llm_client.complete(messages))
            items = parse_breakdown_json(content)
        except Exception:
            logger.exception("项目拆分 LLM 调用失败，改用文件与背景抽取")
    if not items:
        items = fallback_draft(evidence)
    items = [it for it in items if str(it.get("source") or "").strip()]
    if not items:
        return {
            "ok": False, "need_sources": False, "items": [],
            "analysis": analysis,
            "error": "已阅读文件和背景，但没有抽出可确认的任务。请补充更具体的材料。",
        }
    return {"ok": True, "need_sources": False, "items": items, "analysis": analysis, "error": ""}


def build_briefing(evidence: dict) -> str:
    project = evidence.get("project") or {}
    lines = [f"【项目简报】{project.get('name') or ''}"]
    milestones = evidence.get("milestones") or []
    current = next((m for m in milestones if not m.get("completed")), None)
    if current:
        lines.append(f"当前里程碑：{current.get('name')}（{current.get('due_date') or '未定日期'}）")
    elif milestones:
        lines.append("当前里程碑：全部完成")
    else:
        lines.append("当前里程碑：尚未设定")
    open_subs = []
    blocked_nodes = []
    for m in milestones:
        if m.get("blocked"):
            blocked_nodes.append(f"里程碑「{m.get('name')}」")
    for t in evidence.get("todos") or []:
        if t.get("blocked"):
            blocked_nodes.append(f"待办「{t.get('title')}」")
        for s in t.get("subtasks") or []:
            if not s.get("completed"):
                open_subs.append(s.get("title"))
            if s.get("blocked"):
                blocked_nodes.append(f"子任务「{s.get('title')}」")
    if open_subs:
        lines.append("未完成子任务：" + "；".join(open_subs[:8]))
    else:
        lines.append("未完成子任务：无")
    if blocked_nodes:
        lines.append("受阻节点：" + "；".join(blocked_nodes))
    else:
        lines.append("受阻节点：无")
    return "\n".join(lines)


def read_project_file(path: str) -> tuple[str, str]:
    """读取本机项目文件，返回 (文件名, 正文摘录)。"""
    from pathlib import Path

    p = Path(path)
    name = p.name
    if not p.is_file():
        raise FileNotFoundError(f"找不到文件：{path}")
    raw = p.read_bytes()[:200_000]
    text = ""
    for enc in ("utf-8", "gbk", "utf-16"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text:
        text = "（该文件不是可直接阅读的文本，已记录文件名，请另附说明或文本稿。）"
    return name, text[:20_000]


def _item(key, title, kind, due, start, source, parent_key=""):
    return {
        "key": key, "title": title, "kind": kind,
        "parent_todo_id": None, "parent_key": parent_key,
        "due_date": due, "start_date": start,
        "milestone_id": None, "milestone_name": "",
        "source": source,
    }


def _extract_points(text: str) -> list[str]:
    points = []
    for raw in (text or "").splitlines():
        line = raw.strip().lstrip("#*-•").strip()
        line = re.sub(r"^\d+[\.、\)]\s*", "", line)
        if len(line) < 4:
            continue
        if line not in points:
            points.append(line)
        if len(points) >= 8:
            break
    if not points and text.strip():
        points.append(text.strip().replace("\n", " ")[:80])
    return points


def _clean_item(item, index: int) -> dict | None:
    if not isinstance(item, dict):
        return None
    title = str(item.get("title") or "").strip()[:_MAX_TITLE]
    if not title:
        return None
    kind = str(item.get("kind") or "todo").strip().lower()
    if kind not in ("todo", "subtask"):
        kind = "todo"
    parent_todo_id = item.get("parent_todo_id")
    try:
        parent_todo_id = int(parent_todo_id) if parent_todo_id not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        parent_todo_id = None
    milestone_id = item.get("milestone_id")
    try:
        milestone_id = int(milestone_id) if milestone_id not in (None, "", 0, "0") else None
    except (TypeError, ValueError):
        milestone_id = None
    source = str(item.get("source") or item.get("citation") or "").strip()
    return {
        "key": str(item.get("key") or f"k{index+1}"),
        "title": title,
        "kind": kind,
        "parent_todo_id": parent_todo_id,
        "parent_key": str(item.get("parent_key") or ""),
        "due_date": str(item.get("due_date") or "")[:10],
        "start_date": str(item.get("start_date") or "")[:10],
        "milestone_id": milestone_id,
        "milestone_name": str(item.get("milestone_name") or ""),
        "source": source,
    }


def _strip_code_fence(text: str) -> str:
    m = re.match(r"^```(?:json)?\s*\n?(.*?)\n?```\s*$", text, re.DOTALL | re.IGNORECASE)
    return m.group(1).strip() if m else text


def _extract_json_array(text: str) -> str | None:
    start = text.find("[")
    if start == -1:
        return None
    depth = 0
    in_str = False
    escape = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    return text[start:i + 1]
    return None
