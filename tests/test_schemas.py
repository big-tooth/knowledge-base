"""Pydantic Schema 单元测试"""
from datetime import datetime
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas import Citation, DocumentOut, QueryRequest, QueryResponse


def test_citation_schema():
    citation = Citation.model_validate(
        {
            "document_id": 1,
            "document_title": "质量管理体系 要求",
            "standard_no": "ISO 9001",
            "version": "2015",
            "content": "组织应确定质量管理体系所需的过程。",
        }
    )
    assert citation.clause_no is None
    assert citation.section is None
    assert citation.page_no is None
    assert citation.score == 0.0

    full = Citation.model_validate(
        {
            "document_id": 2,
            "document_title": "质量管理体系 要求",
            "standard_no": "ISO 9001",
            "version": "2015",
            "clause_no": "4.1",
            "section": "理解组织及其环境",
            "page_no": 12,
            "content": (
                "组织应确定与其宗旨和战略方向相关并影响其实现质量管理体系"
                "预期结果能力的外部和内部因素。"
            ),
            "score": 0.87,
        }
    )
    assert full.clause_no == "4.1"
    assert full.page_no == 12
    assert full.score == 0.87

    # 缺少必填字段 content
    with pytest.raises(ValidationError):
        Citation.model_validate(
            {
                "document_id": 1,
                "document_title": "t",
                "standard_no": "ISO 9001",
                "version": "2015",
            }
        )


def test_query_request():
    req = QueryRequest.model_validate({"question": "什么是质量方针?"})
    assert req.user_id == "anonymous"
    assert req.top_k == 5
    assert req.conversation_id is None
    assert req.standard_filter is None

    custom = QueryRequest.model_validate(
        {"question": "q", "conversation_id": 7, "user_id": "u1", "top_k": 10}
    )
    assert custom.conversation_id == 7
    assert custom.user_id == "u1"
    assert custom.top_k == 10

    # question 必填
    with pytest.raises(ValidationError):
        QueryRequest.model_validate({})

    # top_k 边界: ge=1, le=20
    with pytest.raises(ValidationError):
        QueryRequest.model_validate({"question": "q", "top_k": 0})
    with pytest.raises(ValidationError):
        QueryRequest.model_validate({"question": "q", "top_k": 21})


def test_query_response():
    resp = QueryResponse.model_validate(
        {"answer": "这是回答", "conversation_id": 1}
    )
    assert resp.citations == []
    assert resp.confidence == 0.0
    assert resp.is_low_confidence is False

    citation = Citation.model_validate(
        {
            "document_id": 1,
            "document_title": "t",
            "standard_no": "ISO 9001",
            "version": "2015",
            "content": "片段",
        }
    )
    with_citations = QueryResponse.model_validate(
        {
            "answer": "带引用的回答",
            "citations": [citation.model_dump()],
            "conversation_id": 2,
            "confidence": 0.9,
            "is_low_confidence": True,
        }
    )
    assert len(with_citations.citations) == 1
    assert with_citations.confidence == 0.9
    assert with_citations.is_low_confidence is True

    # answer / conversation_id 必填
    with pytest.raises(ValidationError):
        QueryResponse.model_validate({"conversation_id": 1})
    with pytest.raises(ValidationError):
        QueryResponse.model_validate({"answer": "a"})


def test_document_out():
    now = datetime(2025, 1, 1, 12, 0, 0)
    doc = DocumentOut.model_validate(
        {
            "id": 1,
            "title": "质量管理体系 要求",
            "standard_no": "ISO 9001",
            "version": "2015",
            "publish_date": "2015-09",
            "file_name": "iso9001_2015.pdf",
            "status": "uploaded",
            "created_at": now,
            "updated_at": now,
        }
    )
    assert doc.parse_error is None

    # from_attributes: 从 ORM 风格对象校验
    source = SimpleNamespace(
        id=2,
        title="环境管理体系 要求",
        standard_no="ISO 14001",
        version="2015",
        publish_date="2015-09",
        file_name="iso14001_2015.pdf",
        status="parsed",
        parse_error=None,
        created_at=now,
        updated_at=now,
    )
    out = DocumentOut.model_validate(source)
    assert out.id == 2
    assert out.status == "parsed"

    # 必填字段缺失
    with pytest.raises(ValidationError):
        DocumentOut.model_validate({"id": 1, "title": "t"})
