"""解析流水线入口：协调解析器选择、降级与文本切分"""
import logging
from concurrent.futures import ThreadPoolExecutor

from app.config import get_settings

logger = logging.getLogger(__name__)


class ParseError(Exception):
    """文档解析过程异常"""


class ParserNotAvailable(Exception):
    """解析器不可用（未安装或 API 不兼容），需降级"""


def parse_document(
    file_path: str, file_data: bytes, settings=None
) -> tuple[str, list[dict], dict[str, bytes]]:
    """解析 ISO 文档，返回 (markdown_content, chunks, images)。

    chunks 中每个 dict 包含键：
      content, clause_no, section, page_no, token_count, chunk_index, metadata
    images 为 {图片名: 图片字节}（无图片时为空 dict）。
    """
    settings = settings or get_settings()

    markdown, parser_used, images = _parse_to_markdown(file_path, file_data, settings)

    from app.services.parser.chunker import chunk_text

    chunks = chunk_text(
        markdown,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )

    for chunk in chunks:
        chunk["metadata"]["parser"] = parser_used

    return markdown, chunks, images


def _parse_to_markdown(
    file_path: str, file_data: bytes, settings
) -> tuple[str, str, dict[str, bytes]]:
    """选择解析器并解析为 Markdown，返回 (markdown, parser_name, images)。"""
    timeout = settings.parser_timeout
    # MinerU API 解析（尤其 OCR 扫描件）可能超过默认解析超时，取两者较大值
    if settings.parser_backend == "mineru" and settings.mineru_api_base:
        timeout = max(timeout, settings.mineru_timeout)

    # 优先 MinerU
    if settings.parser_backend == "mineru":
        try:
            from app.services.parser.mineru_parser import parse_with_mineru

            markdown, images = _run_with_timeout(
                parse_with_mineru, timeout, file_path, file_data, settings
            )
            logger.info("使用 MinerU 解析器解析文档")
            return markdown, "mineru", images
        except Exception as exc:
            logger.warning("MinerU 解析失败/超时，降级到 PyMuPDF: %s", exc)

    # 降级 PyMuPDF
    try:
        from app.services.parser.pymupdf_parser import parse_with_pymupdf

        markdown = _run_with_timeout(parse_with_pymupdf, timeout, file_path, file_data)
        logger.info("使用 PyMuPDF 解析器解析文档")
        return markdown, "pymupdf", {}
    except Exception as exc:
        raise ParseError(f"文档解析失败: {exc}") from exc


def _run_with_timeout(fn, timeout: int, *args):
    """在线程池中运行函数，超时后立即返回（不阻塞等待线程结束）。"""
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        future = executor.submit(fn, *args)
        return future.result(timeout=timeout)
    finally:
        executor.shutdown(wait=False)
