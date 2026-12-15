"""智能问答路由: 提问、会话历史"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_retrieval_service
from app.api.deps import get_current_user
from app.database import get_db
from app.models import Conversation, Message, User
from app.services.permissions import visible_document_ids
from app.services.quality import searchable_document_ids
from app.schemas import ChatMessage, QueryRequest, QueryResponse
from app.services.retrieval import RetrievalService

router = APIRouter(prefix="/api", tags=["query"])


@router.post("/query", response_model=QueryResponse)
def query(
    request: QueryRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    retrieval_service: RetrievalService = Depends(get_retrieval_service),
):
    # 获取或创建会话
    if request.conversation_id:
        conv = db.query(Conversation).filter(Conversation.id == request.conversation_id).first()
        if conv is None:
            raise HTTPException(status_code=404, detail="会话不存在")
    else:
        # 以鉴权身份归属会话（request.user_id 仅作无鉴权兼容）
        owner_id = str(user.id) if user is not None else (request.user_id or "anonymous")
        conv = Conversation(user_id=owner_id, title=request.question[:100])
        db.add(conv)
        db.commit()
        db.refresh(conv)

    # 获取会话历史
    history_msgs = (
        db.query(Message)
        .filter(Message.conversation_id == conv.id)
        .order_by(Message.created_at)
        .all()
    )
    conversation_history = [
        {"role": m.role, "content": m.content} for m in history_msgs
    ]

    # 调用检索问答服务
    result = retrieval_service.answer_question(
        question=request.question,
        conversation_history=conversation_history,
        top_k=request.top_k,
        standard_filter=request.standard_filter,
        document_ids=searchable_document_ids(db, user),
        search_filters={
            "clause_no": request.clause_no,
            "chapter_range": request.chapter_range,
            "publish_from": request.publish_from,
            "publish_to": request.publish_to,
            "current_only": request.current_only,
        },
    )

    from app.services.audit import record as audit_record
    from app.services.config_store import ConfigStore
    from app.services.security import apply_sensitive_policy, load_sensitive_words

    app_settings = ConfigStore(db).get_settings()
    policy = apply_sensitive_policy(
        result.get("answer", ""),
        load_sensitive_words(app_settings.sensitive_words),
        app_settings.sensitive_action,
    )
    if policy["action_taken"] != "none":
        result["answer"] = policy["output"]

    audit_record(
        db, user.username, "query", "conversation", conv.id,
        {"question": request.question[:200], "sensitive_hits": policy["hits"][:5]},
    )

    # 保存用户消息和助手回复
    user_msg = Message(
        conversation_id=conv.id,
        role="user",
        content=request.question,
    )
    assistant_msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=result.get("answer", ""),
        citations=result.get("citations", []),
    )
    db.add(user_msg)
    db.add(assistant_msg)
    db.commit()

    return QueryResponse(
        answer=result.get("answer", ""),
        citations=result.get("citations", []),
        conversation_id=conv.id,
        confidence=result.get("confidence", 0.0),
        is_low_confidence=result.get("is_low_confidence", False),
        unverified_citations=result.get("unverified_citations", []),
        rewritten_query=result.get("rewritten_query"),
    )


@router.post("/bad-cases")
def report_bad_case(
    req: dict,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """用户标记回答有误（bad case 收集入口）"""
    from app.models import BadCase

    question = str(req.get("question") or "").strip()
    if not question:
        raise HTTPException(status_code=422, detail="question 必填")
    case = BadCase(
        conversation_id=req.get("conversation_id"),
        message_id=req.get("message_id"),
        question=question[:2000],
        answer=str(req.get("answer") or "")[:4000],
        reason=str(req.get("reason") or "other")[:32],
        note=str(req.get("note") or "")[:1000],
        created_by=user.username,
    )
    db.add(case)
    db.commit()
    db.refresh(case)
    return {"id": case.id, "status": case.status}


@router.get("/conversations")
def list_conversations(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """我的会话列表（个人中心问答历史）"""
    rows = (
        db.query(Conversation)
        .filter(Conversation.user_id == str(user.id))
        .order_by(Conversation.id.desc())
        .limit(50)
        .all()
    )
    return [
        {"id": c.id, "title": c.title, "created_at": c.created_at, "updated_at": c.created_at}
        for c in rows
    ]


@router.get("/conversations/{conv_id}/messages", response_model=list[ChatMessage])
def get_conversation_messages(conv_id: int, db: Session = Depends(get_db)):
    conv = db.query(Conversation).filter(Conversation.id == conv_id).first()
    if conv is None:
        raise HTTPException(status_code=404, detail="会话不存在")

    messages = (
        db.query(Message)
        .filter(Message.conversation_id == conv_id)
        .order_by(Message.created_at)
        .all()
    )
    return [
        ChatMessage(role=m.role, content=m.content, citations=m.citations or [])
        for m in messages
    ]
