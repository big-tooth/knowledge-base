"""数据库连接管理"""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine():
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=10,
        max_overflow=20,
        pool_recycle=3600,  # MySQL 默认 wait_timeout 8h, 定期回收避免连接失效; 对 PG 无害
    )


engine = _make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    """FastAPI 依赖注入: 获取数据库会话"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """建表 (MVP 阶段用 create_all, 生产建议 Alembic)"""
    from app import models  # noqa: F401 确保模型被导入
    Base.metadata.create_all(bind=engine)
    _ensure_user_permission_column()


def _ensure_user_permission_column():
    """为已有库补齐新增列（create_all 不会为已有表加列）"""
    from sqlalchemy import text

    with engine.connect() as conn:
        try:
            for ddl in (
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS permission_tags JSON",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS employee_no VARCHAR(64)",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS department VARCHAR(128)",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS position VARCHAR(128)",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS domain_access JSON",
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS version_state VARCHAR(20) DEFAULT 'current'",
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS superseded_by_id INTEGER",
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS doc_domain VARCHAR(20) DEFAULT 'iso'",
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS ops_mask JSON",
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS review_state VARCHAR(20)",
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS review_note TEXT",
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS next_review_at VARCHAR(32)",
                "ALTER TABLE documents ADD COLUMN IF NOT EXISTS category VARCHAR(128)",
                "ALTER TABLE users ADD COLUMN IF NOT EXISTS department_id INTEGER",
                "CREATE TABLE IF NOT EXISTS bad_cases (id SERIAL PRIMARY KEY, conversation_id INTEGER, message_id INTEGER, question TEXT NOT NULL, answer TEXT, reason VARCHAR(32), note TEXT, status VARCHAR(20) DEFAULT 'open', created_by VARCHAR(64), handled_by VARCHAR(64), handled_at TIMESTAMP, created_at TIMESTAMP DEFAULT now())",
            ):
                conn.execute(text(ddl))
            conn.commit()
        except Exception:
            # MySQL 8 不支持 IF NOT EXISTS；列已存在时报错忽略
            conn.rollback()
