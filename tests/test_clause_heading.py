"""Markdown 标题形式条款号提取测试"""
from app.services.parser.chunker import chunk_text


def test_clause_no_from_markdown_heading():
    md = "\n".join([
        "## 3.1.3 内径",
        "",
        "钢制阀门端部基本内径 d 按附录 A 选取。",
        "",
        "## 3.1.4 阀体颈部",
        "",
        "阀体颈部应保持最小壁厚。",
    ])
    chunks = chunk_text(md, chunk_size=512, chunk_overlap=64)
    clauses = {c["clause_no"] for c in chunks if c["clause_no"]}
    assert "3.1.3" in clauses
    assert "3.1.4" in clauses


def test_plain_clause_line_still_works():
    md = "4.2 General requirements\n\nSome content here."
    chunks = chunk_text(md, chunk_size=512, chunk_overlap=64)
    assert chunks[0]["clause_no"] == "4.2"
