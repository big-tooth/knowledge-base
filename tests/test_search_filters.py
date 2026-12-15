"""高级检索过滤测试"""
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.services.vector_store import _clause_in_range


def test_clause_in_range():
    assert _clause_in_range("3.1", "3.1-3.4") is True
    assert _clause_in_range("3.1.2", "3.1-3.4") is True
    assert _clause_in_range("3.4.9", "3.1-3.4") is True
    assert _clause_in_range("3.5", "3.1-3.4") is False
    assert _clause_in_range("2.9", "3.1-3.4") is False
    assert _clause_in_range(None, "3.1-3.4") is False
    assert _clause_in_range("4.2", "3-") is True
    assert _clause_in_range("2.2", "-3") is True


def test_retrieve_passes_search_filters():
    from app.services.retrieval import RetrievalService

    svc = RetrievalService(MagicMock())
    svc.embedding_service = MagicMock()
    svc.embedding_service.embed_text.return_value = [0.1]
    svc.vector_store = MagicMock()
    svc.vector_store.search.return_value = []
    svc.llm_service = MagicMock()
    svc.llm_service.rewrite_question.return_value = "q"
    svc.llm_service.chat_with_citations.return_value = {"answer": "a", "citations_used": []}

    svc.answer_question(
        "问题",
        search_filters={"clause_no": "3.1", "current_only": True},
    )

    kwargs = svc.vector_store.search.call_args.kwargs
    assert kwargs["clause_no"] == "3.1"
    assert kwargs["current_only"] is True
