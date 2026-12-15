"""管理端路由: 系统配置 CRUD、用户列表"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_config_store, require_admin
from app.database import get_db
from app.models import User, UserRole
from app.schemas import (
    ConfigBatchUpdate,
    ConfigItem,
    ConfigUpdate,
    ConnectionTestRequest,
    ConnectionTestResult,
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


@router.get("/review-due")
def list_review_due(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    """已到复核日期的文档 ID 列表（定期复核提醒）"""
    from app.services.lifecycle import review_due_ids

    return {"document_ids": review_due_ids(db)}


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
