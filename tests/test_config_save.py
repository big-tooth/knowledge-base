"""配置保存接口回归测试（防审计埋点缺参回归）"""
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.api.deps import get_config_store
from app.database import get_db
from app.main import app
from app.models import User, UserRole
from app.services.auth import require_admin


def _setup():
    db = MagicMock()
    store = MagicMock()
    store.get_all.return_value = []

    def _db():
        yield db

    def _store():
        return store

    def _admin():
        return User(id=1, username="admin", password_hash="x", role=UserRole.ADMIN, is_active=True)

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_config_store] = _store
    app.dependency_overrides[require_admin] = _admin
    return store


def test_update_config_batch_ok():
    store = _setup()
    try:
        client = TestClient(app)
        resp = client.put("/api/admin/config", json={"items": {"llm_model": "gpt-4o"}})
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    assert resp.json() == {"updated": 1}
    store.set_batch.assert_called_once()


def test_update_config_single_ok():
    store = _setup()
    store.get_all.return_value = [
        {"key": "llm_model", "value": "x", "category": "llm", "description": "", "is_secret": False}
    ]
    try:
        client = TestClient(app)
        resp = client.put("/api/admin/config/llm_model", json={"value": "gpt-4o"})
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 200
    store.set.assert_called_once()
