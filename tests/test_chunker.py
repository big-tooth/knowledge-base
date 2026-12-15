"""条款感知文本切分器单元测试"""
from app.services.parser.chunker import (
    _filter_headers_footers,
    chunk_text,
    count_tokens,
)


def test_count_tokens_basic():
    assert count_tokens("hello world") > 0


def test_chunk_text_empty():
    assert chunk_text("") == []
    assert chunk_text("   \n  \t") == []


def test_chunk_text_no_clauses():
    chunks = chunk_text(
        "Just some plain text without any clauses.",
        chunk_size=512,
        chunk_overlap=64,
    )
    assert len(chunks) == 1
    assert chunks[0]["clause_no"] is None
    assert chunks[0]["section"] is None
    assert chunks[0]["chunk_index"] == 0


def test_chunk_text_with_clauses():
    md = "4.1 范围\n本文件规定了范围内容。\n4.2 规范性引用\n引用文件的内容。"
    chunks = chunk_text(md, chunk_size=512, chunk_overlap=64)
    assert len(chunks) == 2
    assert chunks[0]["clause_no"] == "4.1"
    assert chunks[1]["clause_no"] == "4.2"


def test_chunk_text_clause_metadata():
    md = "4.1 范围\n范围的正文内容。\n4.1.1 细则\n细则的正文内容。"
    chunks = chunk_text(md, chunk_size=512, chunk_overlap=64)

    assert chunks[0]["clause_no"] == "4.1"
    assert chunks[0]["section"] == "范围"
    assert chunks[1]["clause_no"] == "4.1.1"
    assert chunks[1]["section"] == "细则"

    required_keys = [
        "content",
        "clause_no",
        "section",
        "page_no",
        "token_count",
        "chunk_index",
        "metadata",
    ]
    for chunk in chunks:
        for key in required_keys:
            assert key in chunk
        assert isinstance(chunk["metadata"], dict)
        assert isinstance(chunk["token_count"], int)
        assert chunk["token_count"] > 0


def test_chunk_text_overlap():
    paragraphs = "\n\n".join(
        f"Requirement detail number {i} covers clause acceptance criteria."
        for i in range(40)
    )
    md = f"4.1 Long clause\n\n{paragraphs}"
    chunks = chunk_text(md, chunk_size=30, chunk_overlap=15)

    assert len(chunks) > 2
    shared = False
    for prev, nxt in zip(chunks, chunks[1:]):
        prev_paras = [p for p in prev["content"].split("\n\n") if p]
        if any(p in nxt["content"] for p in prev_paras[-2:]):
            shared = True
            break
    assert shared, "相邻 chunk 之间应存在内容重叠"


def test_chunk_index_sequential():
    paragraphs = "\n\n".join(
        f"Requirement detail number {i} covers clause acceptance criteria."
        for i in range(40)
    )
    md = f"4.1 Long clause\n\n{paragraphs}"
    chunks = chunk_text(md, chunk_size=30, chunk_overlap=15)

    assert len(chunks) > 1
    assert [c["chunk_index"] for c in chunks] == list(range(len(chunks)))


def test_filter_headers_footers():
    lines = []
    for i in range(1, 6):
        lines.append((i, "ISO 9001:2015"))
        lines.append((i, f"Page {i}"))
        lines.append((i, f"Content line for page {i}"))
        lines.append((i, ""))

    filtered = _filter_headers_footers(lines)
    content_lines = [text for _, text in filtered if text.strip()]

    # 重复的标准号页眉与页码行被过滤，每页正文保留
    assert len(content_lines) == 5
    assert not any(text.strip() == "ISO 9001:2015" for _, text in filtered)
    assert not any(text.strip().startswith("Page ") for _, text in filtered)
