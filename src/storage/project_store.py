"""项目管理数据访问：里程碑、子任务、受阻、归集规则、拆分草案。

草案只存在 project_breakdown_drafts，确认前不写入 todos / todo_subtasks。
会话按规则匹配，一条会话只归入一个项目（按项目 id 升序，先命中者得）。
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING

from .database import VALID_SESSION_SQL

if TYPE_CHECKING:
    from .database import Database


def _now() -> str:
    return datetime.now().isoformat()


def _today() -> str:
    return date.today().isoformat()


def week_range(today: str | None = None) -> tuple[str, str]:
    """周一至周日（与前端 weekRange 对齐）"""
    d = date.fromisoformat(today or _today())
    monday = d - timedelta(days=d.weekday())
    sunday = monday + timedelta(days=6)
    return monday.isoformat(), sunday.isoformat()


class ProjectStore:
    """挂在 Database 上的项目模块读写"""

    def __init__(self, db: Database):
        self._db = db

    # ---------- 列表摘要 ----------

    def list_projects(self, include_archived: bool = False) -> list[dict]:
        projects = self._db.query_projects(include_archived=include_archived)
        start, end = week_range()
        out = []
        for p in projects:
            pid = p["id"]
            todos = self.query_project_todos(pid)
            open_todos = [t for t in todos if t["status"] != "done"]
            blocked = self.project_is_blocked(pid)
            week_seconds = self.week_active_seconds(pid, start, end)
            item = dict(p)
            item.update({
                "week_seconds": week_seconds,
                "open_todo_count": len(open_todos),
                "blocked": blocked,
            })
            out.append(item)
        return out

    def get_project(self, project_id: int) -> dict | None:
        for p in self._db.query_projects(include_archived=True):
            if p["id"] == project_id:
                return p
        return None

    def project_detail(self, project_id: int) -> dict | None:
        project = self.get_project(project_id)
        if not project:
            return None
        start, end = week_range()
        todos = self.query_project_todos(project_id)
        for t in todos:
            t["subtasks"] = self.query_subtasks(t["id"])
            t["feedback"] = self.query_feedback(project_id, "todo", t["id"])
            for s in t["subtasks"]:
                s["feedback"] = self.query_feedback(project_id, "subtask", s["id"])
        milestones = self.query_milestones(project_id)
        for m in milestones:
            m["feedback"] = self.query_feedback(project_id, "milestone", m["id"])
        notes = self.query_project_notes(project_id)
        sessions = self.query_matched_sessions(project_id, limit=40)
        rules = self.query_rules(project_id)
        draft = self.get_draft(project_id)
        unlinked_todos = self.query_unlinked_todos()
        unlinked_notes = self.query_unlinked_notes()
        files = self.query_files(project_id)
        return {
            "project": project,
            "files": files,
            "milestones": milestones,
            "todos": todos,
            "notes": notes,
            "sessions": sessions,
            "rules": rules,
            "draft": draft,
            "unlinked_todos": unlinked_todos,
            "unlinked_notes": unlinked_notes,
            "week_seconds": self.week_active_seconds(project_id, start, end),
            "week_by_day": self.week_by_day(project_id, start, end),
            "week_by_category": self.week_by_category(project_id, start, end),
            "blocked": self.project_is_blocked(project_id),
            "gantt": self.gantt_nodes(project_id),
            "week_start": start,
            "week_end": end,
        }

    # ---------- 待办 / 速记关联 ----------

    def query_project_todos(self, project_id: int) -> list[dict]:
        with self._db._cursor() as cur:
            cur.execute(
                """SELECT id, title, status, priority, note, due_date, source_type,
                          source_ref, is_draft, created_at, updated_at, completed_at,
                          sort_order, progress, project_id, start_date, milestone_id, blocked
                   FROM todos
                   WHERE deleted_at IS NULL AND is_draft = 0 AND project_id = ?
                   ORDER BY sort_order ASC, id ASC""",
                (project_id,),
            )
            rows = cur.fetchall()
        return [self._todo_row(r) for r in rows]

    def query_unlinked_todos(self) -> list[dict]:
        with self._db._cursor() as cur:
            cur.execute(
                """SELECT id, title, status, priority, note, due_date, source_type,
                          source_ref, is_draft, created_at, updated_at, completed_at,
                          sort_order, progress, project_id, start_date, milestone_id, blocked
                   FROM todos
                   WHERE deleted_at IS NULL AND is_draft = 0
                     AND (project_id IS NULL OR project_id = 0)
                   ORDER BY updated_at DESC LIMIT 50"""
            )
            rows = cur.fetchall()
        return [self._todo_row(r) for r in rows]

    def link_todo(self, todo_id: int, project_id: int | None) -> bool:
        return self._db.update_todo(todo_id, {
            "project_id": project_id,
            "updated_at": _now(),
        })

    def query_project_notes(self, project_id: int) -> list[dict]:
        with self._db._cursor() as cur:
            cur.execute(
                """SELECT id, content, tags, source, source_ref, linked_todo_id, pinned,
                          created_at, updated_at, deleted_at, project_id
                   FROM notes
                   WHERE deleted_at IS NULL AND project_id = ?
                   ORDER BY pinned DESC, created_at DESC""",
                (project_id,),
            )
            rows = cur.fetchall()
        return [self._note_row(r) for r in rows]

    def query_unlinked_notes(self) -> list[dict]:
        with self._db._cursor() as cur:
            cur.execute(
                """SELECT id, content, tags, source, source_ref, linked_todo_id, pinned,
                          created_at, updated_at, deleted_at, project_id
                   FROM notes
                   WHERE deleted_at IS NULL AND (project_id IS NULL OR project_id = 0)
                   ORDER BY created_at DESC LIMIT 50"""
            )
            rows = cur.fetchall()
        return [self._note_row(r) for r in rows]

    def link_note(self, note_id: int, project_id: int | None) -> bool:
        return self._db.update_note(note_id, {"project_id": project_id})

    # ---------- 里程碑 ----------

    def query_milestones(self, project_id: int) -> list[dict]:
        with self._db._cursor() as cur:
            cur.execute(
                """SELECT id, project_id, name, due_date, start_date, completed, blocked,
                          created_at, updated_at
                   FROM project_milestones WHERE project_id = ?
                   ORDER BY due_date ASC, id ASC""",
                (project_id,),
            )
            rows = cur.fetchall()
        return [{
            "id": r[0], "project_id": r[1], "name": r[2] or "",
            "due_date": r[3] or "", "start_date": r[4] or "",
            "completed": bool(r[5]), "blocked": bool(r[6]),
            "created_at": r[7] or "", "updated_at": r[8] or "",
        } for r in rows]

    def add_milestone(self, project_id: int, name: str, due_date: str = "",
                      start_date: str = "") -> int:
        now = _now()
        with self._db._cursor() as cur:
            cur.execute(
                """INSERT INTO project_milestones
                   (project_id, name, due_date, start_date, completed, blocked, created_at, updated_at)
                   VALUES (?, ?, ?, ?, 0, 0, ?, ?)""",
                (project_id, name, due_date or None, start_date or None, now, now),
            )
            return cur.lastrowid

    def update_milestone(self, milestone_id: int, fields: dict) -> bool:
        allowed = {"name", "due_date", "start_date", "completed", "blocked"}
        sets, vals = [], []
        for k in allowed:
            if k in fields:
                v = fields[k]
                if k in ("completed", "blocked"):
                    v = int(bool(v))
                sets.append(f"{k} = ?")
                vals.append(v)
        if not sets:
            return False
        sets.append("updated_at = ?")
        vals.append(_now())
        vals.append(milestone_id)
        with self._db._cursor() as cur:
            cur.execute(
                f"UPDATE project_milestones SET {', '.join(sets)} WHERE id = ?", vals
            )
            return cur.rowcount > 0

    def delete_milestone(self, milestone_id: int) -> bool:
        with self._db._cursor() as cur:
            cur.execute("DELETE FROM project_milestones WHERE id = ?", (milestone_id,))
            return cur.rowcount > 0

    # ---------- 子任务 ----------

    def query_subtasks(self, todo_id: int) -> list[dict]:
        with self._db._cursor() as cur:
            cur.execute(
                """SELECT id, todo_id, title, due_date, start_date, completed, blocked,
                          sort_order, created_at, updated_at
                   FROM todo_subtasks WHERE todo_id = ?
                   ORDER BY sort_order ASC, id ASC""",
                (todo_id,),
            )
            rows = cur.fetchall()
        items = [{
            "id": r[0], "todo_id": r[1], "title": r[2] or "",
            "due_date": r[3] or "", "start_date": r[4] or "",
            "completed": bool(r[5]), "blocked": bool(r[6]),
            "sort_order": float(r[7] or 0),
            "created_at": r[8] or "", "updated_at": r[9] or "",
        } for r in rows]
        return items

    def query_subtask(self, subtask_id: int) -> dict | None:
        with self._db._cursor() as cur:
            cur.execute(
                """SELECT id, todo_id, title, due_date, start_date, completed, blocked,
                          sort_order, created_at, updated_at
                   FROM todo_subtasks WHERE id = ?""",
                (subtask_id,),
            )
            r = cur.fetchone()
        if not r:
            return None
        return {
            "id": r[0], "todo_id": r[1], "title": r[2] or "",
            "due_date": r[3] or "", "start_date": r[4] or "",
            "completed": bool(r[5]), "blocked": bool(r[6]),
            "sort_order": float(r[7] or 0),
            "created_at": r[8] or "", "updated_at": r[9] or "",
        }

    def add_subtask(self, todo_id: int, title: str, due_date: str = "",
                    start_date: str = "") -> int:
        now = _now()
        with self._db._cursor() as cur:
            cur.execute(
                "SELECT COALESCE(MAX(sort_order), 0) + 1 FROM todo_subtasks WHERE todo_id = ?",
                (todo_id,),
            )
            order = cur.fetchone()[0]
            cur.execute(
                """INSERT INTO todo_subtasks
                   (todo_id, title, due_date, start_date, completed, blocked, sort_order,
                    created_at, updated_at)
                   VALUES (?, ?, ?, ?, 0, 0, ?, ?, ?)""",
                (todo_id, title, due_date or None, start_date or None, order, now, now),
            )
            sid = cur.lastrowid
        self.refresh_parent_progress(todo_id)
        return sid

    def update_subtask(self, subtask_id: int, fields: dict) -> bool:
        allowed = {"title", "due_date", "start_date", "completed", "blocked", "sort_order"}
        sets, vals = [], []
        for k in allowed:
            if k in fields:
                v = fields[k]
                if k in ("completed", "blocked"):
                    v = int(bool(v))
                sets.append(f"{k} = ?")
                vals.append(v)
        if not sets:
            return False
        sets.append("updated_at = ?")
        vals.append(_now())
        vals.append(subtask_id)
        with self._db._cursor() as cur:
            cur.execute(
                f"UPDATE todo_subtasks SET {', '.join(sets)} WHERE id = ?", vals
            )
            ok = cur.rowcount > 0
        sub = self.query_subtask(subtask_id)
        if sub:
            self.refresh_parent_progress(sub["todo_id"])
        return ok

    def set_subtask_completed(self, subtask_id: int, completed: bool) -> bool:
        return self.update_subtask(subtask_id, {"completed": completed})

    def delete_subtask(self, subtask_id: int) -> bool:
        sub = self.query_subtask(subtask_id)
        if not sub:
            return False
        with self._db._cursor() as cur:
            cur.execute("DELETE FROM todo_subtasks WHERE id = ?", (subtask_id,))
            ok = cur.rowcount > 0
        self.refresh_parent_progress(sub["todo_id"])
        return ok

    def refresh_parent_progress(self, todo_id: int) -> None:
        subs = self.query_subtasks(todo_id)
        if not subs:
            return
        done = sum(1 for s in subs if s["completed"])
        progress = int(round(100 * done / len(subs)))
        fields = {"progress": progress, "updated_at": _now()}
        if done == len(subs):
            fields["status"] = "done"
            fields["completed_at"] = _now()
        elif done > 0:
            fields["status"] = "in_progress"
            fields["completed_at"] = ""
        else:
            todo = self._db.query_todo(todo_id)
            if todo and todo.status == "done":
                fields["status"] = "pending"
                fields["completed_at"] = ""
        self._db.update_todo(todo_id, fields)

    # ---------- 受阻 ----------

    def query_feedback(self, project_id: int, node_type: str, node_id: int) -> list[dict]:
        with self._db._cursor() as cur:
            cur.execute(
                """SELECT id, project_id, node_type, node_id, feedback, created_at
                   FROM project_block_feedback
                   WHERE project_id = ? AND node_type = ? AND node_id = ?
                   ORDER BY id ASC""",
                (project_id, node_type, node_id),
            )
            rows = cur.fetchall()
        return [{
            "id": r[0], "project_id": r[1], "node_type": r[2],
            "node_id": r[3], "feedback": r[4] or "", "created_at": r[5] or "",
        } for r in rows]

    def query_all_feedback(self, project_id: int) -> list[dict]:
        with self._db._cursor() as cur:
            cur.execute(
                """SELECT id, project_id, node_type, node_id, feedback, created_at
                   FROM project_block_feedback WHERE project_id = ?
                   ORDER BY id ASC""",
                (project_id,),
            )
            rows = cur.fetchall()
        return [{
            "id": r[0], "project_id": r[1], "node_type": r[2],
            "node_id": r[3], "feedback": r[4] or "", "created_at": r[5] or "",
        } for r in rows]

    def set_blocked(self, project_id: int, node_type: str, node_id: int,
                    blocked: bool, feedback: str = "") -> bool:
        if node_type == "milestone":
            ok = self.update_milestone(node_id, {"blocked": blocked})
        elif node_type == "todo":
            ok = self._db.update_todo(node_id, {"blocked": int(bool(blocked)), "updated_at": _now()})
        elif node_type == "subtask":
            ok = self.update_subtask(node_id, {"blocked": blocked})
        else:
            return False
        text = (feedback or "").strip()
        if blocked and text:
            with self._db._cursor() as cur:
                cur.execute(
                    """INSERT INTO project_block_feedback
                       (project_id, node_type, node_id, feedback, created_at)
                       VALUES (?, ?, ?, ?, ?)""",
                    (project_id, node_type, node_id, text, _now()),
                )
            # 受阻反馈同时写成速记，指向对应节点
            note_id = self._db.insert_note(
                content=f"受阻反馈（{node_type} #{node_id}）：{text}",
                source="manual",
                source_ref=f"{node_type}:{node_id}",
                pinned=False,
            )
            self.link_note(note_id, project_id)
        return ok

    def project_is_blocked(self, project_id: int) -> bool:
        with self._db._cursor() as cur:
            cur.execute(
                "SELECT 1 FROM project_milestones WHERE project_id = ? AND blocked = 1 LIMIT 1",
                (project_id,),
            )
            if cur.fetchone():
                return True
            cur.execute(
                """SELECT 1 FROM todos
                   WHERE project_id = ? AND blocked = 1 AND deleted_at IS NULL AND is_draft = 0
                   LIMIT 1""",
                (project_id,),
            )
            if cur.fetchone():
                return True
            cur.execute(
                """SELECT 1 FROM todo_subtasks s
                   JOIN todos t ON t.id = s.todo_id
                   WHERE t.project_id = ? AND s.blocked = 1 AND t.deleted_at IS NULL
                   LIMIT 1""",
                (project_id,),
            )
            return cur.fetchone() is not None

    # ---------- 归集规则与会话匹配 ----------

    def query_rules(self, project_id: int) -> list[dict]:
        with self._db._cursor() as cur:
            cur.execute(
                """SELECT id, project_id, title_contains, process_name, created_at
                   FROM project_match_rules WHERE project_id = ? ORDER BY id ASC""",
                (project_id,),
            )
            rows = cur.fetchall()
        return [{
            "id": r[0], "project_id": r[1],
            "title_contains": r[2] or "", "process_name": r[3] or "",
            "created_at": r[4] or "",
        } for r in rows]

    def add_rule(self, project_id: int, title_contains: str = "",
                 process_name: str = "") -> int:
        title_contains = (title_contains or "").strip()
        process_name = (process_name or "").strip()
        if not title_contains and not process_name:
            raise ValueError("规则至少填写窗口标题包含或进程名")
        with self._db._cursor() as cur:
            cur.execute(
                """INSERT INTO project_match_rules
                   (project_id, title_contains, process_name, created_at)
                   VALUES (?, ?, ?, ?)""",
                (project_id, title_contains, process_name, _now()),
            )
            return cur.lastrowid

    def delete_rule(self, rule_id: int) -> bool:
        with self._db._cursor() as cur:
            cur.execute("DELETE FROM project_match_rules WHERE id = ?", (rule_id,))
            return cur.rowcount > 0

    def _all_rules_by_project(self) -> list[tuple[int, list[dict]]]:
        projects = self._db.query_projects(include_archived=False)
        projects.sort(key=lambda p: p["id"])
        return [(p["id"], self.query_rules(p["id"])) for p in projects]

    @staticmethod
    def rule_matches(rule: dict, process_name: str, window_title: str) -> bool:
        title_pat = (rule.get("title_contains") or "").strip()
        proc_pat = (rule.get("process_name") or "").strip()
        if not title_pat and not proc_pat:
            return False
        title_ok = (not title_pat) or (title_pat.lower() in (window_title or "").lower())
        proc_ok = (not proc_pat) or (proc_pat.lower() == (process_name or "").lower())
        return title_ok and proc_ok

    def match_session_project(self, process_name: str, window_title: str) -> int | None:
        for pid, rules in self._all_rules_by_project():
            for rule in rules:
                if self.rule_matches(rule, process_name, window_title):
                    return pid
        return None

    def query_matched_sessions(self, project_id: int, start: str | None = None,
                               end: str | None = None, limit: int = 80) -> list[dict]:
        conditions = [VALID_SESSION_SQL]
        params: list = []
        if start and end:
            conditions.append("DATE(start_time) BETWEEN ? AND ?")
            params.extend([start, end])
        where = " WHERE " + " AND ".join(conditions)
        with self._db._cursor() as cur:
            cur.execute(
                f"""SELECT id, start_time, end_time, process_name, window_title,
                           idle_seconds, active_seconds, is_filtered, category, icon
                    FROM sessions{where}
                    ORDER BY start_time DESC""",
                params,
            )
            rows = cur.fetchall()
        matched = []
        for r in rows:
            owner = self.match_session_project(r[3] or "", r[4] or "")
            if owner != project_id:
                continue
            matched.append({
                "id": r[0], "start_time": r[1] or "", "end_time": r[2] or "",
                "process_name": r[3] or "", "window_title": r[4] or "",
                "idle_seconds": r[5] or 0, "active_seconds": r[6] or 0,
                "is_filtered": bool(r[7]),
                "category": r[8] or "其他", "icon": r[9] or "📦",
            })
            if len(matched) >= limit:
                break
        return matched

    def week_active_seconds(self, project_id: int, start: str, end: str) -> float:
        sessions = self.query_matched_sessions(project_id, start, end, limit=10000)
        return float(sum(s["active_seconds"] or 0 for s in sessions))

    def week_by_day(self, project_id: int, start: str, end: str) -> list[dict]:
        sessions = self.query_matched_sessions(project_id, start, end, limit=10000)
        buckets: dict[str, float] = {}
        d = date.fromisoformat(start)
        last = date.fromisoformat(end)
        while d <= last:
            buckets[d.isoformat()] = 0.0
            d += timedelta(days=1)
        for s in sessions:
            day = (s["start_time"] or "")[:10]
            if day in buckets:
                buckets[day] += float(s["active_seconds"] or 0)
        return [{"date": k, "seconds": v} for k, v in buckets.items()]

    def week_by_category(self, project_id: int, start: str, end: str) -> list[dict]:
        sessions = self.query_matched_sessions(project_id, start, end, limit=10000)
        buckets: dict[str, float] = {}
        for s in sessions:
            cat = s.get("category") or "其他"
            buckets[cat] = buckets.get(cat, 0.0) + float(s["active_seconds"] or 0)
        items = [{"category": k, "seconds": v} for k, v in buckets.items()]
        items.sort(key=lambda x: x["seconds"], reverse=True)
        return items

    # ---------- 项目文件与背景 ----------

    def query_files(self, project_id: int) -> list[dict]:
        with self._db._cursor() as cur:
            cur.execute(
                """SELECT id, project_id, name, path, content, created_at
                   FROM project_files WHERE project_id = ? ORDER BY id ASC""",
                (project_id,),
            )
            rows = cur.fetchall()
        return [{
            "id": r[0], "project_id": r[1], "name": r[2] or "",
            "path": r[3] or "", "content": r[4] or "",
            "created_at": r[5] or "",
        } for r in rows]

    def add_file(self, project_id: int, name: str, path: str = "",
                 content: str = "") -> int:
        name = (name or "").strip() or "未命名文件"
        with self._db._cursor() as cur:
            cur.execute(
                """INSERT INTO project_files (project_id, name, path, content, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (project_id, name[:200], path or "", content or "", _now()),
            )
            return cur.lastrowid

    def delete_file(self, file_id: int) -> bool:
        with self._db._cursor() as cur:
            cur.execute("DELETE FROM project_files WHERE id = ?", (file_id,))
            return cur.rowcount > 0

    def set_background(self, project_id: int, background: str) -> bool:
        return self._db.update_project(project_id, {"background": background or ""})

    def set_background_analysis(self, project_id: int, analysis: str) -> bool:
        return self._db.update_project(project_id, {"background_analysis": analysis or ""})

    def has_breakdown_sources(self, project_id: int) -> bool:
        project = self.get_project(project_id) or {}
        if (project.get("background") or "").strip():
            return True
        for f in self.query_files(project_id):
            if (f.get("content") or "").strip() or (f.get("name") or "").strip():
                return True
        return False

    # ---------- 拆分草案 ----------

    def get_draft(self, project_id: int) -> dict | None:
        with self._db._cursor() as cur:
            cur.execute(
                "SELECT payload, updated_at FROM project_breakdown_drafts WHERE project_id = ?",
                (project_id,),
            )
            row = cur.fetchone()
        if not row:
            return None
        try:
            items = json.loads(row[0] or "[]")
        except json.JSONDecodeError:
            items = []
        if not isinstance(items, list):
            items = []
        return {"project_id": project_id, "items": items, "updated_at": row[1] or ""}

    def save_draft(self, project_id: int, items: list) -> dict:
        payload = json.dumps(items or [], ensure_ascii=False)
        now = _now()
        with self._db._cursor() as cur:
            cur.execute(
                """INSERT INTO project_breakdown_drafts (project_id, payload, updated_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(project_id) DO UPDATE SET payload = excluded.payload,
                                                        updated_at = excluded.updated_at""",
                (project_id, payload, now),
            )
        return {"project_id": project_id, "items": items or [], "updated_at": now}

    def clear_draft(self, project_id: int) -> None:
        with self._db._cursor() as cur:
            cur.execute(
                "DELETE FROM project_breakdown_drafts WHERE project_id = ?",
                (project_id,),
            )

    def confirm_draft(self, project_id: int, items: list | None = None) -> dict:
        """把草案写成正式待办和子任务。items 为空则用已保存草案。"""
        if items is None:
            draft = self.get_draft(project_id)
            items = (draft or {}).get("items") or []
        created_todos = []
        created_subtasks = []
        key_to_todo: dict[str, int] = {}

        # 先写父待办
        for raw in items:
            item = raw if isinstance(raw, dict) else {}
            kind = (item.get("kind") or "todo").strip()
            title = str(item.get("title") or "").strip()
            if not title:
                continue
            if kind == "subtask":
                continue
            from .models import TodoRecord
            now = _now()
            todo_id = self._db.insert_todo(TodoRecord(
                title=title[:200],
                status="pending",
                priority="normal",
                note="",
                due_date=str(item.get("due_date") or ""),
                source_type="project_breakdown",
                source_ref=str(project_id),
                is_draft=False,
                created_at=now,
                updated_at=now,
            ))
            self._db.update_todo(todo_id, {
                "project_id": project_id,
                "start_date": str(item.get("start_date") or "") or None,
                "milestone_id": item.get("milestone_id") or None,
                "updated_at": now,
            })
            created_todos.append(todo_id)
            key = str(item.get("key") or "")
            if key:
                key_to_todo[key] = todo_id

        # 再写子任务
        for raw in items:
            item = raw if isinstance(raw, dict) else {}
            kind = (item.get("kind") or "todo").strip()
            title = str(item.get("title") or "").strip()
            if not title or kind != "subtask":
                continue
            parent_id = item.get("parent_todo_id")
            if not parent_id:
                parent_key = str(item.get("parent_key") or "")
                parent_id = key_to_todo.get(parent_key)
            if not parent_id:
                # 没有父待办时升为父待办，避免丢条目
                from .models import TodoRecord
                now = _now()
                todo_id = self._db.insert_todo(TodoRecord(
                    title=title[:200], status="pending", priority="normal",
                    due_date=str(item.get("due_date") or ""),
                    source_type="project_breakdown", source_ref=str(project_id),
                    is_draft=False, created_at=now, updated_at=now,
                ))
                self._db.update_todo(todo_id, {
                    "project_id": project_id,
                    "milestone_id": item.get("milestone_id") or None,
                    "updated_at": now,
                })
                created_todos.append(todo_id)
                continue
            sid = self.add_subtask(
                int(parent_id), title[:200],
                due_date=str(item.get("due_date") or ""),
                start_date=str(item.get("start_date") or ""),
            )
            created_subtasks.append(sid)

        self.clear_draft(project_id)
        return {"todos": created_todos, "subtasks": created_subtasks}

    def count_formal_todos(self) -> int:
        with self._db._cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM todos WHERE deleted_at IS NULL AND is_draft = 0"
            )
            return int(cur.fetchone()[0])

    def count_subtasks(self) -> int:
        with self._db._cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM todo_subtasks")
            return int(cur.fetchone()[0])

    # ---------- 甘特节点（只含已确认） ----------

    def gantt_nodes(self, project_id: int) -> list[dict]:
        nodes = []
        for m in self.query_milestones(project_id):
            nodes.append({
                "id": f"milestone-{m['id']}",
                "node_type": "milestone",
                "node_id": m["id"],
                "title": m["name"],
                "start_date": m["start_date"],
                "due_date": m["due_date"],
                "completed": m["completed"],
                "blocked": m["blocked"],
            })
        for t in self.query_project_todos(project_id):
            nodes.append({
                "id": f"todo-{t['id']}",
                "node_type": "todo",
                "node_id": t["id"],
                "title": t["title"],
                "start_date": t.get("start_date") or "",
                "due_date": t.get("due_date") or "",
                "completed": t["status"] == "done",
                "blocked": bool(t.get("blocked")),
            })
            for s in self.query_subtasks(t["id"]):
                nodes.append({
                    "id": f"subtask-{s['id']}",
                    "node_type": "subtask",
                    "node_id": s["id"],
                    "title": s["title"],
                    "start_date": s["start_date"],
                    "due_date": s["due_date"],
                    "completed": s["completed"],
                    "blocked": s["blocked"],
                    "parent_todo_id": t["id"],
                })
        return nodes

    # ---------- Agent 可读证据 ----------

    def collect_evidence(self, project_id: int) -> dict:
        project = self.get_project(project_id) or {}
        start, end = week_range()
        sessions = self.query_matched_sessions(project_id, start, end, limit=30)
        notes = self.query_project_notes(project_id)
        todos = self.query_project_todos(project_id)
        for t in todos:
            t["subtasks"] = self.query_subtasks(t["id"])
        ocr = self._query_matched_ocr(project_id, limit=12)
        reports = self._recent_reports(limit=3)
        files = [{
            "name": f["name"], "path": f["path"],
            "content": (f.get("content") or "")[:8000],
        } for f in self.query_files(project_id)]
        return {
            "project": project,
            "background": (project.get("background") or "").strip(),
            "background_analysis": (project.get("background_analysis") or "").strip(),
            "files": files,
            "milestones": self.query_milestones(project_id),
            "todos": todos,
            "notes": [{"content": n["content"], "source": n["source"]} for n in notes],
            "sessions": [{
                "process_name": s["process_name"],
                "window_title": s["window_title"],
                "active_seconds": s["active_seconds"],
                "category": s["category"],
            } for s in sessions if not s.get("is_filtered")],
            "ocr": ocr,
            "reports": reports,
        }

    def _query_matched_ocr(self, project_id: int, limit: int = 12) -> list[dict]:
        with self._db._cursor() as cur:
            cur.execute(
                """SELECT timestamp, process_name, window_title, content, summary, is_filtered
                   FROM ocr_records ORDER BY timestamp DESC LIMIT 80"""
            )
            rows = cur.fetchall()
        out = []
        for r in rows:
            if r[5]:
                continue
            owner = self.match_session_project(r[1] or "", r[2] or "")
            if owner != project_id:
                continue
            out.append({
                "timestamp": r[0] or "",
                "summary": (r[4] or r[3] or "")[:200],
            })
            if len(out) >= limit:
                break
        return out

    def _recent_reports(self, limit: int = 3) -> list[dict]:
        with self._db._cursor() as cur:
            try:
                cur.execute(
                    """SELECT report_date, structured_report FROM daily_reports
                       ORDER BY report_date DESC LIMIT ?""",
                    (limit,),
                )
                rows = cur.fetchall()
            except Exception:
                return []
        return [{"date": r[0], "text": (r[1] or "")[:800]} for r in rows]

    # ---------- helpers ----------

    @staticmethod
    def _todo_row(r) -> dict:
        return {
            "id": r[0], "title": r[1] or "", "status": r[2] or "pending",
            "priority": r[3] or "normal", "note": r[4] or "",
            "due_date": r[5] or "", "source_type": r[6] or "manual",
            "source_ref": r[7] or "", "is_draft": bool(r[8]),
            "created_at": r[9] or "", "updated_at": r[10] or "",
            "completed_at": r[11] or "", "sort_order": float(r[12] or 0),
            "progress": int(r[13] or 0),
            "project_id": r[14], "start_date": r[15] or "",
            "milestone_id": r[16], "blocked": bool(r[17] or 0),
        }

    @staticmethod
    def _note_row(r) -> dict:
        return {
            "id": r[0], "content": r[1] or "", "tags": r[2] or "",
            "source": r[3] or "manual", "source_ref": r[4] or "",
            "linked_todo_id": r[5], "pinned": bool(r[6]),
            "created_at": r[7] or "", "updated_at": r[8] or "",
            "deleted_at": r[9] or "", "project_id": r[10],
        }
