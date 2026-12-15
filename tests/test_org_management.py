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
