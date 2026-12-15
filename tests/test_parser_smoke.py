"""解析器冒烟测试（标准 pytest 格式）"""
import pytest

from app.config import Settings
from app.services.parser import pipeline as pipeline_mod
from app.services.parser.chunker import chunk_text, count_tokens
from app.services.parser.pipeline import ParseError, parse_document


def test_smoke_token_count():
    assert count_tokens("hello world this is a test") > 0


def test_smoke_empty_input():
    assert chunk_text("") == []
    assert chunk_text("   ") == []


def test_smoke_no_clauses():
    chunks = chunk_text(
        "Just some plain text without any clauses.",
        chunk_size=512,
        chunk_overlap=64,
    )
    assert len(chunks) == 1
    assert chunks[0]["clause_no"] is None
    assert chunks[0]["chunk_index"] == 0


def test_smoke_appendix_handling():
    md = (
        "附录 A (normative)\nQuality management system guidance.\n\n"
        "Annex B (informative)\nAdditional reference material."
    )
    chunks = chunk_text(md, chunk_size=512, chunk_overlap=64)
    assert len(chunks) == 2
    assert chunks[0]["clause_no"] == "附录 A"
    assert chunks[1]["clause_no"] == "Annex B"


def test_smoke_required_chunk_keys():
    md = "4.1 General requirements\nSome text here for clause 4.1."
    chunks = chunk_text(md, chunk_size=512, chunk_overlap=64)
    assert chunks[0]["clause_no"] == "4.1"
    assert chunks[0]["section"] == "General requirements"
    assert all(
        key in chunks[0]
        for key in [
            "content",
            "clause_no",
            "section",
            "page_no",
            "token_count",
            "chunk_index",
            "metadata",
        ]
    )
    assert isinstance(chunks[0]["metadata"], dict)


def test_smoke_pipeline_graceful_parse_error(monkeypatch):
    """无效 PDF 输入时流水线抛 ParseError 而非其他异常。"""
    settings = Settings(parser_backend="pymupdf")
    monkeypatch.setattr(pipeline_mod, "get_settings", lambda: settings)

    with pytest.raises(ParseError):
        parse_document("test.pdf", b"fake")
