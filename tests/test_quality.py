"""知识质检与治理测试"""
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.services.quality import evaluate_document, quality_failed_ids, run_quality_check


def _doc(**kw):
    base = dict(
        id=1, title="阀门 壁厚 测量", standard_no="GB 26640-2011", version="",
        publish_date="2011-06", version_state="current", metadata_={},
        status=SimpleNamespace(value="published"),
    )
    base.update(kw)
    return SimpleNamespace(**base)


def _chunks(n=3, tokens=800, content="GB 26640-2011 阀门 阀体 噪声 测量 试验方法"):
    return [SimpleNamespace(token_count=tokens, content=content) for _ in range(n)]


def test_clean_doc_passes():
    result = evaluate_document(_doc(), _chunks(), [])
    assert result["passed"] is True
    assert result["score"] == 100
    assert result["category"] == "国家标准"


def test_empty_content_fails():
    result = evaluate_document(_doc(), [], [])
    assert result["passed"] is False
    assert any(i["code"] == "E001" for i in result["issues"])
    assert result["score"] == 75


def test_duplicate_upload_fails():
    other = _doc(id=9, title="旧上传")
    result = evaluate_document(_doc(), _chunks(), [other])
    assert result["passed"] is False
    assert any(i["code"] == "E002" for i in result["issues"])


def test_historical_version_warns_but_passes():
    result = evaluate_document(_doc(version_state="historical"), _chunks(), [])
    assert result["passed"] is True
    assert any(i["code"] == "W005" for i in result["issues"])


def test_classification_topic_tags():
    result = evaluate_document(_doc(), _chunks(content="阀门阀体法兰管道噪声声压级"), [])
    assert "阀门与管道" in result["topic_tags"]
    assert "噪声与振动" in result["topic_tags"]


def test_quality_failed_ids_takes_latest_report():
    db = MagicMock()
    db.query().distinct().all.return_value = [(1,), (2,)]
    failed_rep = SimpleNamespace(passed=False)
    ok_rep = SimpleNamespace(passed=True)
    db.query().filter().order_by().first.side_effect = [failed_rep, ok_rep]
    assert quality_failed_ids(db) == {1}
