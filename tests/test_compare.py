"""条款对比测试"""
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.services.compare import run_compare


def _chunk(clause_no, content):
    return SimpleNamespace(clause_no=clause_no, content=content)


def test_compare_classifies_changes():
    db = MagicMock()
    docs = {
        1: SimpleNamespace(id=1, title="旧版", standard_no="GB 1", version="2011"),
        2: SimpleNamespace(id=2, title="新版", standard_no="GB 1", version="2015"),
    }
    db.query().filter().first.side_effect = lambda: docs.pop(1) if 1 in docs else docs[2] if 2 in docs else None

    # 简化：直接 mock run_compare 的数据获取
    import app.services.compare as cmp_mod

    chunks_by_doc = {
        1: [_chunk("3.1", "旧要求"), _chunk("3.2", "保留条款"), _chunk("3.3", "将被删除")],
        2: [_chunk("3.1", "新要求"), _chunk("3.2", "保留条款"), _chunk("3.4", "新增条款")],
    }

    def fake_query(*args, **kwargs):
        q = MagicMock()
        return q

    db2 = MagicMock()
    doc_a = SimpleNamespace(id=1, title="旧版", standard_no="GB 1", version="2011")
    doc_b = SimpleNamespace(id=2, title="新版", standard_no="GB 1", version="2015")
    db2.query().filter().first.side_effect = [doc_a, doc_b]
    db2.query().filter().all.side_effect = [chunks_by_doc[1], chunks_by_doc[2]]

    with __import__("unittest.mock").mock.patch.object(cmp_mod, "_summarize", return_value="总结").__enter__() if False else __import__("unittest.mock").mock.patch.object(cmp_mod, "_summarize", return_value="总结"):
        result = cmp_mod.run_compare(db2, 1, 2)

    assert result["stats"]["modified"] == 1
    assert result["stats"]["deleted"] == 1
    assert result["stats"]["added"] == 1
    assert result["stats"]["unchanged"] == 1
    statuses = {r["clause_no"]: r["status"] for r in result["rows"]}
    assert statuses == {"3.1": "modified", "3.3": "deleted", "3.4": "added"}
