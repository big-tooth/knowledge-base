"""条款对比分析：同标准换版 / 跨标准条款差异（模块 1.3）"""
import difflib
import logging

from sqlalchemy.orm import Session

from app.models import Chunk, Document

logger = logging.getLogger(__name__)


def _clause_key(clause_no: str | None) -> tuple:
    parts = tuple(int(x) for x in (clause_no or "").split(".") if x.isdigit())
    return parts


def _index_chunks(chunks: list, clause_prefix: str | None) -> dict:
    result: dict[str, str] = {}
    for chunk in chunks:
        clause = (getattr(chunk, "clause_no", None) or "").strip()
        if not clause:
            continue
        if clause_prefix and not (clause == clause_prefix or clause.startswith(clause_prefix + ".")):
            continue
        result[clause] = ((result.get(clause) or "") + "\n" + (getattr(chunk, "content", "") or "")).strip()
    return result


def run_compare(db: Session, id_a: int, id_b: int, clause_prefix: str | None = None, settings=None) -> dict:
    """对比两份文档：返回 {stats, rows, summary}；rows 含 added/deleted/modified"""
    doc_a = db.query(Document).filter(Document.id == id_a).first()
    doc_b = db.query(Document).filter(Document.id == id_b).first()
    if doc_a is None or doc_b is None:
        raise ValueError("文档不存在")
    map_a = _index_chunks(db.query(Chunk).filter(Chunk.document_id == id_a).all(), clause_prefix)
    map_b = _index_chunks(db.query(Chunk).filter(Chunk.document_id == id_b).all(), clause_prefix)

    keys = sorted(set(map_a) | set(map_b), key=_clause_key)
    rows = []
    stats = {"added": 0, "deleted": 0, "modified": 0, "unchanged": 0}
    for key in keys:
        in_a = key in map_a
        in_b = key in map_b
        if in_a and not in_b:
            status = "deleted"
        elif in_b and not in_a:
            status = "added"
        elif map_a[key] == map_b[key]:
            status = "unchanged"
        else:
            status = "modified"
        stats[status] += 1
        if status == "unchanged":
            continue
        rows.append({
            "clause_no": key,
            "status": status,
            "content_a": (map_a.get(key) or "")[:600],
            "content_b": (map_b.get(key) or "")[:600],
            "similarity": round(difflib.SequenceMatcher(None, map_a.get(key) or "", map_b.get(key) or "").ratio(), 3),
        })

    summary = _summarize(doc_a, doc_b, stats, rows[:10], settings)
    return {
        "document_a": {"id": id_a, "title": doc_a.title, "standard_no": doc_a.standard_no, "version": doc_a.version},
        "document_b": {"id": id_b, "title": doc_b.title, "standard_no": doc_b.standard_no, "version": doc_b.version},
        "stats": stats,
        "rows": rows[:200],
        "summary": summary,
    }


def _summarize(doc_a, doc_b, stats: dict, sample: list, settings=None) -> str:
    """LLM 生成变化总结；失败时给出统计摘要"""
    base = (f"《{doc_a.title or doc_a.standard_no}》→《{doc_b.title or doc_b.standard_no}》："
            f"新增 {stats["added"]} 条、删除 {stats["deleted"]} 条、修改 {stats["modified"]} 条。")
    if not sample:
        return base
    try:
        from app.services.llm import LLMService

        llm = LLMService(settings=settings)
        lines = [f"[{r['clause_no']}] {r['status']}: {(r['content_b'] or r['content_a'])[:120]}" for r in sample]
        prompt = "对比下列标准条款变化，用中文给出 3 句以内的核心变化总结（客观、不编造）：\n" + "\n".join(lines)
        out = llm.chat([{"role": "user", "content": prompt}], max_tokens=400).strip()
        return out or base
    except Exception as exc:
        logger.warning("对比总结生成失败，使用统计摘要: %s", exc)
        return base
