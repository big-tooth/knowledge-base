"""解析质量校验规则测试"""
from types import SimpleNamespace

from app.services.quality import evaluate_document, parse_quality_issues


def _doc(**kw):
    base = dict(
        id=1, title="t", standard_no="GB 26640-2011", version="2011",
        publish_date="2011", version_state="current", metadata_={},
        status=SimpleNamespace(value="published"),
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _chunk(clause_no, content, tokens=500):
    return SimpleNamespace(clause_no=clause_no, content=content, token_count=tokens, section=None)


def test_header_residue_detected():
    chunks = [_chunk("3.1", "GB 26640-2011\n- 5 -\n- 6 -\n内容\n— 7 —")]
    issues, metrics = parse_quality_issues(_doc(), chunks)
    assert any(i["code"] == "W006" for i in issues)
    assert metrics["header_residue_lines"] >= 1


def test_clause_gap_detected():
    chunks = [
        _chunk("3.1", "GB 26640-2011 内容一"),
        _chunk("3.2", "内容二"),
        _chunk("3.4", "内容三"),
    ]
    issues, _ = parse_quality_issues(_doc(), chunks)
    gap = [i for i in issues if i["code"] == "W007"]
    assert gap and "3.3" in gap[0]["message"]


def test_standard_no_mismatch_detected():
    chunks = [_chunk("3.1", "正文完全没有标准号信息")]
    issues, _ = parse_quality_issues(_doc(), chunks)
    assert any(i["code"] == "W008" for i in issues)


def test_metrics_reported():
    chunks = [_chunk("3.1", "GB 26640-2011\n\n| a | b |\n|---|---|\n| 1 | 2 |")]
    result = evaluate_document(_doc(), chunks, [])
    assert result["metrics"]["tables"] == 1
    assert result["metrics"]["clause_count"] == 1
