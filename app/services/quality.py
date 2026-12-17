"""知识质检与治理 Agent（AGENTS.md 4.3）

规则校验（标准号/版本/发布日期/解析内容占比）→ 重复检测 → 时效性校验 →
自动分类打标签 → 生成质检报告；不通过的文档标记「待修正」并排除出检索。
"""
import re

from sqlalchemy.orm import Session

from app.models import Chunk, Document, DocumentStatus, QualityReport
from app.services.versioning import doc_version, normalize_standard_no

# ---- 规则引擎 ----

_STANDARD_NO_RE = re.compile(
    r"^(GB/?T?|ISO|IEC|EN|DIN|JIS|ANSI|ASME|ASTM|GJB|HB|JB|YD)[\s/T]*[\dA-Za-z.\-]+",
    re.IGNORECASE,
)

_CATEGORY_BY_PREFIX = [
    (("GB",), "国家标准"),
    (("ISO", "IEC"), "国际标准"),
    (("EN",), "欧洲标准"),
    (("DIN", "JIS", "ANSI", "ASME", "ASTM"), "国外行业标准"),
    (("GJB", "HB", "JB", "YD"), "行业/军用标准"),
]

_TOPIC_KEYWORDS = {
    "质量管理": ["质量管理体系", "质量管理", "不合格", "纠正措施", "内部审核"],
    "环境保护": ["环境管理", "环境影响", "排放", "污染", "废物"],
    "职业健康安全": ["职业健康", "安全生产", "危险源", "劳动保护"],
    "噪声与振动": ["噪声", "声压级", "振动", "隔声"],
    "阀门与管道": ["阀门", "阀体", "法兰", "管道", "管件"],
    "材料与热处理": ["材料", "热处理", "硬度", "拉伸", "金相"],
    "测量与试验": ["测量", "试验方法", "检验", "校准", "不确定度"],
    "能源管理": ["能源", "能耗", "节能"],
}

ERROR_DEDUCTION = 25
WARNING_DEDUCTION = 10
_MIN_TOKENS_ERROR = 100
_MIN_TOKENS_WARN = 500

# ---- 解析质量校验规则（模块 1.1） ----

_PAGE_NUM_LINE_RE = re.compile(r"^\s*[-–—]?\s*(?:page\s+)?\d{1,4}\s*[-–—]?\s*$", re.IGNORECASE)
_TABLE_SEP_RE = re.compile(r"^\s*\|[\s\-:|]+\|\s*$")


def _clause_tuples(chunks: list) -> list[tuple]:
    values = set()
    for c in chunks:
        raw = (getattr(c, "clause_no", None) or "").strip()
        parts = tuple(int(x) for x in raw.split(".") if x.isdigit())
        if parts:
            values.add(parts)
    return sorted(values)


def parse_quality_issues(doc, chunks: list) -> tuple[list[dict], dict]:
    """解析质量校验：页眉页脚残留、条款完整性、标准号一致性 + 指标统计"""
    issues: list[dict] = []

    def add(code: str, level: str, message: str) -> None:
        issues.append({"code": code, "level": level, "message": message})

    texts = [(getattr(c, "content", "") or "") for c in chunks]

    # 1. 页眉页脚残留：页码行 + 跨块重复短行
    page_lines = sum(
        1 for text in texts for line in text.splitlines() if _PAGE_NUM_LINE_RE.match(line)
    )
    short_counter: dict[str, int] = {}
    for text in texts:
        for line in set(l.strip() for l in text.splitlines()):
            if 0 < len(line) < 40:
                short_counter[line] = short_counter.get(line, 0) + 1
    repeated = sum(1 for n in short_counter.values() if n >= 5)
    residue = page_lines + repeated
    if residue > 2:
        add("W006", "warning", f"疑似页眉页脚残留（页码行 {page_lines} 处 / 跨块重复短行 {repeated} 条）")

    # 2. 条款完整性：同层级编号连续性
    clauses = _clause_tuples(chunks)
    missing: list[str] = []
    by_prefix: dict[tuple, list[int]] = {}
    for parts in clauses:
        if len(parts) >= 2:
            by_prefix.setdefault(parts[:-1], []).append(parts[-1])
    for prefix, children in by_prefix.items():
        children = sorted(set(children))
        for expect in range(children[0], children[-1] + 1):
            if expect not in children:
                missing.append(".".join(str(x) for x in (*prefix, expect)))
    if missing:
        add("W007", "warning", f"条款编号不连续，疑似解析缺失：{', '.join(missing[:5])}")

    # 3. 标准号一致性：正文应出现标准号（识别准确率校验）
    standard_no = (getattr(doc, "standard_no", None) or "").strip()
    joined = "".join(texts)
    if chunks and standard_no and normalize_standard_no(standard_no) not in normalize_standard_no(joined):
        add("W008", "warning", f"标准号「{standard_no}」未在正文出现，识别准确率存疑")

    metrics = {
        "tables": sum(1 for text in texts for line in text.splitlines() if _TABLE_SEP_RE.match(line)),
        "clause_count": len(clauses),
        "header_residue_lines": residue,
    }
    return issues, metrics


