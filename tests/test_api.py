"""API 路由测试（TestClient，mock 数据库/存储依赖，不连外部服务）"""
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_retrieval_service, get_storage
from app.database import get_db
from app.main import app


def _override_get_db():
    yield MagicMock()


def _override_get_storage():
    return MagicMock()


def _override_get_retrieval_service():
    return MagicMock()


def _override_get_current_user():
    from app.models import User, UserRole

    return User(id=1, username="tester", password_hash="x", role=UserRole.USER, is_active=True)


@pytest.fixture
def client():
    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_storage] = _override_get_storage
    app.dependency_overrides[get_retrieval_service] = _override_get_retrieval_service
    app.dependency_overrides[get_current_user] = _override_get_current_user
    # 不使用 with 上下文：避免触发 startup 事件中的 init_db()（需要 PostgreSQL）
    test_client = TestClient(app)
    yield test_client
    app.dependency_overrides.clear()


def test_health_endpoint(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "version": "0.1.0"}


def test_openapi_docs(client):
    resp = client.get("/docs")
    assert resp.status_code == 200
    assert "swagger" in resp.text.lower() or "openapi" in resp.text.lower()


def test_upload_missing_file(client):
    resp = client.post(
        "/api/documents/upload",
        data={"title": "质量管理体系 要求", "standard_no": "ISO 9001"},
    )
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert any("file" in str(item.get("loc", "")) for item in detail)


def test_query_missing_question(client):
    resp = client.post("/api/query", json={})
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert any("question" in str(item) for item in detail)
