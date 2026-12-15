"""审计日志模型（全链路操作留痕，模块 4.1 合规）"""
from datetime import datetime

from sqlalchemy import JSON, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), index=True, comment="操作人")
    action: Mapped[str] = mapped_column(String(32), index=True, comment="操作类型")
    resource_type: Mapped[str | None] = mapped_column(String(32), comment="资源类型")
    resource_id: Mapped[str | None] = mapped_column(String(64), index=True, comment="资源标识")
    detail: Mapped[dict | None] = mapped_column(JSON, comment="操作详情")
    ip: Mapped[str | None] = mapped_column(String(64), comment="来源 IP")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
