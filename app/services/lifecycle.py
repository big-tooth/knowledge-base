"""文档生命周期：新增 → 审核 → 发布 → 定期复核 → 作废（模块 2.2）"""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.models import Document


def _next_review_date(settings=None) -> str:
    days = int(getattr(settings, "review_cycle_days", 365) or 365)
    return (date.today() + timedelta(days=days)).isoformat()


def apply_review_policy(db: Session, doc: Document, settings=None) -> None:
    """解析完成后按配置决定直发或送审，并设定复核日期（仅作用于已发布文档）"""
    if not doc.status or doc.status.value != "published":
        return
    if bool(getattr(settings, "review_required", False)):
        doc.status = doc.status.__class__.NEEDS_REVIEW
        doc.review_state = "pending"
    else:
        doc.review_state = "approved"
        doc.next_review_at = _next_review_date(settings)
    db.commit()


def approve_document(db: Session, doc: Document, settings=None) -> None:
    """审核通过：发布并设定复核日期"""
    from app.models import DocumentStatus

    doc.review_state = "approved"
    doc.review_note = None
    doc.next_review_at = _next_review_date(settings)
    if doc.status == DocumentStatus.NEEDS_REVIEW:
        doc.status = DocumentStatus.PUBLISHED
    db.commit()


def reject_document(db: Session, doc: Document, note: str | None = None) -> None:
    """审核驳回：退回待修正并记录意见"""
    from app.models import DocumentStatus

    doc.review_state = "rejected"
    doc.review_note = note or ""
    doc.status = DocumentStatus.NEEDS_REVIEW
    db.commit()


def review_due_ids(db: Session) -> list[int]:
    """已到复核日期的文档 ID（next_review_at 早于今天）"""
    today = date.today().isoformat()
    rows = db.query(Document.id, Document.next_review_at).all()
    return [row.id for row in rows if row.next_review_at and row.next_review_at < today]
