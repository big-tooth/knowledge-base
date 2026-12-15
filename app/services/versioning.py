"""标准版本管理：多版本归档、现行/历史/作废状态与替代关系

规则：
- 同一标准号（归一化后）的全部版本中，版本号最大且未作废者为「现行」；
- 其余自动标为「历史版本」，superseded_by_id 指向比它更新的最近版本；
- 「作废」为人工标记，自动重算不改写作废状态。
"""
import re

from sqlalchemy.orm import Session

from app.models import Document


def normalize_standard_no(standard_no: str | None) -> str:
    """标准号归一化：剥离尾部年份，去空白与斜杠转大写（GB/T 12220 ≈ GB T 12220）"""
    text = (standard_no or "").strip().upper()
    text = re.sub(r"[-_]\d{4}\s*$", "", text)  # 仅剥离连字符后的年份，保护 GB 26640/ISO 9001 等编号
    return re.sub(r"[\s/]+", "", text)


def doc_version(doc) -> str:
    """文档的有效版本：优先显式 version 字段，否则取标准号尾部年份"""
    explicit = (getattr(doc, "version", None) or "").strip()
    if explicit:
        return explicit
    match = re.search(
        r"[-_](\d{4})$", (getattr(doc, "standard_no", None) or "").strip().upper()
    )
    return match.group(1) if match else ""


def version_key(version: str | None) -> tuple:
    """版本比较键：提取数字段序列比较（2011 < 2015），无数字按字面排"""
    text = (version or "").strip()
    nums = tuple(int(x) for x in re.findall(r"\d+", text))
    if nums:
        return (1, nums)
    return (0, text.lower())


def refresh_version_states(db: Session, standard_no: str | None) -> None:
    """按标准号重算版本状态与替代关系（幂等）"""
    target = normalize_standard_no(standard_no)
    if not target:
        return
    docs = [
        d
        for d in db.query(Document).all()
        if normalize_standard_no(d.standard_no) == target
    ]
    if not docs:
        return
    docs.sort(key=lambda d: (version_key(doc_version(d)), d.id))

    # 现行版本 = 版本号最大的非作废文档
    current = None
    for doc in reversed(docs):
        if doc.version_state != "obsolete":
            current = doc
            break

    for doc in docs:
        if doc.version_state == "obsolete":
            continue
        if current is not None and doc.id == current.id:
            doc.version_state = "current"
            doc.superseded_by_id = None
        else:
            doc.version_state = "historical"
            newer = [x for x in docs if version_key(doc_version(x)) > version_key(doc_version(doc))]
            doc.superseded_by_id = newer[0].id if newer else None
    db.commit()
