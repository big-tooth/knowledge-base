"""文档管理路由: 上传、列表、详情、删除"""
import json
import mimetypes
import re

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_storage, require_admin
from app.database import get_db
from app.models import Document, DocumentStatus, User
from app.schemas import DocumentOut, DocumentUploadResponse
from app.services.permissions import (
    can,
    can_access_doc,
    effective_ops,
    normalize_tags,
    visible_document_ids,
)
from app.services.audit import record as audit_record
from app.services.quality import latest_report, latest_reports, run_quality_check
from app.services.storage import StorageService
from app.services.versioning import refresh_version_states

router = APIRouter(prefix="/api/documents", tags=["documents"])


def _doc_to_out(doc: Document, report=None) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        title=doc.title,
        standard_no=doc.standard_no,
        version=doc.version,
        publish_date=doc.publish_date,
        file_name=doc.file_name,
        status=doc.status.value,
        parse_error=doc.parse_error,
        version_state=doc.version_state or "current",
        superseded_by_id=doc.superseded_by_id,
        doc_domain=doc.doc_domain or "iso",
        category=doc.category,
        ops_mask=doc.ops_mask,
        can_download=effective_ops(doc).get("download", True),
        quality_score=report.score if report is not None else None,
        quality_passed=report.passed if report is not None else None,
        review_state=doc.review_state,
        review_note=doc.review_note,
        next_review_at=doc.next_review_at,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


@router.post("/upload", response_model=DocumentUploadResponse)
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(...),
    standard_no: str = Form(...),
    version: str = Form(""),
    publish_date: str = Form(""),
    permission_tags: str = Form("{}"),
    doc_domain: str = Form("iso"),
    category: str = Form(""),
    ops_mask: str = Form(""),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    storage: StorageService = Depends(get_storage),
):
    # 解析权限标签 JSON
    try:
        tags = normalize_tags(json.loads(permission_tags) if permission_tags else None)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail=f"permission_tags 不是有效 JSON: {exc}")

    # 读取文件内容
    file_data = await file.read()
    if not file_data:
        raise HTTPException(status_code=400, detail="上传文件为空")

    # 保存到 MinIO
    file_path = storage.upload_file(file_data, file.filename or "upload.pdf")

    # 创建 Document 记录
    parsed_ops = None
    if ops_mask:
        try:
            parsed_ops = json.loads(ops_mask)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=422, detail=f"ops_mask 不是有效 JSON: {exc}")

    doc = Document(
        title=title,
        standard_no=standard_no,
        version=version,
        publish_date=publish_date,
        file_name=file.filename or "upload.pdf",
        file_path=file_path,
        file_size=len(file_data),
        status=DocumentStatus.UPLOADED,
        permission_tags=sorted(tags),
        doc_domain=(doc_domain or "iso").strip().lower(),
        category=(category or "").strip() or None,
        ops_mask=parsed_ops,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)

    # 触发 Celery 解析任务
    from app.tasks.pipeline import process_document

    process_document.delay(doc.id)

    audit_record(
        db, user.username, "upload", "document", doc.id,
        {"title": title, "standard_no": standard_no},
    )

    return DocumentUploadResponse(
        id=doc.id,
        status=doc.status.value,
        message="文档已上传，正在后台解析",
    )


