"""权限标签：归一化与可见性判断（AGENTS.md 原则「权限前置」）

规则：
- 文档无权限标签 = 公开，所有登录用户可见
- 管理员可见全部文档
- 其余情况：用户标签与文档标签有交集才可见
"""
from sqlalchemy.orm import Session

from app.models import Document, User, UserRole


def normalize_tags(value) -> set[str]:
    """权限标签归一化：list[str] / dict（取真值键）/ None → 小写标签集合"""
    if not value:
        return set()
    if isinstance(value, dict):
        items = [k for k, v in value.items() if v]
    elif isinstance(value, (list, tuple, set)):
        items = list(value)
    else:
        items = [value]
    return {str(t).strip().lower() for t in items if str(t).strip()}


def user_tags(user: User | None) -> set[str]:
    return normalize_tags(getattr(user, "permission_tags", None))


def can_access(user: User | None, permission_tags) -> bool:
    """判断用户是否可见带指定权限标签的文档"""
    if user is not None and getattr(user, "role", None) == UserRole.ADMIN:
        return True
    doc_tags = normalize_tags(permission_tags)
    if not doc_tags:
        return True
    if user is None:
        return False
    return bool(user_tags(user) & doc_tags)


def visible_document_ids(db: Session, user: User | None) -> list[int] | None:
    """用户可见的文档 ID 列表；None 表示不受限（管理员）"""
    if user is not None and getattr(user, "role", None) == UserRole.ADMIN:
        return None
    rows = db.query(Document.id, Document.permission_tags).all()
    return [row.id for row in rows if can_access(user, row.permission_tags)]
