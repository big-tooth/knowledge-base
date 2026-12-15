"""RAG 检索服务：向量召回、混合重排与引用式问答"""
import logging
import re

from sqlalchemy.orm import Session

from app.config import Settings
from app.services.embedding import EmbeddingService
from app.services.llm import LLMService
from app.services.vector_store import VectorStore

logger = logging.getLogger(__name__)

_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_WORD = re.compile(r"[A-Za-z0-9][A-Za-z0-9\-\.]*")

_VECTOR_WEIGHT = 0.7
_KEYWORD_WEIGHT = 0.3
_LOW_CONFIDENCE_THRESHOLD = 0.3
_CITATION_CONTENT_LIMIT = 200
_CLAUSE_TOKEN_RE = re.compile(r"\d+(?:\.\d+)+")


def _extract_keywords(text: str) -> set[str]:
    """提取检索关键词：中文按二元词切分，英文/数字按词切分并小写化。"""
    keywords: set[str] = set()
    for run in _CJK_RUN.findall(text):
        if len(run) == 1:
            keywords.add(run)
        else:
            keywords.update(run[i : i + 2] for i in range(len(run) - 1))
    keywords.update(word.lower() for word in _WORD.findall(text))
    return keywords


class RetrievalService:
    """RAG 检索服务：混合检索（向量 + 关键词重排）与引用式问答。"""

    def __init__(self, db_session: Session, settings: Settings | None = None) -> None:
        self.db_session = db_session
        self._settings = settings
        self.embedding_service = EmbeddingService(settings=settings)
        self.vector_store = VectorStore(db_session, settings=settings)
        self.llm_service = LLMService(settings=settings)

    def retrieve(
        self,
        question: str,
        top_k: int = 10,
        standard_filter: str | None = None,
        document_ids: list[int] | None = None,
        **search_filters,
    ) -> list[dict]:
        """检索与问题最相关的条款块。

        返回向量检索结果列表，按综合得分（向量相似度 * 0.7 +
        关键词重叠率 * 0.3）降序排序，综合得分写入 rerank_score 字段。
        """
        query_embedding = self.embedding_service.embed_text(question)
        # 精排候选池：按 rerank_top_k 扩大召回供精排挑选，最终仍返回 top_k
        pool = max(top_k, int(getattr(self._settings, "rerank_top_k", 0) or 0))
        results = self.vector_store.search(
            query_embedding=query_embedding,
            top_k=pool,
            standard_filter=standard_filter,
            document_ids=document_ids,
            **search_filters,
        )
        vector_weight = float(getattr(self._settings, "vector_weight", _VECTOR_WEIGHT) or _VECTOR_WEIGHT)
        keyword_weight = float(getattr(self._settings, "keyword_weight", _KEYWORD_WEIGHT) or _KEYWORD_WEIGHT)
        for item in results:
            vector_score = float(item.get("score", 0.0))
            overlap = self._keyword_overlap_rate(
                question, item.get("content") or ""
            )
            item["rerank_score"] = vector_score * vector_weight + overlap * keyword_weight
        results.sort(key=lambda item: item["rerank_score"], reverse=True)

        # API 精排（BGE-Rerank 等）；未配置或失败时保持权重排序兜底
        reranked = self._try_rerank(question, results)
        if reranked is not None:
            results = reranked
        return results[:top_k]

    def _try_rerank(self, question: str, results: list[dict]) -> list[dict] | None:
        """调用 Rerank API 精排；不可用/失败返回 None（兜底权重排序）"""
        try:
            from app.services.rerank import RerankService

            reranker = RerankService(settings=self._settings)
            if not reranker.enabled or not results:
                return None
            documents = [item.get("content") or "" for item in results]
            order = reranker.rerank(question, documents, top_n=len(results))
            reranked = []
            for index, score in order:
                if 0 <= index < len(results):
                    item = dict(results[index])
                    item["rerank_score"] = score
                    reranked.append(item)
            return reranked or None
        except Exception as exc:
            logger.warning("Rerank API 精排失败，使用权重兜底: %s", exc)
            return None

    def answer_question(
        self,
        question: str,
        conversation_history: list[dict] | None = None,
        top_k: int = 5,
        standard_filter: str | None = None,
        document_ids: list[int] | None = None,
        search_filters: dict | None = None,
    ) -> dict:
        """端到端问答：检索相关条款 -> LLM 生成引用式答案 -> 组装引用与置信度。

        返回: {"answer": str, "citations": list[dict],
        "confidence": float, "is_low_confidence": bool}
        """
        # 多轮上下文问题改写（#7）：用独立完整查询做检索，原问题仍用于回答
        query_text = question
        if conversation_history:
            rewritten = self.llm_service.rewrite_question(question, conversation_history)
            if rewritten and rewritten.strip() and rewritten.strip() != question:
                query_text = rewritten.strip()

        chunks = self.retrieve(
            query_text, top_k=top_k, standard_filter=standard_filter,
            document_ids=document_ids,
            **(search_filters or {}),
        )
        llm_result = self.llm_service.chat_with_citations(
            question=question,
            context_chunks=chunks,
            conversation_history=conversation_history,
        )

        citations = [self._to_citation(item) for item in chunks]

        # 引用核验（#6）：回答中标注的来源必须能在检索结果中找到对应条款
        unverified = verify_cited_sources(llm_result.get("citations_used") or [], chunks)

        scores = [float(item.get("score", 0.0)) for item in chunks]
        confidence = sum(scores) / len(scores) if scores else 0.0
        confidence = max(0.0, min(1.0, confidence))

        return {
            "answer": llm_result["answer"],
            "citations": citations,
            "confidence": confidence,
            "is_low_confidence": confidence < _LOW_CONFIDENCE_THRESHOLD,
            "unverified_citations": unverified,
            "rewritten_query": query_text if query_text != question else None,
        }

    @staticmethod
    def _keyword_overlap_rate(question: str, content: str) -> float:
        """关键词重叠率 = 问题关键词在内容中命中的比例 (0-1)。"""
        question_keywords = _extract_keywords(question)
        if not question_keywords:
            return 0.0
        content_keywords = _extract_keywords(content)
        if not content_keywords:
            return 0.0
        return len(question_keywords & content_keywords) / len(question_keywords)

    @staticmethod
    def _to_citation(item: dict) -> dict:
        """将检索结果转换为引用条目（content 截取前 200 字）。"""
        content = item.get("content") or ""
        return {
            "document_id": item.get("document_id"),
            "document_title": item.get("document_title", ""),
            "standard_no": item.get("standard_no", ""),
            "version": item.get("version", ""),
            "clause_no": item.get("clause_no"),
            "section": item.get("section"),
            "page_no": item.get("page_no"),
            "content": content[:_CITATION_CONTENT_LIMIT],
            "score": float(item.get("score", 0.0)),
        }


def verify_cited_sources(citations_used: list[str], chunks: list[dict]) -> list[str]:
    """核验回答中标注的来源是否真实存在于检索结果。

    匹配规则：引用文本需包含某检索块的 standard_no；若引用带条款号，
    还需与该块 clause_no 一致。返回无法核验的引用文本列表。
    """
    unverified: list[str] = []
    for cite in citations_used:
        cite_text = str(cite or "").strip()
        if not cite_text:
            continue
        cited_clauses = set(_CLAUSE_TOKEN_RE.findall(cite_text))
        ok = False
        for item in chunks:
            std = str(item.get("standard_no") or "").strip()
            clause = str(item.get("clause_no") or "").strip()
            content = str(item.get("content") or "")
            if std and std not in cite_text:
                continue
            if cited_clauses:
                if clause and clause in cited_clauses:
                    ok = True
                    break
                # 回退：条款号在检索内容中被提及时视为有据（防止过度告警）
                if any(token in content for token in cited_clauses):
                    ok = True
                    break
                continue
            if std:
                ok = True
                break
        if not ok:
            unverified.append(cite_text)
    return unverified
