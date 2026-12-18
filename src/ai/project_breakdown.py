"""项目任务拆分：纯文本提示 + JSON 容错解析。确认前只产出草案。"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from datetime import date, timedelta

logger = logging.getLogger(__name__)

_MAX_ITEMS = 40
_MAX_TITLE = 200


def build_breakdown_prompt(evidence: dict, current_draft: list | None = None) -> list[dict[str, str]]:
    project = evidence.get("project") or {}
    payload = {
        "project": {
            "name": project.get("name"),
            "description": project.get("description"),
        },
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
        "notes": evidence.get("notes") or [],
        "sessions": evidence.get("sessions") or [],
        "ocr": evidence.get("ocr") or [],
        "reports": evidence.get("reports") or [],
        "current_draft": current_draft or [],
    }
    system = (
        "你是职迹里的项目拆分助手。只输出 JSON 数组，不要解释。"
        "每条包含字段：key, title, kind, parent_todo_id, parent_key, due_date, start_date, "
        "milestone_id, milestone_name。"
        "kind 只能是 todo 或 subtask。"
        "subtask 必须挂在已有待办 parent_todo_id，或挂在本草案某条父待办的 parent_key。"
        "不要输出已经存在的正式待办标题。"
        "日期用 YYYY-MM-DD。条目不超过 12 条。"
    )
    user = "根据以下项目材料提出待办和子任务草案：\n" + json.dumps(payload, ensure_ascii=False)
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
    """无 LLM 或解析失败时，用里程碑和速记生成可审阅草案。"""
    items: list[dict] = []
    today = date.today()
    milestones = evidence.get("milestones") or []
    notes = evidence.get("notes") or []
    todos = evidence.get("todos") or []
    existing_titles = {str(t.get("title") or "").strip() for t in todos}

    if milestones:
        for i, m in enumerate(milestones):
            if m.get("completed"):
                continue
            title = f"推进里程碑：{m.get('name') or '未命名'}"
            if title in existing_titles:
                continue
            key = f"m{i+1}"
            due = m.get("due_date") or (today + timedelta(days=7 + i * 3)).isoformat()
            items.append({
                "key": key, "title": title, "kind": "todo",
                "parent_todo_id": None, "parent_key": "",
                "due_date": due, "start_date": today.isoformat(),
                "milestone_id": m.get("id"), "milestone_name": m.get("name") or "",
            })
            items.append({
                "key": f"{key}-s1", "title": f"核对「{m.get('name')}」所需材料",
                "kind": "subtask", "parent_todo_id": None, "parent_key": key,
                "due_date": due, "start_date": today.isoformat(),
                "milestone_id": m.get("id"), "milestone_name": m.get("name") or "",
            })
    if notes:
        parent_key = items[0]["key"] if items else "n1"
        if not items:
            items.append({
                "key": parent_key, "title": "整理项目速记并落实下一步",
                "kind": "todo", "parent_todo_id": None, "parent_key": "",
                "due_date": (today + timedelta(days=5)).isoformat(),
                "start_date": today.isoformat(),
                "milestone_id": None, "milestone_name": "",
            })
        for j, n in enumerate(notes[:4]):
            snippet = str(n.get("content") or "").strip().replace("\n", " ")[:40]
            if not snippet:
                continue
            items.append({
                "key": f"n-s{j+1}", "title": f"跟进：{snippet}",
                "kind": "subtask",
                "parent_todo_id": todos[0]["id"] if todos and not items[0].get("key") else None,
                "parent_key": parent_key if not todos else "",
                "due_date": (today + timedelta(days=4)).isoformat(),
                "start_date": today.isoformat(),
                "milestone_id": None, "milestone_name": "",
            })
            if todos:
                items[-1]["parent_todo_id"] = todos[0]["id"]
                items[-1]["parent_key"] = ""
    if not items:
        name = (evidence.get("project") or {}).get("name") or "本项目"
        key = "d1"
        due = (today + timedelta(days=7)).isoformat()
        items = [
            {
                "key": key, "title": f"明确「{name}」本周交付物", "kind": "todo",
                "parent_todo_id": None, "parent_key": "",
                "due_date": due, "start_date": today.isoformat(),
                "milestone_id": None, "milestone_name": "",
            },
            {
                "key": "d1-s1", "title": "列出未完成事项", "kind": "subtask",
                "parent_todo_id": None, "parent_key": key,
                "due_date": due, "start_date": today.isoformat(),
                "milestone_id": None, "milestone_name": "",
            },
            {
                "key": "d1-s2", "title": "标出受阻节点并写下原因", "kind": "subtask",
                "parent_todo_id": None, "parent_key": key,
                "due_date": due, "start_date": today.isoformat(),
                "milestone_id": None, "milestone_name": "",
            },
        ]
    return items[:_MAX_ITEMS]


def generate_breakdown_sync(llm_client, evidence: dict, current_draft: list | None = None) -> list[dict]:
    if llm_client is None:
        return fallback_draft(evidence)
    messages = build_breakdown_prompt(evidence, current_draft)
    try:
        content, _model = asyncio.run(llm_client.complete(messages))
        parsed = parse_breakdown_json(content)
        if parsed:
            return parsed
    except Exception:
        logger.exception("项目拆分 LLM 调用失败，改用本地草案")
    return fallback_draft(evidence)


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
