"""管理端模型连接测试接口测试（mock 模型服务，不连外部服务）"""
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_config_store
from app.main import app
from app.models import User, UserRole
from app.services.auth import require_admin
from app.services.config_store import ConfigStore


def _override_get_db():
    yield MagicMock()


def _admin_user() -> User:
    return User(id=1, username="admin", password_hash="x", role=UserRole.ADMIN, is_active=True)


def _stub_store() -> ConfigStore:
    """基于 mock 会话的真实 ConfigStore（无 DB 配置行，回落 env 默认值）"""
    db = MagicMock()
    db.query().all.return_value = []
    return ConfigStore(db)


@pytest.fixture
def client():
    from app.database import get_db

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_config_store] = _stub_store
    app.dependency_overrides[require_admin] = _admin_user
    test_client = TestClient(app)
    yield test_client
    app.dependency_overrides.clear()


def test_test_connection_llm_success(client):
    result = {
        "success": True,
        "message": "LLM 连接成功（模型 gpt-4o-mini，耗时 120 ms）",
        "latency_ms": 120,
        "detail": {"model": "gpt-4o-mini", "reply": "OK"},
    }
    with patch("app.services.llm.LLMService.test_connection", return_value=result):
        resp = client.post("/api/admin/config/test-connection", json={"provider": "llm"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["provider"] == "llm"
    assert data["success"] is True
    assert "连接成功" in data["message"]
    assert data["latency_ms"] == 120


def test_test_connection_embedding_failure(client):
    result = {
        "success": False,
        "message": "Embedding 连接测试未通过：Invalid API key",
        "latency_ms": 30,
        "detail": {"model": "text-embedding-3-small", "error": "Invalid API key"},
    }
    with patch("app.services.embedding.EmbeddingService.test_connection", return_value=result):
        resp = client.post(
            "/api/admin/config/test-connection", json={"provider": "embedding"}
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is False
    assert "未通过" in data["message"]


def test_test_connection_invalid_provider(client):
    resp = client.post("/api/admin/config/test-connection", json={"provider": "parser"})
    assert resp.status_code == 422


def test_test_connection_mineru_success(client):
    result = {
        "success": True,
        "message": "MinerU API 连接成功（http://mineru.test，耗时 80 ms）",
        "latency_ms": 80,
        "detail": {"api_base": "http://mineru.test"},
    }
    with patch("app.services.mineru_api.MinerUApiService.test_connection", return_value=result):
        resp = client.post("/api/admin/config/test-connection", json={"provider": "mineru"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["provider"] == "mineru"
    assert data["success"] is True


def test_test_connection_requires_admin():
    """未带 token 时不允许测试连接"""
    from app.database import get_db

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_config_store] = _stub_store
    try:
        test_client = TestClient(app)
        resp = test_client.post(
            "/api/admin/config/test-connection", json={"provider": "llm"}
        )
    finally:
        app.dependency_overrides.clear()
    assert resp.status_code == 401


def test_test_connection_passes_overrides(client):
    """表单未保存的覆盖值应传入服务的 Settings（保存前即可验证）"""
    with patch("app.services.llm.LLMService") as mock_service:
        mock_service.return_value.test_connection.return_value = {
            "success": True,
            "message": "LLM 连接成功",
            "latency_ms": 10,
            "detail": {},
        }
        resp = client.post(
            "/api/admin/config/test-connection",
            json={
                "provider": "llm",
                "values": {"llm_model": "my-local-model", "llm_api_key": "sk-test"},
            },
        )
    assert resp.status_code == 200
    settings_arg = mock_service.call_args.kwargs["settings"]
    assert settings_arg.llm_model == "my-local-model"
    assert settings_arg.llm_api_key == "sk-test"


def test_test_connection_invalid_override_value(client):
    """覆盖值类型非法时返回 422 而不是测试失败"""
    resp = client.post(
        "/api/admin/config/test-connection",
        json={"provider": "embedding", "values": {"embedding_dim": "not-a-number"}},
    )
    assert resp.status_code == 422
    assert "embedding_dim" in str(resp.json()["detail"])
