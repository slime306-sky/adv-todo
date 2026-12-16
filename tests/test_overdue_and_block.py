import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

os.environ["DATABASE_URL"] = "sqlite:///./test_adv_todo_tmp.db"

ADV_TODO_ROOT = Path(__file__).resolve().parents[1]
sys.path = [str(ADV_TODO_ROOT)] + [
    p for p in sys.path if p != str(ADV_TODO_ROOT) and "platform-integration" not in p
]
for _mod in list(sys.modules):
    if _mod == "app" or _mod.startswith("app."):
        del sys.modules[_mod]

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

from app.core.database import Base  # noqa: E402
from app.core.security import create_access_token, get_db, hash_password  # noqa: E402
from app.main import app  # noqa: E402
from app.models.sub_task import SubTask  # noqa: E402
from app.models.task import Task, TaskStatus  # noqa: E402
from app.models.user import User  # noqa: E402


def _setup_test_client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    db = TestingSessionLocal()
    admin = User(username="admin_test", email="admin@test.com", password=hash_password("pass12345"), role="admin")
    emp = User(username="emp_test", email="emp@test.com", password=hash_password("pass12345"), role="user")
    db.add_all([admin, emp])
    db.commit()
    db.refresh(admin)
    db.refresh(emp)

    admin_token = create_access_token({"sub": admin.username})
    emp_token = create_access_token({"sub": emp.username})
    db.close()

    return TestClient(app), TestingSessionLocal, admin, emp, admin_token, emp_token


def test_overdue_tag_and_filter():
    client, SessionLocal, admin, emp, admin_token, emp_token = _setup_test_client()
    try:
        db = SessionLocal()
        past_start = datetime.utcnow() - timedelta(days=3)
        past_end = datetime.utcnow() - timedelta(hours=2)
        future_end = datetime.utcnow() + timedelta(days=2)

        overdue_task = Task(
            title="Overdue Task",
            description="Past deadline",
            status=TaskStatus.in_progress.value,
            start_date=past_start,
            end_date=past_end,
            created_by=admin.id,
        )
        ontime_task = Task(
            title="On-Time Task",
            description="Future deadline",
            status=TaskStatus.in_progress.value,
            start_date=datetime.utcnow(),
            end_date=future_end,
            created_by=admin.id,
        )
        db.add_all([overdue_task, ontime_task])
        db.commit()
        db.refresh(overdue_task)
        db.refresh(ontime_task)

        overdue_st = SubTask(
            title="Overdue Subtask",
            description="Late",
            task_id=overdue_task.id,
            created_by=admin.id,
            assigned_to=emp.id,
            estimated_days=1,
            estimated_hours=0,
            start_date=past_start,
            end_date=past_end,
        )
        db.add(overdue_st)
        db.commit()
        overdue_task_id = overdue_task.id
        db.close()

        headers = {"Authorization": f"Bearer {admin_token}"}
        res = client.get("/tasks?overdue=true", headers=headers)
        assert res.status_code == 200, res.text
        items = res.json()["items"]
        assert len(items) == 1
        assert items[0]["id"] == overdue_task_id
        assert items[0]["is_overdue"] is True
        assert items[0]["tag"] == "overdue"

        st_res = client.get(f"/subtasks?overdue=true", headers=headers)
        assert st_res.status_code == 200, st_res.text
        st_items = st_res.json()["items"]
        assert len(st_items) == 1
        assert st_items[0]["is_overdue"] is True
        assert st_items[0]["tag"] == "overdue"
    finally:
        app.dependency_overrides.clear()


