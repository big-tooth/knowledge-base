"""向量维度同步测试（mock 引擎，不连 PostgreSQL）"""
from unittest.mock import MagicMock

import app.services.vector_store as vector_store


def _fake_engine():
    engine = MagicMock()
    conn = MagicMock()
    engine.begin.return_value.__enter__.return_value = conn
    engine.connect.return_value.__enter__.return_value = conn
    return engine, conn


def test_sync_alters_when_dim_differs(monkeypatch):
    """维度不一致时清空旧向量、标记文档并重建列定义"""
    engine, conn = _fake_engine()
    monkeypatch.setattr(vector_store, "_current_vector_dim", lambda eng: 1536)

    vector_store._sync_vector_dimension(engine, 1024)

    sqls = " ".join(str(c.args[0]) for c in conn.execute.call_args_list)
    assert "DELETE FROM chunk_vectors" in sqls
    assert "NEEDS_REVIEW" in sqls
    assert "vector(1024)" in sqls


def test_sync_noop_when_dim_matches(monkeypatch):
    """维度一致时不做任何变更"""
    engine, conn = _fake_engine()
    monkeypatch.setattr(vector_store, "_current_vector_dim", lambda eng: 1024)

    vector_store._sync_vector_dimension(engine, 1024)

    conn.execute.assert_not_called()
    engine.begin.assert_not_called()


def test_sync_noop_when_column_missing(monkeypatch):
    """列不存在（首次建表）或无维度约束时不变更"""
    engine, conn = _fake_engine()
    monkeypatch.setattr(vector_store, "_current_vector_dim", lambda eng: None)

    vector_store._sync_vector_dimension(engine, 1024)

    engine.begin.assert_not_called()
