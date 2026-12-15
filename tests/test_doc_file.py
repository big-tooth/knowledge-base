"""文档预览/下载接口测试（mock 存储与鉴权）"""
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_storage
from app.database import get_db
from app.main import app
from app.models import User, UserRole
from app.services.permissions import can_access


def _override_get_db():
    db = MagicMock()
    doc = MagicMock()
    doc.file_name = "GB 26640-2011.pdf"
    doc.file_path = "documents/2026/fake.pdf"
    db.query().filter().first.return_value = doc
    yield db


def _admin_user() -> User:
    return User(id=1, username="admin", password_hash="x", role=UserRole.ADMIN, is_active=True)


def _fake_storage():
    storage = MagicMock()
    storage.download_file.return_value = b"%PDF-1.4 fake"
    return storage


def _client():
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_current_user] = _admin_user
    app.dependency_overrides[get_storage] = _fake_storage
    client = TestClient(app)
    return client


def test_preview_inline():
    """默认 inline 预览，返回原始字节"""
    client = _client()
    try:
        resp = client.get("/api/documents/1/file")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    assert resp.content == b"%PDF-1.4 fake"
    assert resp.headers["content-disposition"].startswith("inline")


def test_preview_download_mode():
    """download=1 走附件下载"""
    client = _client()
    try:
        resp = client.get("/api/documents/1/file?download=1")
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    assert resp.headers["content-disposition"].startswith("attachment")


def test_permission_gate_blocks_unauthorized():
    """带标签文档对无标签用户不可见"""
    user = User(id=2, username="u", password_hash="x", role=UserRole.USER, is_active=True)
    user.permission_tags = []
    assert can_access(user, ["secret"]) is False
    assert can_access(user, []) is True
