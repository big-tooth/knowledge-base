"""会话历史回传引用测试（mock 数据库）"""
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app


def test_history_returns_citations():
    db = MagicMock()
    conv = MagicMock()
    db.query().filter().first.return_value = conv
    msg = MagicMock()
    msg.role = "assistant"
    msg.content = "回答内容"
    msg.citations = [
        {
            "document_id": 2,
            "document_title": "GB 26640-2011",
            "standard_no": "GB 26640",
            "version": "2011",
            "clause_no": "4.3.2.1",
            "section": "阀体",
            "page_no": 17,
            "content": "片段",
            "score": 0.8,
        }
    ]
    db.query().filter().order_by().all.return_value = [msg]

    def _override_get_db():
        yield db

    app.dependency_overrides[get_db] = _override_get_db
    try:
        client = TestClient(app)
        resp = client.get("/api/conversations/1/messages")
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 200
    data = resp.json()
    assert data[0]["content"] == "回答内容"
    assert data[0]["citations"][0]["clause_no"] == "4.3.2.1"
