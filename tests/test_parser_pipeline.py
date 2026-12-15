"""解析流水线单元测试（不依赖外部服务）"""
import pytest

from app.config import Settings
from app.services.parser import pipeline as pipeline_mod
from app.services.parser import pymupdf_parser
from app.services.parser.pipeline import (
    ParseError,
    ParserNotAvailable,
    parse_document,
)


@pytest.fixture
def pymupdf_settings(monkeypatch):
    """强制走 PyMuPDF 后端，跳过 MinerU（本环境未安装）。"""
    settings = Settings(parser_backend="pymupdf")
    monkeypatch.setattr(pipeline_mod, "get_settings", lambda: settings)
    return settings


def test_parse_document_empty_pdf(pymupdf_settings):
    with pytest.raises(ParseError):
        parse_document("empty.pdf", b"")


def test_parse_document_invalid_bytes(pymupdf_settings):
    with pytest.raises(ParseError):
        parse_document("fake.pdf", b"this is not a pdf")


def test_parser_not_available():
    """ParserNotAvailable 是可捕获的异常类型。"""
    assert issubclass(ParserNotAvailable, Exception)
    with pytest.raises(ParserNotAvailable):
        raise ParserNotAvailable("PyMuPDF (pymupdf/fitz) 未安装")


def test_parser_not_available_from_pymupdf(monkeypatch):
    """PyMuPDF 不可用时，parse_with_pymupdf 抛 ParserNotAvailable。"""
    monkeypatch.setattr(pymupdf_parser, "PYMUPDF_AVAILABLE", False)
    monkeypatch.setattr(pymupdf_parser, "_PDF_LIB", None)

    with pytest.raises(ParserNotAvailable):
        pymupdf_parser.parse_with_pymupdf("test.pdf", b"")


def test_parse_document_with_pymupdf(pymupdf_settings, tmp_path):
    pymupdf = pytest.importorskip("pymupdf")

    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "4.1 Scope\nThis clause defines the scope of the standard.")
    page.insert_text((72, 144), "4.2 Normative references\nReferenced documents are listed here.")
    pdf_bytes = doc.tobytes()
    doc.close()

    pdf_path = tmp_path / "sample.pdf"
    pdf_path.write_bytes(pdf_bytes)

    markdown, chunks, images = parse_document(str(pdf_path), pdf_bytes)
    assert images == {}

    assert "<!-- PAGE 1 -->" in markdown
    assert "4.1 Scope" in markdown
    assert len(chunks) >= 1

    clause_nos = [c["clause_no"] for c in chunks]
    assert "4.1" in clause_nos

    for chunk in chunks:
        assert chunk["metadata"]["parser"] == "pymupdf"
        assert isinstance(chunk["chunk_index"], int)
        assert chunk["token_count"] > 0
