"""知识卡片模型（知识卡片生成 Agent 输出）"""
from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class KnowledgeCard(Base):
    __tablename__ = "knowledge_cards"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    card_type: Mapped[str] = mapped_column(
        String(20), default="requirement",
        comment="卡片类型: definition/metric/requirement/process/method",
    )
    title: Mapped[str] = mapped_column(String(255), comment="卡片标题")
    content: Mapped[str] = mapped_column(Text, comment="核心内容（Markdown）")
    scope: Mapped[str | None] = mapped_column(String(512), comment="适用范围")
    clause_no: Mapped[str | None] = mapped_column(String(64), comment="对应条款号")
    page_no: Mapped[int | None] = mapped_column(Integer, comment="原文页码")
    status: Mapped[str] = mapped_column(
        String(20), default="draft", index=True, comment="draft/published/rejected",
    )
    confidence: Mapped[float | None] = mapped_column(Float, comment="生成置信度 0-1")
    topic_tags: Mapped[list | None] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
