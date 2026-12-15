"""Bad Case 台账：问答错误案例收集与闭环（模块 1.2/5.3）"""
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class BadCase(Base):
    __tablename__ = "bad_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    message_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    question: Mapped[str] = mapped_column(Text, comment="用户问题")
    answer: Mapped[str | None] = mapped_column(Text, nullable=True, comment="被标记的回答")
    reason: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="分类: no_answer/misleading/citation/content/other")
    note: Mapped[str | None] = mapped_column(Text, nullable=True, comment="备注/根因分析")
    status: Mapped[str] = mapped_column(String(20), default="open", comment="open/analyzed/resolved/dismissed")
    created_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    handled_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