@router.get("", response_model=list[DocumentOut])
def list_documents(
    status: str | None = None,
    skip: int = 0,
    limit: int = 20,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = db.query(Document).order_by(Document.created_at.desc())
    allowed = visible_document_ids(db, user)
    if allowed is not None:
        query = query.filter(Document.id.in_(allowed))
    if status:
        query = query.filter(Document.status == status)
    docs = query.offset(skip).limit(limit).all()
    reports = latest_reports(db, [d.id for d in docs])
    return [_doc_to_out(d, reports.get(d.id)) for d in docs]


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(
    doc_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if doc is None or not can_access_doc(user, doc):
        raise HTTPException(status_code=404, detail="文档不存在")
    return _doc_to_out(doc, latest_report(db, doc.id))


@router.get("/{doc_id}/quality-report")
def get_quality_report(
    doc_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """最新质检报告（评分/问题清单/自动标签）"""
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if doc is None or not can(user, doc, "preview"):
        raise HTTPException(status_code=404, detail="文档不存在")
    report = latest_report(db, doc_id)
    if report is None:
        raise HTTPException(status_code=404, detail="暂无质检报告")
    meta = doc.metadata_ or {}
    return {
        "document_id": doc_id,
        "passed": report.passed,
        "score": report.score,
        "issues": report.issues or [],
        "category": meta.get("quality_category"),
        "topic_tags": meta.get("topic_tags") or [],
        "created_at": report.created_at,
    }


@router.post("/{doc_id}/quality-check")
def trigger_quality_check(
    doc_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """手动触发质检（管理员），返回最新报告"""
    result = run_quality_check(db, doc_id)
    if result is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    audit_record(db, admin.username, "quality_check", "document", doc_id, {"score": result.get("score")})
    return result


@router.post("/{doc_id}/generate-cards")
def trigger_card_generation(
    doc_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """手动触发知识卡片生成（管理员），返回生成数量"""
    from app.services.cards import generate_for_document
    from app.services.config_store import ConfigStore

    doc = db.query(Document).filter(Document.id == doc_id).first()
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    cards = generate_for_document(db, doc_id, settings=ConfigStore(db).get_settings())
    audit_record(db, admin.username, "generate_cards", "document", doc_id, {"created": len(cards)})
    return {"document_id": doc_id, "created": len(cards)}


@router.get("/{doc_id}/images/{image_name}")
def get_document_image(
    doc_id: int,
    image_name: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    storage: StorageService = Depends(get_storage),
):
    """文档图片访问（解析产物 images/），需登录，路径固定 parsed/{doc_id}/images/{name}"""
    if not re.fullmatch(r"[\w.\-]+", image_name or ""):
        raise HTTPException(status_code=400, detail="非法图片名")
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if doc is None or not can(user, doc, "download" if download else "preview"):
        raise HTTPException(status_code=404, detail="文档不存在")
    try:
        data = storage.download_file(f"parsed/{doc_id}/images/{image_name}")
    except Exception as exc:
        raise HTTPException(status_code=404, detail="图片不存在") from exc
    media_type = mimetypes.guess_type(image_name)[0] or "image/jpeg"
    return Response(content=data, media_type=media_type)


@router.get("/{doc_id}/file")
def get_document_file(
    doc_id: int,
    download: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    storage: StorageService = Depends(get_storage),
):
    """原始文档在线预览/下载：默认 inline 浏览器预览，download=1 走附件下载"""
    from urllib.parse import quote

    doc = db.query(Document).filter(Document.id == doc_id).first()
    if doc is None or not can_access_doc(user, doc):
        raise HTTPException(status_code=404, detail="文档不存在")
    try:
        data = storage.download_file(doc.file_path)
    except Exception as exc:
        raise HTTPException(status_code=404, detail="文件不存在") from exc
    media_type = mimetypes.guess_type(doc.file_name or "")[0] or "application/pdf"
    disposition = "attachment" if download else "inline"
    audit_record(
        db, user.username, "download" if download else "preview", "document", doc_id,
        {"file_name": doc.file_name},
    )
    filename = quote(doc.file_name or "document.pdf")
    return Response(
        content=data,
        media_type=media_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{filename}"
        },
    )


@router.post("/{doc_id}/approve", response_model=DocumentOut)
def approve_document_review(
    doc_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """审核通过：文档发布并设定下次复核日期"""
    from app.services.lifecycle import approve_document

    doc = db.query(Document).filter(Document.id == doc_id).first()
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    if doc.status == DocumentStatus.FAILED:
        raise HTTPException(status_code=400, detail="解析失败的文档无法发布")
    approve_document(db, doc)
    audit_record(db, admin.username, "approve", "document", doc_id)
    db.refresh(doc)
    return _doc_to_out(doc, latest_report(db, doc.id))


@router.post("/{doc_id}/reject", response_model=DocumentOut)
def reject_document_review(
    doc_id: int,
    note: str = "",
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """审核驳回：退回待修正并记录审核意见"""
    from app.services.lifecycle import reject_document

    doc = db.query(Document).filter(Document.id == doc_id).first()
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    reject_document(db, doc, note)
    audit_record(db, admin.username, "reject", "document", doc_id, {"note": note[:200]})
    db.refresh(doc)
    return _doc_to_out(doc, latest_report(db, doc.id))


@router.post("/{doc_id}/obsolete", response_model=DocumentOut)
def mark_document_obsolete(
    doc_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """标记文档作废（人工判定，自动重算不改写作废状态）"""
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    doc.version_state = "obsolete"
    db.commit()
    refresh_version_states(db, doc.standard_no)
    audit_record(db, admin.username, "obsolete", "document", doc_id)
    db.refresh(doc)
    return _doc_to_out(doc)


@router.post("/{doc_id}/restore", response_model=DocumentOut)
def restore_document_version(
    doc_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """取消作废：由版本规则自动重算为现行/历史版本"""
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    doc.version_state = "current"
    db.commit()
    refresh_version_states(db, doc.standard_no)
    audit_record(db, admin.username, "restore", "document", doc_id)
    db.refresh(doc)
    return _doc_to_out(doc)


@router.delete("/{doc_id}")
def delete_document(
    doc_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    storage: StorageService = Depends(get_storage),
):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if doc is None or not can_access(user, doc.permission_tags):
        raise HTTPException(status_code=404, detail="文档不存在")

    # 删除 MinIO 文件
    if doc.file_path:
        storage.delete_file(doc.file_path)
    if doc.parse_result_path:
        storage.delete_file(doc.parse_result_path)
    # 删除解析产物图片（parsed/{id}/images/）
    storage.delete_prefix(f"parsed/{doc_id}/images/")

    audit_record(db, user.username, "delete", "document", doc_id, {"title": doc.title})
    standard_no = doc.standard_no
    # 删除文档记录（级联删除 Chunks）
    db.delete(doc)
    db.commit()

    # 删除后重算该标准的版本状态（替代关系可能变化）
    refresh_version_states(db, standard_no)

    return {"message": "文档已删除", "id": doc_id}
