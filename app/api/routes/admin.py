"""管理端路由: 系统配置 CRUD、用户列表"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import get_config_store, require_admin
from app.database import get_db
from app.models import Department, Document, User, UserRole
from app.schemas import (
    ConfigBatchUpdate,
    ConfigItem,
    ConfigUpdate,
    ConnectionTestRequest,
    ConnectionTestResult,
    UserCreate,
    UserOut,
    UserUpdate,
)
from app.services.config_store import ConfigStore

router = APIRouter(prefix="/api/admin", tags=["admin"])

SECRET_MASK = "****"


def _to_config_item(cfg: dict) -> ConfigItem:
    value = SECRET_MASK if cfg["is_secret"] else cfg["value"]
    return ConfigItem(
        key=cfg["key"],
        value=value,
        category=cfg["category"],
        description=cfg["description"],
        is_secret=cfg["is_secret"],
    )


def _find_config(store: ConfigStore, key: str) -> ConfigItem:
    for item in store.get_all():
        if item["key"] == key:
            return _to_config_item(item)
    raise HTTPException(status_code=404, detail=f"配置项不存在: {key}")


@router.get("/config", response_model=list[ConfigItem])
def list_configs(
    store: ConfigStore = Depends(get_config_store),
    admin: User = Depends(require_admin),
):
    return [_to_config_item(item) for item in store.get_all()]


@router.put("/config/{key}", response_model=ConfigItem)
def update_config(
    key: str,
    body: ConfigUpdate,
    db: Session = Depends(get_db),
    store: ConfigStore = Depends(get_config_store),
    admin: User = Depends(require_admin),
):
    store.set(key, body.value)
    from app.services.audit import record as audit_record

    audit_record(db, admin.username, "config_change", "config", key, {"value": body.value})
    return _find_config(store, key)


@router.put("/config")
def update_config_batch(
    body: ConfigBatchUpdate,
    db: Session = Depends(get_db),
    store: ConfigStore = Depends(get_config_store),
    admin: User = Depends(require_admin),
):
    store.set_batch(body.items)
    from app.services.audit import record as audit_record

    audit_record(db, admin.username, "config_change", "config", None, {"keys": list(body.items)})
    return {"updated": len(body.items)}


def _integration_test(provider: str, settings) -> dict:
    """OA/钉钉集成连通性：校验配置完整性 + 地址可达性（正式联调在集成批次）"""
    import time

    import httpx

    if provider == "oa":
        name, enabled, base = "泛微 OA", settings.oa_enabled, settings.oa_api_base
        ident, secret = settings.oa_app_id, settings.oa_app_secret
        ident_name = "AppID"
    else:
        name, enabled, base = "钉钉", settings.dingtalk_enabled, ""
        ident, secret = settings.dingtalk_app_key, settings.dingtalk_app_secret
        ident_name = "AppKey"
    missing = []
    if not base and provider == "oa":
        missing.append("oa_api_base")
    if not ident:
        missing.append(ident_name)
    if not secret:
        missing.append("AppSecret")
    if missing:
        return {
            "success": False,
            "message": f"{name} 集成未就绪：缺少 {', '.join(missing)}",
            "latency_ms": 0,
            "detail": {"missing": missing, "enabled": bool(enabled)},
        }
    if provider != "oa":
        return {
            "success": True,
            "message": f"{name} 配置完整（AppKey/AgentId 已填），接口联调将在集成批次启用",
            "latency_ms": 0,
            "detail": {"enabled": bool(enabled)},
        }
    start = time.perf_counter()
    try:
        resp = httpx.get(base, timeout=8)
        latency = int((time.perf_counter() - start) * 1000)
        return {
            "success": True,
            "message": f"{name} 地址可达（HTTP {resp.status_code}，{latency} ms），接口联调将在集成批次启用",
            "latency_ms": latency,
            "detail": {"base": base, "enabled": bool(enabled)},
        }
    except Exception as exc:
        return {
            "success": False,
            "message": f"{name} 连接失败：{str(exc)[:120]}",
            "latency_ms": int((time.perf_counter() - start) * 1000),
            "detail": {"base": base, "error": str(exc)[:300]},
        }


@router.post("/config/test-connection", response_model=ConnectionTestResult)
def test_connection(
    body: ConnectionTestRequest,
    store: ConfigStore = Depends(get_config_store),
    admin: User = Depends(require_admin),
):
    """模型配置连接测试：按当前配置实测 LLM / Embedding 连通性。

    body.values 中的键值会临时覆盖已保存配置（便于保存前先验证），
    实测内容包括 API 地址、API Key 与模型名；Embedding 还会校验向量维度。
    """
    provider = (body.provider or "").strip().lower()
    if provider not in ("llm", "embedding", "mineru", "rerank", "oa", "dingtalk"):
        raise HTTPException(status_code=422, detail="provider 仅支持 llm / embedding / mineru / rerank / oa / dingtalk")

    try:
        settings = store.get_settings(overrides=body.values)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if provider == "llm":
        from app.services.llm import LLMService

        result = LLMService(settings=settings).test_connection()
    elif provider == "embedding":
        from app.services.embedding import EmbeddingService

        result = EmbeddingService(settings=settings).test_connection()
    elif provider == "mineru":
        from app.services.mineru_api import MinerUApiService

        result = MinerUApiService(settings=settings).test_connection()
    elif provider == "rerank":
        from app.services.rerank import RerankService

        result = RerankService(settings=settings).test_connection()
    else:
        result = _integration_test(provider, settings)

    return ConnectionTestResult(provider=provider, **result)


@router.get("/users", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    users = db.query(User).order_by(User.id).all()
    return [UserOut.model_validate(u) for u in users]



# ---------------- 运营看板 ----------------


@router.get("/dashboard")
def get_dashboard(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """运营看板：文档处理量、问答次数、无答案率、高频问题、待审核与预警"""
    from datetime import datetime, timedelta

    from app.models import BadCase, Conversation, KnowledgeCard, Message

    now = datetime.utcnow()
    d7 = now - timedelta(days=7)

    def count(query):
        return query.count()

    # 文档处理量
    doc_total = db.query(Document).count()
    status_rows = db.query(Document.status, func.count(Document.id)).group_by(Document.status).all()
    status_map = {str(s.value if s else "none"): c for s, c in status_rows}
    uploads_7d = db.query(Document).filter(Document.created_at >= d7).count()

    # 问答次数与无答案率
    conv_total = db.query(Conversation).count()
    q_total = db.query(Message).filter(Message.role == "user").count()
    q_7d = db.query(Message).filter(Message.role == "user", Message.created_at >= d7).count()
    q_today = db.query(Message).filter(Message.role == "user", Message.created_at >= now - timedelta(days=1)).count()
    no_answer = db.query(Message).filter(Message.role == "assistant", Message.content.like("未找到相关%")).count()
    ans_total = db.query(Message).filter(Message.role == "assistant").count()
    rate = round(no_answer / ans_total, 4) if ans_total else 0.0

    # 待审核与预警
    review_pending = db.query(Document).filter(Document.review_state == "pending").count()
    review_due = len(__import__("app.services.lifecycle", fromlist=["review_due_ids"]).review_due_ids(db))
    cards_draft = db.query(KnowledgeCard).filter(KnowledgeCard.status == "draft").count()
    ver_rows = db.query(Document.version_state, func.count(Document.id)).group_by(Document.version_state).all()
    ver_map = {str(s or "current"): c for s, c in ver_rows}

    # 用户活跃度
    users_total = db.query(User).count()
    admins = db.query(User).filter(User.role == UserRole.ADMIN).count()
    conv_rows = db.query(Conversation.user_id).filter(Conversation.created_at >= d7).distinct().all()
    active_7d = len({r[0] for r in conv_rows})

    # 高频问题（按问题文本聚合计数）
    q_rows = (
        db.query(Message.content, func.count(Message.id))
        .filter(Message.role == "user")
        .group_by(Message.content)
        .order_by(func.count(Message.id).desc())
        .limit(10)
        .all()
    )
    recent = (
        db.query(Message.content)
        .filter(Message.role == "user")
        .order_by(Message.id.desc())
        .limit(10)
        .all()
    )

    return {
        "documents": {"total": doc_total, "uploads_7d": uploads_7d, "status": status_map},
        "questions": {
            "conversations": conv_total, "total": q_total, "last_7d": q_7d, "last_24h": q_today,
            "no_answer": no_answer, "no_answer_rate": rate,
        },
        "pending": {"review_pending": review_pending, "review_due": review_due, "cards_draft": cards_draft},
        "versions": ver_map,
        "users": {"total": users_total, "admins": admins, "active_7d": active_7d},
        "bad_cases": {"open": db.query(BadCase).filter(BadCase.status == "open").count(), "total": db.query(BadCase).count()},
        "top_questions": [{"q": (q[:80] or ""), "count": c} for q, c in q_rows],
        "recent_questions": [(r[0][:80] or "") for r in recent],
    }

BAD_CASE_STATUSES = ("open", "analyzed", "resolved", "dismissed")


@router.get("/bad-cases")
def list_bad_cases(
    status: str = "",
    limit: int = 50,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """bad case 台账（可按状态过滤）"""
    from app.models import BadCase

    query = db.query(BadCase)
    if status:
        query = query.filter(BadCase.status == status)
    rows = query.order_by(BadCase.id.desc()).limit(min(limit, 200)).all()
    return [
        {
            "id": c.id,
            "conversation_id": c.conversation_id,
            "question": c.question,
            "answer": (c.answer or "")[:400],
            "reason": c.reason,
            "note": c.note,
            "status": c.status,
            "created_by": c.created_by,
            "handled_by": c.handled_by,
            "created_at": c.created_at,
        }
        for c in rows
    ]


@router.put("/bad-cases/{case_id}")
def update_bad_case(
    case_id: int,
    body: dict,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """更新 bad case 状态与根因备注（闭环流转）"""
    from app.models import BadCase

    case = db.query(BadCase).filter(BadCase.id == case_id).first()
    if case is None:
        raise HTTPException(status_code=404, detail="bad case 不存在")
    status = str(body.get("status") or "")
    if status and status not in BAD_CASE_STATUSES:
        raise HTTPException(status_code=422, detail="status 仅支持 open/analyzed/resolved/dismissed")
    if status:
        case.status = status
        case.handled_by = admin.username
        from datetime import datetime

        case.handled_at = datetime.utcnow()
    if "note" in body:
        case.note = str(body.get("note") or "")[:2000]
    db.commit()
    return {"id": case.id, "status": case.status, "note": case.note}


INTEGRATION_FIELDS = {
    "dingtalk": [
        ("dingtalk_enabled", "enabled", False),
        ("dingtalk_app_key", "app_key", ""),
        ("dingtalk_app_secret", "app_secret", ""),
        ("dingtalk_agent_id", "agent_id", ""),
        ("dingtalk_seed_userids", "seed_userids", ""),
    ],
    "oa": [
        ("oa_enabled", "enabled", False),
        ("oa_api_base", "api_base", ""),
        ("oa_app_id", "app_id", ""),
        ("oa_app_secret", "app_secret", ""),
    ],
}


@router.get("/integration")
def get_integration_config(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """集成连接配置（钉钉/泛微 OA），密钥脱敏回显"""
    from app.services.config_store import ConfigStore

    store = ConfigStore(db)
    result = {}
    for group, fields in INTEGRATION_FIELDS.items():
        values = {}
        for key, name, default in fields:
            value = store.get(key, None)
            value = default if value is None else value
            if name.endswith("secret") and value:
                value = SECRET_MASK
            values[name] = value
        result[group] = values
    return result


@router.post("/integration")
def update_integration_config(
    body: dict,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """保存集成配置（密钥留空表示不修改）"""
    from app.services.audit import record as audit_record
    from app.services.config_store import ConfigStore

    group = str(body.get("group") or "")
    if group not in INTEGRATION_FIELDS:
        raise HTTPException(status_code=422, detail="group 仅支持 dingtalk / oa")
    values = body.get("values") or {}
    store = ConfigStore(db)
    saved = []
    for key, name, default in INTEGRATION_FIELDS[group]:
        if name not in values:
            continue
        value = values[name]
        if name.endswith("secret") and (value in (None, "", SECRET_MASK)):
            continue
        store.set(key, str(value))
        saved.append(name)
    audit_record(db, admin.username, "config_change", "integration", group, {"fields": saved})
    return {"group": group, "updated": saved}


@router.post("/integration/dingtalk/test")
def test_dingtalk(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """钉钉连接测试（gettoken 实测）"""
    from app.services.config_store import ConfigStore
    from app.services.dingtalk import DingTalkService

    return DingTalkService(settings=ConfigStore(db).get_settings()).test_connection()


@router.post("/integration/dingtalk/sync-users")
def sync_dingtalk_users(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """钉钉通讯录同步：按工号（userid）建立/更新本地账号"""
    from app.services.audit import record as audit_record
    from app.services.config_store import ConfigStore
    from app.services.dingtalk import DingTalkService, sync_depts_to_local, sync_users_to_local

    settings = ConfigStore(db).get_settings()
    service = DingTalkService(settings=settings)
    if not service.enabled:
        raise HTTPException(status_code=400, detail="钉钉集成未启用")
    seeds = [s.strip() for s in str(settings.dingtalk_seed_userids or "").split(",") if s.strip()]
    try:
        users = service.get_users(seed_userids=seeds)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"钉钉通讯录拉取失败: {exc}") from exc
    dept_ids: list[int] = []
    for u in users:
        for d in u.get("dept_ids") or []:
            dept_ids.append(int(d))
    dept_result = sync_depts_to_local(db, service.get_depts_info(dept_ids))
    result = sync_users_to_local(db, users)
    result["depts"] = dept_result
    audit_record(db, admin.username, "permission_change", "dingtalk", None, {"sync": result})
    return result


@router.post("/integration/dingtalk/notice")
def send_dingtalk_notice(
    body: dict,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """发送钉钉工作通知（联调/运营推送用）"""
    from app.services.config_store import ConfigStore
    from app.services.dingtalk import DingTalkError, DingTalkService

    userids = [str(u).strip() for u in (body.get("userids") or []) if str(u).strip()]
    title = str(body.get("title") or "知识库通知")
    text = str(body.get("text") or "")
    if not userids or not text:
        raise HTTPException(status_code=422, detail="userids 与 text 必填")
    service = DingTalkService(settings=ConfigStore(db).get_settings())
    try:
        result = service.send_work_notice(userids, title, text, body.get("url") or None)
    except DingTalkError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return result


@router.get("/review-due")
def list_review_due(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """已到复核日期的文档 ID 列表（定期复核提醒）"""
    from app.services.lifecycle import review_due_ids

    return {"document_ids": review_due_ids(db)}



# ---------------- 部门管理 ----------------


@router.get("/departments")
def list_departments(db: Session = Depends(get_db), admin: User = Depends(require_admin)):
    """部门列表（含成员数），前端组树展示"""
    from sqlalchemy import func

    counts = dict(db.query(User.department_id, func.count(User.id)).group_by(User.department_id).all())
    rows = db.query(Department).order_by(Department.sort_order, Department.id).all()
    return [
        {
            "id": d.id, "name": d.name, "code": d.code, "parent_id": d.parent_id,
            "description": d.description, "sort_order": d.sort_order,
            "user_count": counts.get(d.id, 0),
        }
        for d in rows
    ]


@router.post("/departments")
def create_department(
    body: dict,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """新建部门（code 唯一，parent_id 构建树）"""
    name = str(body.get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="部门名称必填")
    code = str(body.get("code") or "").strip() or None
    if code and db.query(Department).filter(Department.code == code).first():
        raise HTTPException(status_code=409, detail="部门编码已存在")
    parent_id = body.get("parent_id")
    if parent_id is not None and db.query(Department).filter(Department.id == parent_id).first() is None:
        raise HTTPException(status_code=422, detail="上级部门不存在")
    dept = Department(
        name=name,
        code=code,
        parent_id=parent_id,
        description=(body.get("description") or "").strip() or None,
        sort_order=int(body.get("sort_order") or 0),
    )
    db.add(dept)
    db.commit()
    db.refresh(dept)
    from app.services.audit import record as audit_record

    audit_record(db, admin.username, "permission_change", "department", dept.id, {"name": name})
    return {"id": dept.id, "name": dept.name, "code": dept.code, "parent_id": dept.parent_id}


@router.put("/departments/{dept_id}")
def update_department(
    dept_id: int,
    body: dict,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """更新部门（上级不允许指向自己或自己的下级）"""
    dept = db.query(Department).filter(Department.id == dept_id).first()
    if dept is None:
        raise HTTPException(status_code=404, detail="部门不存在")
    if "name" in body:
        dept.name = str(body["name"]).strip() or dept.name
    if "code" in body:
        code = str(body["code"] or "").strip()
        if code and db.query(Department).filter(Department.code == code, Department.id != dept_id).first():
            raise HTTPException(status_code=409, detail="部门编码已存在")
        dept.code = code or None
    if "description" in body:
        dept.description = str(body["description"] or "").strip() or None
    if "sort_order" in body:
        dept.sort_order = int(body["sort_order"] or 0)
    if "parent_id" in body:
        parent_id = body["parent_id"]
        if parent_id is not None:
            parent_id = int(parent_id)
            if parent_id == dept_id:
                raise HTTPException(status_code=422, detail="上级部门不能是自己")
            cursor = db.query(Department).filter(Department.id == parent_id).first()
            while cursor is not None:
                if cursor.id == dept_id:
                    raise HTTPException(status_code=422, detail="上级部门不能是自己的下级")
                cursor = db.query(Department).filter(Department.id == cursor.parent_id).first() if cursor.parent_id else None
        dept.parent_id = parent_id
    db.commit()
    return {"id": dept.id, "name": dept.name, "code": dept.code, "parent_id": dept.parent_id}


@router.delete("/departments/{dept_id}")
def delete_department(
    dept_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """删除部门：存在子部门或成员时拒绝"""
    dept = db.query(Department).filter(Department.id == dept_id).first()
    if dept is None:
        raise HTTPException(status_code=404, detail="部门不存在")
    children = db.query(Department).filter(Department.parent_id == dept_id).count()
    members = db.query(User).filter(User.department_id == dept_id).count()
    if children or members:
        raise HTTPException(status_code=409, detail=f"该部门下还有 {children} 个子部门、{members} 名成员，不能删除")
    db.delete(dept)
    db.commit()
    return {"deleted": True, "id": dept_id}

@router.get("/audit-logs")
def list_audit_logs(
    action: str | None = None,
    username: str | None = None,
    resource_id: str | None = None,
    skip: int = 0,
    limit: int = 50,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """审计日志查询（合规追溯）"""
    from app.services.audit import list_logs

    logs = list_logs(
        db, action=action, username=username, resource_id=resource_id, skip=skip, limit=limit
    )
    return [
        {
            "id": log.id,
            "username": log.username,
            "action": log.action,
            "resource_type": log.resource_type,
            "resource_id": log.resource_id,
            "detail": log.detail,
            "ip": log.ip,
            "created_at": log.created_at,
        }
        for log in logs
    ]



# ---------------- 用户管理 ----------------


@router.post("/users", response_model=UserOut)
def create_user(
    body: UserCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """管理员创建用户"""
    import re as _re

    from app.services.auth import auth_server

    if not _re.fullmatch(r"[a-zA-Z0-9_]{2,64}", body.username or ""):
        raise HTTPException(status_code=422, detail="用户名需为 2-64 位字母/数字/下划线")
    if not body.password or len(body.password) < 6:
        raise HTTPException(status_code=422, detail="密码至少 6 位")
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status_code=409, detail="用户名已存在")
    try:
        role = UserRole(body.role)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="role 仅支持 admin / user") from exc
    user = User(
        username=body.username,
        password_hash=auth_server.hash_password(body.password),
        display_name=body.display_name,
        role=role,
        employee_no=body.employee_no,
        department_id=body.department_id,
        position=body.position,
        permission_tags=sorted({t.strip().lower() for t in (body.permission_tags or []) if t.strip()}),
        domain_access=sorted({d.strip().lower() for d in (body.domain_access or []) if d.strip()}),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    from app.services.audit import record as audit_record

    audit_record(db, admin.username, "permission_change", "user", user.id, {"action": "create", "username": user.username})
    return UserOut.model_validate(user)


@router.post("/users/{user_id}/reset-password")
def reset_user_password(
    user_id: int,
    body: dict,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """重置用户密码"""
    from app.services.auth import auth_server

    password = str(body.get("password") or "")
    if len(password) < 6:
        raise HTTPException(status_code=422, detail="密码至少 6 位")
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    user.password_hash = auth_server.hash_password(password)
    db.commit()
    from app.services.audit import record as audit_record

    audit_record(db, admin.username, "permission_change", "user", user_id, {"action": "reset_password"})
    return {"reset": True, "user_id": user_id}


@router.post("/users/{user_id}/toggle-active")
def toggle_user_active(
    user_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """启用/停用用户（停用后无法登录）"""
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    user.is_active = not user.is_active
    db.commit()
    from app.services.audit import record as audit_record

    audit_record(db, admin.username, "permission_change", "user", user_id, {"action": "toggle_active", "is_active": user.is_active})
    return UserOut.model_validate(user)

@router.put("/users/{user_id}", response_model=UserOut)
def update_user(
    user_id: int,
    body: UserUpdate,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """维护用户组织字段、文档域授权与权限标签（OA 组织同步的接口落点）"""
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    if body.department_id is not None:
        if body.department_id and db.query(Department).filter(Department.id == body.department_id).first() is None:
            raise HTTPException(status_code=422, detail="部门不存在")
        user.department_id = body.department_id or None
    for field in ("employee_no", "department", "position"):
        value = getattr(body, field)
        if value is not None:
            setattr(user, field, value)
    if body.domain_access is not None:
        user.domain_access = sorted({d.strip().lower() for d in body.domain_access if d.strip()})
    if body.permission_tags is not None:
        user.permission_tags = sorted({t.strip().lower() for t in body.permission_tags if t.strip()})
    if body.role is not None:
        try:
            user.role = UserRole(body.role)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="role 仅支持 admin / user") from exc
    db.commit()
    db.refresh(user)
    from app.services.audit import record as audit_record

    audit_record(
        db, admin.username, "permission_change", "user", user_id,
        {"fields": body.model_dump(exclude_none=True)},
    )
    return UserOut.model_validate(user)
