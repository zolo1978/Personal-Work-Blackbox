"""项目管理：列表、里程碑、子任务勾选、受阻、草案确认、归集规则、发布件"""

import json

import pytest

from src.ai.project_breakdown import fallback_draft, parse_breakdown_json
from src.storage.database import Database
from src.storage.models import SessionRecord, TodoRecord
from src.storage.project_exporter import render_gantt_svg, render_project_html
from src.storage.project_store import ProjectStore
from src.ui.web_api import BlackboxAPI


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "test_project.db")
    database.initialize()
    yield database
    database.close()


@pytest.fixture
def store(db):
    return ProjectStore(db)


def _todo(db, title="父待办", project_id=None):
    now = "2026-12-19T09:00:00"
    tid = db.insert_todo(TodoRecord(
        title=title, status="pending", priority="normal",
        is_draft=False, created_at=now, updated_at=now,
    ))
    if project_id:
        db.update_todo(tid, {"project_id": project_id, "updated_at": now})
    return tid


class TestProjectStore:
    def test_list_includes_open_count_and_blocked(self, db, store):
        pid = db.insert_project("耳机", description="Q3")
        _todo(db, "未完成", pid)
        store.add_milestone(pid, "外观冻结", "2026-12-25")
        items = store.list_projects()
        assert len(items) == 1
        assert items[0]["open_todo_count"] == 1
        assert items[0]["blocked"] is False

    def test_milestone_and_subtask_checkbox(self, db, store):
        pid = db.insert_project("耳机")
        mid = store.add_milestone(pid, "客户评审", "2026-12-30")
        store.update_milestone(mid, {"completed": True})
        assert store.query_milestones(pid)[0]["completed"] is True

        tid = _todo(db, "提交评审材料", pid)
        s1 = store.add_subtask(tid, "整理尺寸", due_date="2026-12-22")
        s2 = store.add_subtask(tid, "导出图纸", due_date="2026-12-23")
        store.set_subtask_completed(s1, True)
        parent = db.query_todo(tid)
        assert parent.progress == 50
        assert parent.status == "in_progress"
        store.set_subtask_completed(s2, True)
        parent = db.query_todo(tid)
        assert parent.progress == 100
        assert parent.status == "done"
        store.set_subtask_completed(s2, False)
        parent = db.query_todo(tid)
        assert parent.status != "done"

    def test_block_feedback_appends(self, db, store):
        pid = db.insert_project("耳机")
        mid = store.add_milestone(pid, "外观冻结", "2026-12-25")
        store.set_blocked(pid, "milestone", mid, True, "等客户确认尺寸")
        store.set_blocked(pid, "milestone", mid, True, "供应商尚未回复")
        fb = store.query_feedback(pid, "milestone", mid)
        assert [x["feedback"] for x in fb] == ["等客户确认尺寸", "供应商尚未回复"]
        assert store.project_is_blocked(pid) is True
        store.set_blocked(pid, "milestone", mid, False)
        assert store.project_is_blocked(pid) is False
        assert len(store.query_feedback(pid, "milestone", mid)) == 2

    def test_session_belongs_to_one_project(self, db, store):
        p1 = db.insert_project("项目甲")
        p2 = db.insert_project("项目乙")
        store.add_rule(p1, title_contains="SolidWorks")
        store.add_rule(p2, title_contains="SolidWorks")
        db.insert_session(SessionRecord(
            start_time="2026-12-19T10:00:00", end_time="2026-12-19T11:00:00",
            process_name="sldworks.exe", window_title="零件1 - SolidWorks",
            active_seconds=3600, category="工程设计",
        ))
        owner = store.match_session_project("sldworks.exe", "零件1 - SolidWorks")
        assert owner == p1
        assert store.query_matched_sessions(p1)
        assert store.query_matched_sessions(p2) == []

    def test_draft_does_not_write_formal_tasks(self, db, store):
        pid = db.insert_project("耳机")
        before_todos = store.count_formal_todos()
        before_subs = store.count_subtasks()
        store.save_draft(pid, [
            {"key": "a", "title": "草案父待办", "kind": "todo", "due_date": "2026-12-28"},
            {"key": "a1", "title": "草案子任务", "kind": "subtask", "parent_key": "a"},
        ])
        assert store.count_formal_todos() == before_todos
        assert store.count_subtasks() == before_subs
        gantt = store.gantt_nodes(pid)
        assert all("草案" not in (n.get("title") or "") for n in gantt)
        store.clear_draft(pid)
        assert store.get_draft(pid) is None
        assert store.count_formal_todos() == before_todos

    def test_confirm_writes_todos_and_subtasks(self, db, store):
        pid = db.insert_project("耳机")
        items = [
            {"key": "a", "title": "确认后的父待办", "kind": "todo",
             "due_date": "2026-12-28", "milestone_id": None},
            {"key": "a1", "title": "确认后的子任务", "kind": "subtask",
             "parent_key": "a", "due_date": "2026-12-26"},
        ]
        result = store.confirm_draft(pid, items)
        assert len(result["todos"]) == 1
        assert len(result["subtasks"]) == 1
        todos = store.query_project_todos(pid)
        assert todos[0]["title"] == "确认后的父待办"
        assert store.query_subtasks(todos[0]["id"])[0]["title"] == "确认后的子任务"
        titles = [n["title"] for n in store.gantt_nodes(pid)]
        assert "确认后的父待办" in titles
        assert "确认后的子任务" in titles

    def test_link_note_and_todo(self, db, store):
        pid = db.insert_project("耳机")
        tid = _todo(db, "未归入")
        nid = db.insert_note("一条速记")
        store.link_todo(tid, pid)
        store.link_note(nid, pid)
        assert store.query_project_todos(pid)[0]["id"] == tid
        assert store.query_project_notes(pid)[0]["id"] == nid
        store.link_todo(tid, None)
        store.link_note(nid, None)
        assert store.query_project_todos(pid) == []
        assert store.query_project_notes(pid) == []


