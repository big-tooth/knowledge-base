"""Rerank API 客户端与精排接入测试"""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx

from app.config import Settings
from app.services.rerank import RerankService


def _settings(**kw):
    base = dict(
        rerank_api_base="http://rerank.test",
        rerank_api_key="k",
        rerank_model="bge-reranker-v2-m3",
    )
    base.update(kw)
    return Settings(**base)


def _service(handler, **kw) -> RerankService:
    return RerankService(settings=_settings(**kw), transport=httpx.MockTransport(handler))


def test_rerank_cohere_style_response():
    def handler(request):
        return httpx.Response(
            200,
            json={"results": [
                {"index": 1, "relevance_score": 0.92},
                {"index": 0, "relevance_score": 0.31},
            ]},
        )

    order = _service(handler).rerank("q", ["a", "b"])
    assert order == [(1, 0.92), (0, 0.31)]


def test_rerank_tei_style_response():
    def handler(request):
        return httpx.Response(200, json=[{"index": 0, "score": 0.8}])

    assert _service(handler).rerank("q", ["a"]) == [(0, 0.8)]


def test_rerank_disabled_without_base():
    svc = RerankService(settings=_settings(rerank_api_base=""))
    assert svc.enabled is False


def test_test_connection_unconfigured():
    result = RerankService(settings=_settings(rerank_api_base="")).test_connection()
    assert result["success"] is False
    assert "未配置" in result["message"]


def test_retrieval_falls_back_on_rerank_error():
    from app.services.retrieval import RetrievalService

    svc = RetrievalService(MagicMock(), settings=_settings())
    svc.embedding_service = MagicMock()
    svc.embedding_service.embed_text.return_value = [0.1]
    svc.vector_store = MagicMock()
    svc.vector_store.search.return_value = [
        {"content": "a", "score": 0.5},
        {"content": "b", "score": 0.9},
    ]

    with patch("app.services.rerank.RerankService.rerank", side_effect=RuntimeError("down")):
        results = svc.retrieve("q", top_k=2)

    # 兜底：权重排序（0.9 在前）
    assert results[0]["score"] == 0.9


def test_retrieval_uses_rerank_order():
    from app.services.retrieval import RetrievalService

    svc = RetrievalService(MagicMock(), settings=_settings())
    svc.embedding_service = MagicMock()
    svc.embedding_service.embed_text.return_value = [0.1]
    svc.vector_store = MagicMock()
    svc.vector_store.search.return_value = [
        {"content": "a", "score": 0.5},
        {"content": "b", "score": 0.9},
    ]

    with patch(
        "app.services.rerank.RerankService.rerank",
        return_value=[(1, 0.99), (0, 0.1)],
    ):
        results = svc.retrieve("q", top_k=2)

    assert results[0]["content"] == "a"
    assert results[0]["rerank_score"] == 0.99


def test_retrieval_uses_configured_weights_and_pool():
    from app.services.retrieval import RetrievalService

    settings = Settings(
        rerank_api_base="", vector_weight=1.0, keyword_weight=0.0, rerank_top_k=10
    )
    svc = RetrievalService(MagicMock(), settings=settings)
    svc.embedding_service = MagicMock()
    svc.embedding_service.embed_text.return_value = [0.1]
    svc.vector_store = MagicMock()
    svc.vector_store.search.return_value = [
        {"content": "a", "score": 0.5},
        {"content": "b", "score": 0.9},
    ]

    results = svc.retrieve("完全不同内容", top_k=2)

    # 候选池取 rerank_top_k=10
    assert svc.vector_store.search.call_args.kwargs["top_k"] == 10
    # 纯向量权重排序（关键词权重 0）
    assert results[0]["content"] == "b"
