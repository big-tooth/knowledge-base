"""PyMuPDF 降级解析器：逐页提取文本，插入页标记供 chunker 追踪页码"""
import logging

from app.services.parser.pipeline import ParseError, ParserNotAvailable

logger = logging.getLogger(__name__)

# 模块级检测 PyMuPDF 可用性（兼容新旧导入名）
try:
    import pymupdf  # type: ignore[import-untyped]

    _PDF_LIB = pymupdf
    PYMUPDF_AVAILABLE = True
except ImportError:
    try:
        import fitz as pymupdf  # type: ignore[import-untyped]  # noqa: N813

        _PDF_LIB = pymupdf
        PYMUPDF_AVAILABLE = True
    except ImportError:
        _PDF_LIB = None
        PYMUPDF_AVAILABLE = False
        logger.debug("PyMuPDF (pymupdf/fitz) 未安装")


def parse_with_pymupdf(file_path: str, file_data: bytes, timeout: int = 300) -> str:
    """使用 PyMuPDF 提取 PDF 文本，返回带 <!-- PAGE N --> 标记的 Markdown。"""
    pdf_lib = _PDF_LIB
    if not PYMUPDF_AVAILABLE or pdf_lib is None:
        raise ParserNotAvailable("PyMuPDF (pymupdf/fitz) 未安装")

    try:
        doc = pdf_lib.open(stream=file_data, filetype="pdf")
    except Exception as exc:
        raise ParseError(f"无法打开 PDF 文件: {exc}") from exc

    try:
        pages: list[str] = []
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text("text")
            pages.append(f"<!-- PAGE {page_num + 1} -->\n{text.strip()}")
        return "\n\n".join(pages)
    finally:
        doc.close()