class TestBreakdownParse:
    def test_parse_fenced_json(self):
        raw = """```json
        [{"title": "写方案", "kind": "todo", "due_date": "2026-12-21"}]
        ```"""
        items = parse_breakdown_json(raw)
        assert items[0]["title"] == "写方案"
        assert items[0]["kind"] == "todo"

    def test_fallback_has_items(self):
        items = fallback_draft({"project": {"name": "耳机"}, "milestones": [], "notes": [], "todos": []})
        assert len(items) >= 2
        assert items[0]["kind"] == "todo"


class TestExporter:
    def test_html_excludes_draft_and_raw_capture(self, db, store):
        pid = db.insert_project("耳机", description="简介")
        store.save_draft(pid, [{"key": "x", "title": "秘密草案", "kind": "todo"}])
        tid = _todo(db, "正式待办", pid)
        store.add_subtask(tid, "正式子任务", due_date="2026-12-22")
        store.add_milestone(pid, "外观冻结", "2026-12-25")
        detail = store.project_detail(pid)
        html = render_project_html(detail)
        assert "正式待办" in html
        assert "正式子任务" in html
        assert "外观冻结" in html
        assert "秘密草案" not in html
        assert "<svg" in html
        svg = render_gantt_svg(detail["gantt"])
        assert "秘密草案" not in svg


class _FakeEngine:
    def __init__(self, db):
        self._db = db
        self._report_generator = None

    def shutdown(self):
        pass


class TestProjectAPI:
    def test_confirm_required_before_todos(self, db):
        api = BlackboxAPI(_FakeEngine(db))
        pid = db.insert_project("耳机")
        api.save_breakdown_draft(pid, [
            {"key": "a", "title": "窗口草案", "kind": "todo"},
        ])
        assert api.get_todos(include_drafts=False) == []
        preview = api.get_project_publish_preview(pid)
        dumped = json.dumps(preview, ensure_ascii=False)
        assert "窗口草案" not in dumped
        api.cancel_breakdown_draft(pid)
        assert api.get_todos(include_drafts=False) == []
        api.save_breakdown_draft(pid, [
            {"key": "a", "title": "确认条目", "kind": "todo", "due_date": "2026-12-28"},
        ])
        r = api.confirm_breakdown(pid)
        assert r["ok"] is True
        titles = [t["title"] for t in api.get_todos(include_drafts=False)]
        assert "确认条目" in titles
