"""向量存储服务 — 文本块向量写入与相似度检索

按 DATABASE_URL 自动选择后端:
- PostgreSQL: pgvector 扩展, SQL 层 `<=>` cosine 距离检索
- MySQL 等其他后端: 向量存 JSON 字段, 检索时全量加载并用 numpy 计算余弦相似度
  （万级文本块内性能可用, 规模更大建议改用 PostgreSQL+pgvector 或专用向量库）
"""
import logging

from sqlalchemy import Engine, ForeignKey, Integer, select, text
from sqlalchemy.orm import Mapped, Session, mapped_column

from app import models  # noqa: F401 确保全部模型注册到 Base.metadata
from app.config import get_settings
from app.database import Base
from app.models.chunk import Chunk
from app.models.document import Document

logger = logging.getLogger(__name__)
settings = get_settings()

USE_PGVECTOR = settings.use_pgvector

if USE_PGVECTOR:
    from pgvector.sqlalchemy import Vector

    EmbeddingColumn = Vector(settings.embedding_dim)
else:
    from sqlalchemy import JSON

    EmbeddingColumn = JSON

_tables_ready_dim: int | None = None


class ChunkVector(Base):
    """文本块向量表 (chunk_id 与 chunks 表一对一)"""

    __tablename__ = "chunk_vectors"

    chunk_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("chunks.id", ondelete="CASCADE"), primary_key=True
    )
    # PG: vector(1536) 类型; 其他后端: JSON 存 float 列表
    embedding: Mapped[list[float]] = mapped_column(EmbeddingColumn)
    document_id: Mapped[int] = mapped_column(Integer, index=True)


def _ensure_tables(db: Session, expected_dim: int | None = None) -> None:
    """确保 pgvector 扩展 (仅 PG)、全部表存在且向量列维度与配置一致

    expected_dim 为生效配置的 embedding_dim；进程内首次调用（或维度变化）时执行。
    """
    global _tables_ready_dim
    if _tables_ready_dim == expected_dim:
        return
    bind = db.get_bind()
    engine = bind if isinstance(bind, Engine) else bind.engine
    if USE_PGVECTOR:
        try:
            with engine.connect() as conn:
                conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                conn.commit()
        except Exception as exc:  # 扩展可能已存在, 或当前用户无权限
            logger.warning("启用 pgvector 扩展失败(可能已存在或权限不足): %s", exc)
    Base.metadata.create_all(bind=engine)
    if USE_PGVECTOR and expected_dim:
        _sync_vector_dimension(engine, int(expected_dim))
    _tables_ready_dim = expected_dim


def _current_vector_dim(engine) -> int | None:
    """查询 chunk_vectors.embedding 的当前向量维度（pg_attribute typmod），无约束返回 None"""
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT a.atttypmod AS dim FROM pg_attribute a "
                "JOIN pg_class c ON c.oid = a.attrelid "
                "WHERE c.relname = 'chunk_vectors' AND a.attname = 'embedding' "
                "AND NOT a.attisdropped"
            )
        ).first()
    if row is None:
        return None
    dim = int(row[0])
    return dim if dim > 0 else None


def _sync_vector_dimension(engine, expected_dim: int) -> None:
    """使 chunk_vectors.embedding 列维度与生效配置一致（仅 PG）。

    维度变化意味着旧向量与新模型不兼容：清空旧向量、把有文本块但失去向量的
    文档标记为 needs_review（提示重传重建），然后重建列定义。
    """
    current = _current_vector_dim(engine)
    if current is None or current == expected_dim:
        return
    logger.warning(
        "向量维度变更: %s -> %s，旧向量与新模型不兼容，清空后重建列定义；"
        "受影响文档标记为 needs_review，需删除后重新上传以重建向量",
        current,
        expected_dim,
    )
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM chunk_vectors"))
        conn.execute(
            text(
                "UPDATE documents SET status = 'NEEDS_REVIEW', "
                "parse_error = '向量维度已变更，需删除文档后重新上传以重建向量' "
                "WHERE id IN (SELECT DISTINCT document_id FROM chunks)"
            )
        )
        conn.execute(
            text(
                f"ALTER TABLE chunk_vectors ALTER COLUMN embedding "
                f"TYPE vector({int(expected_dim)})"
            )
        )


def _rank_by_cosine(
    rows: list[dict], query_embedding: list[float], top_k: int
) -> list[dict]:
    """应用层余弦相似度检索: rows 中的 embedding 字段被就地替换为 score"""
    import numpy as np

    if not rows:
        return []
    matrix = np.asarray([row.pop("embedding") for row in rows], dtype="float32")
    query = np.asarray(query_embedding, dtype="float32")
    # cosine = dot / (|a|*|b|), 零向量分母置 1 避免除零
    denom = np.linalg.norm(matrix, axis=1) * float(np.linalg.norm(query))
    denom[denom == 0] = 1e-12
    scores = matrix @ query / denom

    order = np.argsort(-scores)[:top_k]
    results: list[dict] = []
    for i in order:
        item = rows[int(i)]
        item["score"] = float(scores[int(i)])
        results.append(item)
    return results


