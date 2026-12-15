"""审计服务测试"""
from unittest.mock import MagicMock

from app.models import AuditLog
from app.services.audit import list_logs, record


def test_record_writes_log():
    db = MagicMock()
    record(db, "admin", "upload", "document", 5, {"title": "T"}, ip="10.0.0.1")
    added = db.add.call_args.args[0]
    assert isinstance(added, AuditLog)
    assert added.username == "admin"
    assert added.action == "upload"
    assert added.resource_id == "5"
    assert added.ip == "10.0.0.1"
    db.commit.assert_called_once()


def test_record_swallows_errors():
    db = MagicMock()
    db.commit.side_effect = RuntimeError("db down")
    record(db, "admin", "query")  # 不应抛出
    db.rollback.assert_called()


def test_list_logs_returns_rows():
    db = MagicMock()
    rows = [MagicMock()]
    db.query().filter().order_by().offset().limit().all.return_value = rows
    assert list_logs(db, action="query", skip=0, limit=10) == rows
