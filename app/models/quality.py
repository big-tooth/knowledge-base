"""质检报告模型（知识质检与治理 Agent 输出）"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class QualityReport(Base):
    __tablename__ = "quality_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    passed: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否通过质检")
    score: Mapped[int] = mapped_column(Integer, default=100, comment="质检评分 0-100")
    issues: Mapped[list | None] = mapped_column(
        JSON, default=list, comment="问题清单 [{code, level, message}]"
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