class VectorStore:
    """文本块向量的写入与 cosine 相似度检索"""

    def __init__(self, db_session: Session, settings=None):
        self.db = db_session
        self.embedding_dim = int((settings or get_settings()).embedding_dim)

    def store_chunks(
        self,
        document_id: int,
        chunks: list[dict],
        embeddings: list[list[float]],
    ) -> None:
        """将文本块 + 向量写入数据库 (首次调用自动建表)

        chunks 元素必须包含 content, 可选 clause_no / section / page_no /
        token_count / chunk_index / metadata, 与 embeddings 一一对应。
        """
        if len(chunks) != len(embeddings):
            raise ValueError(
                f"文本块数量({len(chunks)})与向量数量({len(embeddings)})不一致"
            )
        _ensure_tables(self.db, self.embedding_dim)
        try:
            for chunk_data, embedding in zip(chunks, embeddings):
                chunk = Chunk(
                    document_id=document_id,
                    content=chunk_data["content"],
                    clause_no=chunk_data.get("clause_no"),
                    section=chunk_data.get("section"),
                    page_no=chunk_data.get("page_no"),
                    token_count=chunk_data.get("token_count", 0),
                    chunk_index=chunk_data.get("chunk_index", 0),
                    metadata_=chunk_data.get("metadata_") or chunk_data.get("metadata"),
                )
                self.db.add(chunk)
                self.db.flush()  # 取得 chunk.id 供向量表外键使用
                self.db.add(
                    ChunkVector(
                        chunk_id=chunk.id,
                        document_id=document_id,
                        embedding=embedding,
                    )
                )
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

    def search(
        self,
        query_embedding: list[float],
        top_k: int,
        standard_filter: str | None = None,
        document_ids: list[int] | None = None,
    ) -> list[dict]:
        """cosine 相似度检索, 返回元数据字典列表

        返回字段: chunk_id, document_id, content, clause_no, section,
        page_no, score, document_title, standard_no, version
        """
        _ensure_tables(self.db, self.embedding_dim)
        if USE_PGVECTOR:
            return self._search_pgvector(query_embedding, top_k, standard_filter, document_ids)
        return self._search_app_side(query_embedding, top_k, standard_filter, document_ids)

    def _search_pgvector(
        self,
        query_embedding: list[float],
        top_k: int,
        standard_filter: str | None = None,
        document_ids: list[int] | None = None,
    ) -> list[dict]:
        """PG: 按 `<=>` cosine 距离升序, 数据库层完成排序截断"""
        distance = ChunkVector.embedding.cosine_distance(query_embedding)
        stmt = (
            select(
                ChunkVector.chunk_id,
                ChunkVector.document_id,
                Chunk.content,
                Chunk.clause_no,
                Chunk.section,
                Chunk.page_no,
                distance.label("distance"),
                Document.title.label("document_title"),
                Document.standard_no,
                Document.version,
            )
            .join(Chunk, Chunk.id == ChunkVector.chunk_id)
            .join(Document, Document.id == Chunk.document_id)
        )
        if standard_filter is not None:
            stmt = stmt.where(Document.standard_no == standard_filter)
        if document_ids is not None:
            stmt = stmt.where(Document.id.in_(document_ids))
        stmt = stmt.order_by(distance).limit(top_k)

        results: list[dict] = []
        for row in self.db.execute(stmt).mappings().all():
            item = dict(row)
            # cosine 距离 [0, 2] → 相似度得分, 距离越小得分越高
            item["score"] = 1.0 - float(item.pop("distance"))
            results.append(item)
        return results

    def _search_app_side(
        self,
        query_embedding: list[float],
        top_k: int,
        standard_filter: str | None = None,
        document_ids: list[int] | None = None,
    ) -> list[dict]:
        """非 PG 后端: SQL 过滤后全量取回向量, 应用层计算余弦相似度并截断 top_k"""
        stmt = (
            select(
                ChunkVector.chunk_id,
                ChunkVector.document_id,
                ChunkVector.embedding,
                Chunk.content,
                Chunk.clause_no,
                Chunk.section,
                Chunk.page_no,
                Document.title.label("document_title"),
                Document.standard_no,
                Document.version,
            )
            .join(Chunk, Chunk.id == ChunkVector.chunk_id)
            .join(Document, Document.id == Chunk.document_id)
        )
        if standard_filter is not None:
            stmt = stmt.where(Document.standard_no == standard_filter)
        if document_ids is not None:
            stmt = stmt.where(Document.id.in_(document_ids))

        rows = [dict(row) for row in self.db.execute(stmt).mappings().all()]
        return _rank_by_cosine(rows, query_embedding, top_k)
