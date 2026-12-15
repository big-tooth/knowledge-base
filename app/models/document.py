"""文档模型"""
import enum
from datetime import datetime
from sqlalchemy import String, Text, DateTime, Enum, Integer, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class DocumentStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    PARSING = "parsing"
    PARSED = "parsed"
    VECTORIZING = "vectorizing"
    PUBLISHED = "published"
    FAILED = "failed"
    NEEDS_REVIEW = "needs_review"


class VersionState(str, enum.Enum):
    """标准版本时效状态（版本管理）"""

    CURRENT = "current"        # 现行有效
    HISTORICAL = "historical"  # 历史版本（被新版替代）
    OBSOLETE = "obsolete"      # 作废（人工标记）


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False, comment="标准名称")
    standard_no: Mapped[str] = mapped_column(String(128), index=True, comment="标准号 如 ISO 9001")
    version: Mapped[str] = mapped_column(String(64), comment="版本 如 2015")
    publish_date: Mapped[str] = mapped_column(String(32), comment="发布日期")
    file_name: Mapped[str] = mapped_column(String(512), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False, comment="MinIO 存储路径")
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[DocumentStatus] = mapped_column(
        Enum(DocumentStatus), default=DocumentStatus.UPLOADED, index=True
    )
    parse_result_path: Mapped[str | None] = mapped_column(String(1024), comment="解析结果 Markdown 路径")
    parse_error: Mapped[str | None] = mapped_column(Text, comment="解析错误信息")
    version_state: Mapped[str] = mapped_column(
        String(20), default=VersionState.CURRENT.value, index=True,
        comment="版本状态: current/historical/obsolete",
    )
    superseded_by_id: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="被哪个新版本替代（documents.id）"
    )
    doc_domain: Mapped[str] = mapped_column(
        String(20), default="iso", index=True,
        comment="文档域: iso/admin_system/dept_rule",
    )
    ops_mask: Mapped[dict | None] = mapped_column(
        JSON, nullable=True, comment="操作权限覆盖 {preview,query,download,edit}"
    )
    review_state: Mapped[str | None] = mapped_column(
        String(20), nullable=True, comment="审核状态: pending/approved/rejected"
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True, comment="审核意见")
    category: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="二级分类")
    next_review_at: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="下次复核日期 YYYY-MM-DD"
    )
    permission_tags: Mapped[dict | None] = mapped_column(JSON, default=dict, comment="权限标签")
    metadata_: Mapped[dict | None] = mapped_column("metadata", JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    chunks = relationship("Chunk", back_populates="document", cascade="all, delete-orphan")
