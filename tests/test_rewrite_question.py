"""多轮问题改写测试（mock LLM 调用）"""
from unittest.mock import MagicMock

from app.config import Settings
from app.services.llm import LLMService
from app.services.retrieval import RetrievalService
from unittest.mock import patch


HISTORY = [
    {"role": "user", "content": "阀体颈部的最小壁厚有什么要求？"},
    {"role": "assistant", "content": "根据条款 3.1.4……"},
]


def _service() -> LLMService:
    return LLMService(Settings(llm_api_base="http://llm.test", llm_api_key="k"))


def test_rewrite_uses_llm_output():
    svc = _service()
    svc.chat = MagicMock(return_value="阀体颈部最小壁厚的计算方法")
    assert svc.rewrite_question("它的计算方法呢？", HISTORY) == "阀体颈部最小壁厚的计算方法"


def test_rewrite_skips_without_history():
    svc = _service()
    svc.chat = MagicMock()
    assert svc.rewrite_question("独立问题", []) == "独立问题"
    svc.chat.assert_not_called()


def test_rewrite_falls_back_on_error():
    svc = _service()
    svc.chat = MagicMock(side_effect=RuntimeError("boom"))
    assert svc.rewrite_question("原问题", HISTORY) == "原问题"


def test_answer_question_uses_rewritten_query():
    svc = RetrievalService(MagicMock())
    svc.embedding_service = MagicMock()
    svc.embedding_service.embed_text.return_value = [0.1]
    svc.vector_store = MagicMock()
    svc.vector_store.search.return_value = []
    svc.llm_service = MagicMock()
    svc.llm_service.rewrite_question.return_value = "改写后的查询"
    svc.llm_service.chat_with_citations.return_value = {"answer": "答", "citations_used": []}

    result = svc.answer_question("它呢？", conversation_history=HISTORY)

    assert result["rewritten_query"] == "改写后的查询"
    svc.embedding_service.embed_text.assert_called_once_with("改写后的查询")


def test_query_route_passes_new_fields_to_response():
    """路由必须把改写查询与未核验引用透传给 QueryResponse（防回归）"""
    from fastapi.testclient import TestClient

    from app.api.deps import get_current_user, get_retrieval_service
    from app.database import get_db
    from app.main import app
    from app.models import User, UserRole

    db = MagicMock()
    conv = MagicMock()
    conv.id = 9
    db.query().filter().first.return_value = conv
    db.query().filter().order_by().all.return_value = []

    def _db():
        yield db

    def _user():
        return User(id=1, username="u", password_hash="x", role=UserRole.USER, is_active=True)

    service = MagicMock()
    service.answer_question.return_value = {
        "answer": "答",
        "citations": [],
        "confidence": 0.5,
        "is_low_confidence": False,
        "unverified_citations": ["虚构来源 2099, 条款 9.9"],
        "rewritten_query": "改写后的查询",
    }

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_current_user] = _user
    app.dependency_overrides[get_retrieval_service] = lambda: service
    try:
        client = TestClient(app)
        resp = client.post("/api/query", json={"question": "测试问题", "conversation_id": 9})
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    data = resp.json()
    assert data["rewritten_query"] == "改写后的查询"
    assert data["unverified_citations"] == ["虚构来源 2099, 条款 9.9"]