def test_block_request_admin_approve_full_pause_and_unblock(monkeypatch):
    monkeypatch.setattr("app.core.notifications.notify", lambda *args, **kwargs: None)
    client, SessionLocal, admin, emp, admin_token, emp_token = _setup_test_client()
    try:
        db = SessionLocal()
        past_start = datetime.utcnow() - timedelta(days=2)
        past_end = datetime.utcnow() - timedelta(hours=1)
        task = Task(
            title="Blockable Task",
            description="Waiting on vendor",
            status=TaskStatus.in_progress.value,
            start_date=past_start,
            end_date=past_end,
            created_by=admin.id,
        )
        db.add(task)
        db.commit()
        db.refresh(task)

        st = SubTask(
            title="Subtask 1",
            description="Work item",
            task_id=task.id,
            created_by=admin.id,
            assigned_to=emp.id,
            estimated_days=1,
            estimated_hours=0,
            start_date=past_start,
            end_date=past_end,
        )
        db.add(st)
        db.commit()
        db.refresh(st)
        task_id = task.id
        st_id = st.id
        db.close()

        emp_headers = {"Authorization": f"Bearer {emp_token}"}
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        # 1. Employee sends block request
        req_res = client.post(
            f"/tasks/{task_id}/block-request",
            json={"reason": "Waiting on external API credentials"},
            headers=emp_headers,
        )
        assert req_res.status_code == 201, req_res.text
        req_id = req_res.json()["id"]
        assert req_res.json()["status"] == "pending"

        # 2. Admin approves block request -> task becomes blocked/paused
        dec_res = client.post(
            f"/tasks/block-requests/{req_id}/decision",
            json={"decision": "approve", "comment": "Approved pause"},
            headers=admin_headers,
        )
        assert dec_res.status_code == 200, dec_res.text
        assert dec_res.json()["status"] == "approved"

        task_res = client.get(f"/tasks/{task_id}", headers=emp_headers)
        assert task_res.status_code == 200
        t_data = task_res.json()
        assert t_data["status"] == "blocked"
        assert t_data["tag"] == "blocked"
        assert t_data["is_overdue"] is False  # paused tasks are not flagged overdue
        assert t_data["previous_status"] == "in progress"
        assert t_data["blocked_reason"] == "Waiting on external API credentials"

        # 3. Full pause: subtask complete, subtask update, activity create, task complete all return 409
        comp_st = client.put(f"/subtasks/{st_id}/complete", headers=emp_headers)
        assert comp_st.status_code == 409
        assert "TASK_BLOCKED" in comp_st.text

        upd_st = client.put(f"/subtasks/{st_id}", json={"title": "Edited"}, headers=admin_headers)
        assert upd_st.status_code == 409

        act_res = client.post(
            "/activities",
            json={
                "title": "Blocked work",
                "description": "Should fail",
                "date": "2026-12-14",
                "sub_task_id": st_id,
            },
            headers=emp_headers,
        )
        assert act_res.status_code == 409

        comp_task = client.put(f"/tasks/{task_id}/complete", headers=admin_headers)
        assert comp_task.status_code == 409

        # 4. Admin unblocks -> restores previous_status ("in progress") and unpauses
        unblock_res = client.post(f"/tasks/{task_id}/unblock", headers=admin_headers)
        assert unblock_res.status_code == 200, unblock_res.text
        assert unblock_res.json()["status"] == "in progress"
        assert unblock_res.json()["blocked_at"] is None

        # Activity creation & subtask completion work again after unblock
        act_after = client.post(
            "/activities",
            json={
                "title": "Unblocked work",
                "description": "Now allowed",
                "date": "2026-12-14",
                "sub_task_id": st_id,
            },
            headers=emp_headers,
        )
        assert act_after.status_code == 200, act_after.text

        # 5. Admin can also block directly before completion
        direct_block = client.post(
            f"/tasks/{task_id}/block",
            json={"reason": "Admin maintenance pause"},
            headers=admin_headers,
        )
        assert direct_block.status_code == 200, direct_block.text
        assert direct_block.json()["status"] == "blocked"
        assert direct_block.json()["blocked_reason"] == "Admin maintenance pause"

        # 6. Employee requests unblock -> Admin approves -> task is unblocked
        unblock_req_res = client.post(
            f"/tasks/{task_id}/unblock-request",
            json={"reason": "Maintenance finished"},
            headers=emp_headers,
        )
        assert unblock_req_res.status_code == 201, unblock_req_res.text
        assert unblock_req_res.json()["request_type"] == "unblock"
        unblock_req_id = unblock_req_res.json()["id"]

        unblock_dec_res = client.post(
            f"/tasks/block-requests/{unblock_req_id}/decision",
            json={"decision": "approve", "comment": "Approved resume"},
            headers=admin_headers,
        )
        assert unblock_dec_res.status_code == 200, unblock_dec_res.text
        assert unblock_dec_res.json()["status"] == "approved"

        resumed_task = client.get(f"/tasks/{task_id}", headers=emp_headers)
        assert resumed_task.status_code == 200
        assert resumed_task.json()["status"] == "in progress"

        # Complete subtask (which completes task), then blocking completed task returns 409
        comp_st_after = client.put(f"/subtasks/{st_id}/complete", headers=emp_headers)
        assert comp_st_after.status_code == 200, comp_st_after.text

        block_completed = client.post(
            f"/tasks/{task_id}/block",
            json={"reason": "Too late"},
            headers=admin_headers,
        )
        assert block_completed.status_code == 409
    finally:
        app.dependency_overrides.clear()