def classify_document(title: str, standard_no: str, content: str) -> tuple[str, list[str]]:
    """规则式自动分类：标准号前缀定分类域，关键词定主题标签"""
    prefix = re.sub(r"\s+", "", (standard_no or "").upper())
    category = "其他"
    for prefixes, name in _CATEGORY_BY_PREFIX:
        if any(prefix.startswith(p) for p in prefixes):
            category = name
            break
    text = (title or "") + " " + (content[:5000] or "")
    tags = [name for name, words in _TOPIC_KEYWORDS.items() if any(w in text for w in words)]
    return category, tags[:5]


def evaluate_document(doc, chunks: list, other_docs: list) -> dict:
    """纯函数质检：返回 {passed, score, issues, category, topic_tags}"""
    issues: list[dict] = []

    def add(code: str, level: str, message: str) -> None:
        issues.append({"code": code, "level": level, "message": message})

    # 1. 解析内容占比
    total_tokens = sum(int(getattr(c, "token_count", 0) or 0) for c in chunks)
    if not chunks or total_tokens < _MIN_TOKENS_ERROR:
        add("E001", "error", f"解析内容过少（{len(chunks)} 块 / {total_tokens} token），疑似解析失败或纯扫描件")
    elif total_tokens < _MIN_TOKENS_WARN:
        add("W001", "warning", f"解析内容偏少（{total_tokens} token），建议人工复核完整性")

    # 2. 标准号格式
    standard_no = (getattr(doc, "standard_no", None) or "").strip()
    if not standard_no:
        add("W002", "warning", "标准号缺失")
    elif not _STANDARD_NO_RE.match(standard_no):
        add("W002", "warning", f"标准号「{standard_no}」不符合常见格式（GB/ISO/IEC/EN…）")

    # 3. 版本与发布日期完整性
    if not doc_version(doc):
        add("W003", "warning", "版本信息缺失（version 字段为空且标准号无年份后缀）")
    if not (getattr(doc, "publish_date", None) or "").strip():
        add("W004", "warning", "发布日期缺失")

    # 4. 重复检测：同标准同版本已存在
    key = normalize_standard_no(standard_no)
    my_version = doc_version(doc)
    for other in other_docs:
        if normalize_standard_no(getattr(other, "standard_no", None)) != key:
            continue
        if my_version and doc_version(other) == my_version:
            title = getattr(other, "title", "") or other.id
            add("E002", "error", f"与文档「{title}」（ID {other.id}）同标准同版本，疑似重复上传")
            break

    # 5. 时效性校验
    if getattr(doc, "version_state", None) == "historical":
        add("W005", "warning", "该版本已有更新版本替代，属于历史版本")

    # 6-8. 解析质量校验（页眉残留/条款完整性/标准号一致性）
    parse_issues, metrics = parse_quality_issues(doc, chunks)
    issues.extend(parse_issues)

    # 评分
    score = 100
    for item in issues:
        score -= ERROR_DEDUCTION if item["level"] == "error" else WARNING_DEDUCTION
    score = max(0, min(100, score))
    passed = not any(item["level"] == "error" for item in issues)

    # 自动分类打标签
    content = "\n".join((getattr(c, "content", "") or "") for c in chunks)
    category, topic_tags = classify_document(getattr(doc, "title", "") or "", standard_no, content)
    return {
        "passed": passed,
        "score": score,
        "issues": issues,
        "category": category,
        "topic_tags": topic_tags,
        "metrics": metrics,
    }


