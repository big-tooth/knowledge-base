"""条款对比接口：跨文档条款差异分析"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import Document, User
from app.services.audit import record as audit_record
from app.services.compare import run_compare
from app.services.permissions import can_access_doc

router = APIRouter(prefix="/api/compare", tags=["compare"])


class CompareRequest(BaseModel):
    document_a: int
    document_b: int
    clause_prefix: str | None = None


@router.post("")
def compare_documents(
    body: CompareRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """对比两个文档的条款差异（同标准换版 / 跨标准）"""
    for doc_id in (body.document_a, body.document_b):
        doc = db.query(Document).filter(Document.id == doc_id).first()
        if doc is None or not can_access_doc(user, doc):
            raise HTTPException(status_code=404, detail="文档不存在或无权访问")
    try:
        result = run_compare(db, body.document_a, body.document_b, body.clause_prefix)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    audit_record(db, user.username, "compare", "document", f"{body.document_a}vs{body.document_b}", {"stats": result["stats"]})
    return result
