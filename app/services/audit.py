"""审计服务：全链路操作留痕（记录失败不影响业务）"""
import logging

from sqlalchemy.orm import Session

from app.models import AuditLog

logger = logging.getLogger(__name__)

# 审计动作清单（模块 4.1）
ACTIONS = (
    "login", "upload", "preview", "download", "delete", "query",
    "export", "obsolete", "restore", "quality_check", "generate_cards",
    "permission_change", "config_change",
)


def record(
    db: Session,
    username: str,
    action: str,
    resource_type: str | None = None,
    resource_id: str | int | None = None,
    detail: dict | None = None,
    ip: str | None = None,
) -> None:
    """写入一条审计记录；任何失败仅告警，绝不影响业务流程"""
    try:
        db.add(
            AuditLog(
                username=str(username or "anonymous"),
                action=action,
                resource_type=resource_type,
                resource_id=str(resource_id) if resource_id is not None else None,
                detail=detail,
                ip=ip,
            )
        )
        db.commit()
    except Exception as exc:
        logger.warning("审计记录失败（不影响业务）: %s", exc)
        try:
            db.rollback()
        except Exception:
            pass


def list_logs(
    db: Session,
    action: str | None = None,
    username: str | None = None,
    resource_id: str | None = None,
    skip: int = 0,
    limit: int = 50,
) -> list[AuditLog]:
    query = db.query(AuditLog)
    if action:
        query = query.filter(AuditLog.action == action)
    if username:
        query = query.filter(AuditLog.username == username)
    if resource_id:
        query = query.filter(AuditLog.resource_id == str(resource_id))
    return query.order_by(AuditLog.id.desc()).offset(skip).limit(limit).all()
