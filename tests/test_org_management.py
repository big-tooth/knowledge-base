"""部门与用户管理接口测试（mock 数据库）"""
from types import SimpleNamespace
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.api.deps import get_db
from app.main import app
from app.models import User, UserRole
from app.services.auth import require_admin


def _admin():
    return User(id=1, username="admin", password_hash="x", role=UserRole.ADMIN, is_active=True)


def _client_with_db(db):
    def _db():
        yield db

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[require_admin] = _admin
    return TestClient(app)


def test_create_department_validation():
    db = MagicMock()
    client = _client_with_db(db)
    try:
        resp = client.post("/api/admin/departments", json={"name": ""})
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 422


def test_create_department_duplicate_code():
    db = MagicMock()
    db.query().filter().first.return_value = MagicMock()  # code 已存在
    client = _client_with_db(db)
    try:
        resp = client.post("/api/admin/departments", json={"name": "质量部", "code": "QA"})
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 409


def test_update_department_rejects_self_parent():
    db = MagicMock()
    dept = MagicMock()
    dept.id = 5
    db.query().filter().first.return_value = dept
    client = _client_with_db(db)
    try:
        resp = client.put("/api/admin/departments/5", json={"parent_id": 5})
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 422


def test_delete_department_blocked_with_members():
    db = MagicMock()
    db.query().filter().first.return_value = MagicMock()
    db.query().filter().count.return_value = 3
    client = _client_with_db(db)
    try:
        resp = client.delete("/api/admin/departments/5")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 409


def test_create_user_validation():
    db = MagicMock()
    client = _client_with_db(db)
    try:
        resp = client.post(
            "/api/admin/users",
            json={"username": "x", "password": "123"},
        )
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 422


def test_change_password_wrong_old():
    from app.services.auth import auth_server as _auth

    db = MagicMock()
    user = User(
        id=7, username="u7", password_hash=_auth.hash_password("OldPass99"),
        role=UserRole.USER, is_active=True,
    )

    def _db():
        yield db

    def _user():
        return user

    from app.api.deps import get_current_user

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = _user
    client = TestClient(app)
    try:
        resp = client.post(
            "/api/auth/change-password",
            json={"old_password": "wrong", "new_password": "NewPass1"},
        )
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 400


def test_list_conversations_requires_auth_user_scope():
    from app.api.deps import get_current_user
    from app.models import Conversation

    db = MagicMock()
    user = User(id=7, username="u7", password_hash="x", role=UserRole.USER, is_active=True)
    conv = MagicMock()
    conv.id = 1
    conv.title = "测试对话"
    conv.user_id = "7"
    conv.created_at = None
    conv.updated_at = None

    def _db():
        yield db

    def _user():
        return user

    db.query(Conversation).filter().order_by().limit().all.return_value = [conv]
    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = _user
    client = TestClient(app)
    try:
        resp = client.get("/api/conversations")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    assert resp.json()[0]["title"] == "测试对话"


def test_dashboard_structure():
    db = MagicMock()
    m = db.query.return_value
    m.count.return_value = 3
    m.all.return_value = []
    m.group_by.return_value.all.return_value = []
    m.filter.return_value.count.return_value = 3
    m.filter.return_value.distinct.return_value.all.return_value = []
    m.filter.return_value.group_by.return_value.all.return_value = []
    m.filter.return_value.order_by.return_value.limit.return_value.all.return_value = []
    m.filter.return_value.group_by.return_value.order_by.return_value.limit.return_value.all.return_value = []
    client = _client_with_db(db)
    try:
        resp = client.get("/api/admin/dashboard")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) >= {"documents", "questions", "pending", "users", "top_questions", "recent_questions"}


def test_bad_case_flow_validation():
    from app.api.deps import get_current_user

    db = MagicMock()
    user = User(id=7, username="u7", password_hash="x", role=UserRole.USER, is_active=True)

    def _db():
        yield db

    def _user():
        return user

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = _user
    client = TestClient(app)
    try:
        resp = client.post("/api/bad-cases", json={"question": ""})
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 422


def test_bad_case_status_validation():
    from app.models import BadCase

    db = MagicMock()
    case = MagicMock()
    case.id = 3
    db.query(BadCase).filter().first.return_value = case
    client = _client_with_db(db)
    try:
        resp = client.put("/api/admin/bad-cases/3", json={"status": "unknown"})
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 422


def test_reset_password_too_short():
    db = MagicMock()
    client = _client_with_db(db)
    try:
        resp = client.post(
            "/api/admin/users/9/reset-password", json={"password": "123"}
        )
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 422