def run_quality_check(db: Session, document_id: int) -> dict | None:
    """执行质检并落库；不通过的已发布文档标记「待修正」。返回报告 dict。"""
    doc = db.query(Document).filter(Document.id == document_id).first()
    if doc is None:
        return None
    chunks = db.query(Chunk).filter(Chunk.document_id == document_id).all()
    others = [d for d in db.query(Document).all() if d.id != document_id]
    result = evaluate_document(doc, chunks, others)

    report = QualityReport(
        document_id=document_id,
        passed=result["passed"],
        score=result["score"],
        issues=result["issues"],
    )
    db.add(report)

    # 自动分类打标签写入文档元数据
    meta = dict(doc.metadata_ or {})
    meta["quality_category"] = result["category"]
    meta["topic_tags"] = result["topic_tags"]
    meta["parse_metrics"] = result.get("metrics")
    doc.metadata_ = meta

    if not result["passed"] and doc.status == DocumentStatus.PUBLISHED:
        doc.status = DocumentStatus.NEEDS_REVIEW
    db.commit()
    return {**result, "id": report.id, "document_id": document_id}


def latest_report(db: Session, document_id: int) -> QualityReport | None:
    return (
        db.query(QualityReport)
        .filter(QualityReport.document_id == document_id)
        .order_by(QualityReport.id.desc())
        .first()
    )


def latest_reports(db: Session, document_ids: list[int]) -> dict[int, QualityReport]:
    """批量取各文档最新质检报告 {document_id: report}"""
    result: dict[int, QualityReport] = {}
    if not document_ids:
        return result
    rows = (
        db.query(QualityReport)
        .filter(QualityReport.document_id.in_(document_ids))
        .order_by(QualityReport.id.desc())
        .all()
    )
    for row in rows:
        result.setdefault(row.document_id, row)
    return result


def quality_failed_ids(db: Session) -> set[int]:
    """最新质检未通过的文档 ID 集合（检索排除用）"""
    rows = db.query(QualityReport.document_id).distinct().all()
    failed: set[int] = set()
    for (doc_id,) in rows:
        rep = latest_report(db, doc_id)
        if rep is not None and not rep.passed:
            failed.add(doc_id)
    return failed


def searchable_document_ids(db: Session, user) -> list[int]:
    """用户可检索的文档 ID：权限可见 + query 操作开启，且未被质检/审核/版本策略排除"""
    from app.services.permissions import visible_document_ids

    allowed = visible_document_ids(db, user, op="query")
    failed = quality_failed_ids(db)
    if allowed is None:
        allowed = [row.id for row in db.query(Document.id).all()]
    blocked = {
        row.id
        for row in db.query(Document.id, Document.review_state).all()
        if row.review_state in ("pending", "rejected")
    }
    # 版本策略：作废/历史版本默认不作为问答依据（后台 retrieval_exclude_versions 可配）
    try:
        from app.services.config_store import ConfigStore

        raw = getattr(ConfigStore(db).get_settings(), "retrieval_exclude_versions", "obsolete")
        exclude = {v.strip() for v in str(raw or "").split(",") if v.strip()}
    except Exception:
        exclude = {"obsolete"}
    if exclude:
        for row in db.query(Document.id, Document.version_state).all():
            if (row.version_state or "current") in exclude:
                blocked.add(row.id)
    return [i for i in allowed if i not in failed and i not in blocked]
