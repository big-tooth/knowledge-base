"""引用核验测试"""
from app.services.retrieval import verify_cited_sources


CHUNKS = [
    {"standard_no": "GB 26640", "version": "2011", "clause_no": "4.3.2.1"},
    {"standard_no": "ISO 9001", "version": "2015", "clause_no": "4.1"},
]


def test_verified_with_standard_and_clause():
    assert verify_cited_sources(["GB 26640 2011, 条款 4.3.2.1"], CHUNKS) == []


def test_unverified_clause_number():
    unverified = verify_cited_sources(["GB 26640 2011, 条款 9.9.9"], CHUNKS)
    assert unverified == ["GB 26640 2011, 条款 9.9.9"]


def test_unverified_standard():
    unverified = verify_cited_sources(["XXX 12345 2020, 条款 1.1"], CHUNKS)
    assert len(unverified) == 1


def test_standard_only_citation():
    assert verify_cited_sources(["ISO 9001 2015"], CHUNKS) == []


def test_empty_and_blank_ignored():
    assert verify_cited_sources([], CHUNKS) == []
    assert verify_cited_sources(["", "  "], CHUNKS) == []


def test_clause_mentioned_in_content_verifies():
    """条款号在检索内容中被提及时视为有据"""
    chunks = [{"standard_no": "GB 26640", "clause_no": "3.1.4", "content": "内径 d 按 3.1.2 规定，壁厚见 3.1.1"}]
    assert verify_cited_sources(["GB 26640 2011, 3.1.2"], chunks) == []
