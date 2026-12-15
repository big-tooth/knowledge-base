"""知识生产流水线: 解析 -> 向量化 -> 入库"""
import logging
import re

from app.database import SessionLocal
from app.models import Chunk, Document, DocumentStatus
from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)

_MAX_RETRIES = 2  # 失败自动重试次数（AGENTS.md 4.1：重试 2 次）
_RETRY_COUNTDOWN = 30  # 重试间隔（秒）


@celery_app.task(name="app.tasks.pipeline.process_document", bind=True)
def process_document(self, document_id: int) -> dict:
    """文档处理流水线任务，幂等可重跑。

    流程: 下载 PDF -> 解析 -> 向量化 -> 存储 PGVector -> 发布。
    异常时更新 status=FAILED 并记录 parse_error。
    """
    db = SessionLocal()
    try:
        # 1. 读取 Document，标记解析中
        doc = db.query(Document).filter(Document.id == document_id).first()
        if doc is None:
            logger.error("Document %s not found", document_id)
            return {"status": "error", "message": f"Document {document_id} not found"}

        doc.status = DocumentStatus.PARSING
        doc.parse_error = None
        db.commit()

        # 2. 从 MinIO 下载文件
        from app.services.storage import StorageService

        storage = StorageService()
        file_data = storage.download_file(doc.file_path)

        # 3. 解析文档
        from app.services.config_store import ConfigStore
        from app.services.parser import parse_document as parse_fn

        settings = ConfigStore(db).get_settings()
        markdown, chunks, images = parse_fn(doc.file_path, file_data, settings=settings)

        # 保存图片到存储，并把 Markdown/文本块中的图片引用改写为可访问的 API 地址
        image_base = f"/api/documents/{document_id}/images/"
        if images:
            for name, data in images.items():
                safe_name = re.sub(r"[^\w.\-]", "_", name)
                storage.upload_file(
                    data, safe_name, object_name=f"parsed/{document_id}/images/{safe_name}"
                )
        markdown = _rewrite_image_refs(markdown, image_base)
        for chunk in chunks:
            chunk["content"] = _rewrite_image_refs(chunk.get("content") or "", image_base)

        # 4. 保存解析结果 Markdown，标记向量化中
        parse_path = storage.upload_file(
            markdown.encode("utf-8"),
            f"parsed/{document_id}.md",
            object_name=f"parsed/{document_id}.md",
        )
        doc.parse_result_path = parse_path
        doc.status = DocumentStatus.VECTORIZING
        db.commit()

        # 5. 批量向量化所有 chunk
        from app.services.embedding import EmbeddingService

        embedding_service = EmbeddingService(settings=ConfigStore(db).get_settings())
        texts = [c.get("content", "") for c in chunks]
        embeddings = embedding_service.embed_batch(texts) if texts else []

        # 6. 存储到 PGVector（先清理旧数据保证幂等）
        from app.services.vector_store import VectorStore

        db.query(Chunk).filter(Chunk.document_id == document_id).delete()
        db.commit()
        if chunks:
            vector_store = VectorStore(db, settings=settings)
            vector_store.store_chunks(document_id, chunks, embeddings)

        # 7. 发布；MinerU 失败降级 PyMuPDF 的「简易解析」标记待人工复核
        parser_used = ""
        for item in chunks:
            parser_used = (item.get("metadata") or {}).get("parser") or parser_used
        degraded = parser_used == "pymupdf" and settings.parser_backend == "mineru"
        if degraded:
            doc.status = DocumentStatus.NEEDS_REVIEW
            doc.parse_error = "已降级为简易解析（PyMuPDF），内容可检索，建议人工复核或重新上传"
        else:
            doc.status = DocumentStatus.PUBLISHED
        db.commit()

        # 版本管理：按标准号重算现行/历史版本与替代关系
        from app.services.versioning import refresh_version_states

        refresh_version_states(db, doc.standard_no)

        # 知识质检：规则校验/重复检测/时效性/自动打标签，不通过标记待修正
        from app.services.quality import run_quality_check

        quality = run_quality_check(db, document_id)

        # 知识卡片生成：质检通过后提炼卡片草稿，人工审核后发布
        if quality is None or quality.get("passed", True):
            from app.services.cards import generate_for_document

            generate_for_document(db, document_id, settings=settings)

        # 生命周期：按配置直发或送审，并设定复核日期
        from app.services.lifecycle import apply_review_policy

        doc = db.query(Document).filter(Document.id == document_id).first()
        if doc is not None:
            apply_review_policy(db, doc, settings)

        logger.info("Document %s processed: %d chunks", document_id, len(chunks))
        return {
            "status": "success",
            "document_id": document_id,
            "chunk_count": len(chunks),
            "parser": parser_used,
        }

    except Exception as exc:
        logger.exception("Failed to process document %s", document_id)
        db.rollback()
        retries = int(getattr(self.request, "retries", 0) or 0)
        is_eager = bool(getattr(self.request, "is_eager", False))
        if retries < _MAX_RETRIES and not is_eager:
            logger.warning(
                "文档 %s 处理失败，%s 秒后进行第 %s/%s 次重试: %s",
                document_id, _RETRY_COUNTDOWN, retries + 1, _MAX_RETRIES, exc,
            )
            raise self.retry(exc=exc, countdown=_RETRY_COUNTDOWN)
        # 重试耗尽：记录最终失败
        try:
            doc = db.query(Document).filter(Document.id == document_id).first()
            if doc is not None:
                doc.status = DocumentStatus.FAILED
                doc.parse_error = str(exc)[:2000]
                db.commit()
        except Exception:
            db.rollback()
        raise

    finally:
        db.close()


def _rewrite_image_refs(text: str, base: str) -> str:
    """把 Markdown 中的相对图片引用 (images/xxx) 改写为 API 绝对地址"""
    text = re.sub(
        r"\]\(<images/([^)>]+)>\)", lambda m: "](" + base + m.group(1) + ")", text
    )
    return text.replace("](images/", "](" + base)
