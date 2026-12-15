"""知识卡片路由：浏览、人工审核（发布/驳回）"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_admin
from app.database import get_db
from app.models import Document, KnowledgeCard, User, UserRole
from app.services.permissions import can_access

router = APIRouter(prefix="/api/cards", tags=["cards"])


class CardOut(BaseModel):
    id: int
    document_id: int
    document_title: str = ""
    card_type: str
    title: str
    content: str
    scope: str | None = None
    clause_no: str | None = None
    page_no: int | None = None
    status: str
    confidence: float | None = None
    topic_tags: list[str] = []
    created_at: datetime

    model_config = {"from_attributes": True}


def _card_to_out(card: KnowledgeCard, doc_title: str) -> CardOut:
    return CardOut(
        id=card.id,
        document_id=card.document_id,
        document_title=doc_title,
        card_type=card.card_type,
        title=card.title,
        content=card.content,
        scope=card.scope,
        clause_no=card.clause_no,
        page_no=card.page_no,
        status=card.status,
        confidence=card.confidence,
        topic_tags=card.topic_tags or [],
        created_at=card.created_at,
    )


@router.get("", response_model=list[CardOut])
def list_cards(
    status: str | None = None,
    document_id: int | None = None,
    card_type: str | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """卡片列表：普通用户仅见已发布；管理员可按状态查看审核队列"""
    if user.role != UserRole.ADMIN:
        status = "published"
    query = db.query(KnowledgeCard, Document).join(
        Document, Document.id == KnowledgeCard.document_id
    )
    if status:
        query = query.filter(KnowledgeCard.status == status)
    if document_id is not None:
        query = query.filter(KnowledgeCard.document_id == document_id)
    if card_type:
        query = query.filter(KnowledgeCard.card_type == card_type)
    rows = query.order_by(KnowledgeCard.id.desc()).offset(skip).limit(limit).all()
    return [
        _card_to_out(card, doc.title)
        for card, doc in rows
        if can_access(user, doc.permission_tags)
    ]


@router.post("/{card_id}/publish", response_model=CardOut)
def publish_card(
    card_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """人工审核通过：发布卡片"""
    card = db.query(KnowledgeCard).filter(KnowledgeCard.id == card_id).first()
    if card is None:
        raise HTTPException(status_code=404, detail="卡片不存在")
    card.status = "published"
    db.commit()
    doc = db.query(Document).filter(Document.id == card.document_id).first()
    return _card_to_out(card, doc.title if doc else "")


@router.post("/{card_id}/reject", response_model=CardOut)
def reject_card(
    card_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """人工审核驳回"""
    card = db.query(KnowledgeCard).filter(KnowledgeCard.id == card_id).first()
    if card is None:
        raise HTTPException(status_code=404, detail="卡片不存在")
    card.status = "rejected"
    db.commit()
    doc = db.query(Document).filter(Document.id == card.document_id).first()
    return _card_to_out(card, doc.title if doc else "")
