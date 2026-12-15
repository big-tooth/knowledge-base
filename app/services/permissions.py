"""权限模型 v2.0：RBAC + 文档域 ACL + 操作级权限（AGENTS.md 原则「权限前置」）

规则：
- 文档域隔离：iso / admin_system（行政制度）/ dept_rule（部门规章）；
  用户 domain_access 为空 = 全部域可见，否则按域授权
- 文档无权限标签 = 公开，所有登录用户可见
- 管理员可见全部文档
- 其余情况：用户标签与文档标签有交集才可见
- 操作级权限（preview/query/download/edit）：按文档域默认值 + 文档 ops_mask 覆盖；
  行政制度/部门规章默认只读（预览+问答，禁下载/编辑）
"""
from sqlalchemy.orm import Session

from app.models import Document, User, UserRole

DOMAIN_ISO = "iso"
DOMAIN_ADMIN_SYSTEM = "admin_system"
DOMAIN_DEPT_RULE = "dept_rule"

OPERATIONS = ("preview", "query", "download", "edit")

# 文档域默认操作权限（ops_mask 可按文档覆盖）
DOMAIN_OPS = {
    DOMAIN_ISO: {"preview": True, "query": True, "download": True, "edit": True},
    DOMAIN_ADMIN_SYSTEM: {"preview": True, "query": True, "download": False, "edit": False},
    DOMAIN_DEPT_RULE: {"preview": True, "query": True, "download": False, "edit": False},
}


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


def doc_domain(doc) -> str:
    return (getattr(doc, "doc_domain", None) or DOMAIN_ISO).strip().lower()


def effective_ops(doc) -> dict:
    """文档生效操作权限：域默认值 + 文档 ops_mask 覆盖"""
    ops = dict(DOMAIN_OPS.get(doc_domain(doc), DOMAIN_OPS[DOMAIN_ISO]))
    override = getattr(doc, "ops_mask", None)
    if isinstance(override, dict):
        for op in OPERATIONS:
            if op in override:
                ops[op] = bool(override[op])
    return ops


def domain_allowed(user: User | None, domain: str) -> bool:
    """用户是否可访问该文档域（domain_access 为空 = 全部域）"""
    if user is not None and getattr(user, "role", None) == UserRole.ADMIN:
        return True
    access = normalize_tags(getattr(user, "domain_access", None)) if user is not None else set()
    if not access:
        return True
    return domain.strip().lower() in access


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


def can_access_doc(user: User | None, doc) -> bool:
    """文档可见性 = 文档域授权 + 权限标签交集"""
    if user is not None and getattr(user, "role", None) == UserRole.ADMIN:
        return True
    if not domain_allowed(user, doc_domain(doc)):
        return False
    return can_access(user, getattr(doc, "permission_tags", None))


def can(user: User | None, doc, op: str) -> bool:
    """文档操作权限：可见 + 对应操作开关（管理员全通）"""
    if user is not None and getattr(user, "role", None) == UserRole.ADMIN:
        return True
    if not can_access_doc(user, doc):
        return False
    return bool(effective_ops(doc).get(op, False))


def visible_document_ids(
    db: Session, user: User | None, op: str | None = None
) -> list[int] | None:
    """用户可见的文档 ID 列表；op 非空时同时要求该操作权限；None = 不受限（管理员）"""
    if user is not None and getattr(user, "role", None) == UserRole.ADMIN:
        return None
    rows = db.query(Document).all()
    ids = []
    for row in rows:
        if not can_access_doc(user, row):
            continue
        if op and not effective_ops(row).get(op, False):
            continue
        ids.append(row.id)
    return ids
