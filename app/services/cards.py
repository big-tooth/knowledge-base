"""知识卡片生成 Agent（AGENTS.md 4.4）

条款提取器（规则定位定义/指标/要求/方法）→ LLM 提炼结构化卡片 →
失败时生成低置信度兜底草稿；全部进入人工审核队列（draft），审核后发布。
"""
import json
import logging
import re

from sqlalchemy.orm import Session

from app.models import Chunk, Document, KnowledgeCard

logger = logging.getLogger(__name__)

CARD_TYPES = {"definition", "metric", "requirement", "process", "method"}
LOW_CONFIDENCE = 0.5
MAX_CANDIDATES = 10
_CONTENT_LIMIT = 800


def _guess_type(clause_no: str, section: str, content: str) -> str | None:
    """规则式判断条款内容对应的卡片类型（None = 不作为候选）"""
    text = (section or "") + " " + (content or "")
    if (clause_no or "").startswith("3.") or "是指" in text or "术语和定义" in text:
        return "definition"
    if "试验方法" in text or "测量方法" in text or "测定方法" in text:
        return "method"
    if "步骤" in text or "流程" in text or "程序" in text:
        return "process"
    if re.search(r"(≥|≤|不大于|不小于|至少|mm|MPa|kPa|℃|%)", text) and re.search(r"\d", text):
        return "metric"
    if any(w in text for w in ("应", "不得", "必须", "shall", "should")):
        return "requirement"
    return None


def select_candidates(chunks: list) -> list[dict]:
    """条款提取器：挑选核心知识点候选，最多 MAX_CANDIDATES 条"""
    candidates: list[dict] = []
    for chunk in chunks:
        clause_no = (getattr(chunk, "clause_no", None) or "").strip()
        section = (getattr(chunk, "section", None) or "").strip()
        content = getattr(chunk, "content", "") or ""
        guessed = _guess_type(clause_no, section, content)
        if guessed is None:
            continue
        candidates.append({
            "chunk": chunk,
            "card_type": guessed,
            "clause_no": clause_no,
            "section": section,
            "content": content[:_CONTENT_LIMIT],
        })
        if len(candidates) >= MAX_CANDIDATES:
            break
    return candidates


_SYSTEM_PROMPT = (
    "你是标准文档知识卡片编辑。根据给出的条款内容提炼知识卡片，严格输出 JSON 数组（不要任何其他文本），"
    "每个元素字段：card_type(definition/metric/requirement/process/method)、title(简短标题)、"
    "content(核心内容，Markdown，客观准确，保留原文数值与单位)、scope(适用范围，可为空字符串)、"
    "clause_no(对应条款号)、confidence(0~1 生成置信度)。要求：仅依据给定内容不得编造；"
    "优先提炼术语定义、量化指标、强制要求、试验/测量方法；最多 6 张卡片，每张内容控制在 200 字以内。"
)


def _parse_cards_json(text: str) -> list[dict]:
    start = text.find("[")
    end = text.rfind("]")
    if start < 0 or end <= start:
        raise ValueError("LLM 输出中未找到 JSON 数组")
    data = json.loads(text[start : end + 1])
    if not isinstance(data, list):
        raise ValueError("LLM 输出不是数组")
    return data


def _normalize_card(item: dict, candidate: dict | None) -> dict | None:
    title = str(item.get("title") or "").strip()
    content = str(item.get("content") or "").strip()
    if not title or not content:
        return None
    card_type = str(item.get("card_type") or "").strip().lower()
    if card_type not in CARD_TYPES:
        card_type = (candidate or {}).get("card_type") or "requirement"
    try:
        confidence = max(0.0, min(1.0, float(item.get("confidence") or 0.6)))
    except (TypeError, ValueError):
        confidence = 0.6
    clause_no = str(item.get("clause_no") or "").strip() or (candidate or {}).get("clause_no")
    page_no = None
    if candidate and candidate.get("chunk") is not None:
        page_no = getattr(candidate["chunk"], "page_no", None)
    return {
        "card_type": card_type,
        "title": title[:255],
        "content": content,
        "scope": str(item.get("scope") or "").strip()[:512] or None,
        "clause_no": clause_no or None,
        "page_no": page_no,
        "confidence": confidence,
    }


def _fallback_cards(doc, candidates: list[dict]) -> list[dict]:
    """LLM 不可用时的兜底：按候选条款生成低置信度草稿"""
    cards = []
    for cand in candidates[:5]:
        chunk = cand["chunk"]
        text = (getattr(chunk, "content", "") or "").strip()
        title = cand["clause_no"] or cand["section"] or (getattr(doc, "title", "") or "知识卡片")
        cards.append({
            "card_type": cand["card_type"],
            "title": str(title)[:255],
            "content": text[:600],
            "scope": None,
            "clause_no": cand["clause_no"] or None,
            "page_no": getattr(chunk, "page_no", None),
            "confidence": 0.3,
        })
    return cards


def _llm_cards(doc, candidates: list[dict], settings=None) -> list[dict]:
    """LLM 提炼卡片；任何失败返回空列表由调用方兜底"""
    try:
        from app.services.llm import LLMService

        llm = LLMService(settings=settings)
        blocks = []
        for i, cand in enumerate(candidates, start=1):
            label = cand["clause_no"] or "无"
            blocks.append("[%d] 条款号: %s\n%s" % (i, label, cand["content"]))
        header = "文档《%s》（%s %s）" % (doc.title or "", doc.standard_no or "", doc.version or "")
        user_prompt = header + "\n\n候选条款内容：\n" + "\n\n".join(blocks)
        raw = llm.chat(
            [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": user_prompt},
            ],
            max_tokens=4096,
        )
        items = _parse_cards_json(raw)
        by_clause = {c["clause_no"]: c for c in candidates}
        cards = []
        for item in items[:8]:
            cand = by_clause.get(str(item.get("clause_no") or "").strip())
            norm = _normalize_card(item, cand)
            if norm:
                cards.append(norm)
        return cards
    except Exception as exc:
        logger.warning("LLM 生成知识卡片失败，改用兜底草稿: %s", exc)
        return []


def generate_for_document(db: Session, document_id: int, settings=None) -> list[dict]:
    """为文档生成知识卡片草稿（draft），返回卡片 dict 列表"""
    from app.services.quality import classify_document

    doc = db.query(Document).filter(Document.id == document_id).first()
    if doc is None:
        return []
    chunks = db.query(Chunk).filter(Chunk.document_id == document_id).all()
    candidates = select_candidates(chunks)
    if not candidates:
        return []

    cards = _llm_cards(doc, candidates, settings) or _fallback_cards(doc, candidates)
    saved: list[dict] = []
    for card in cards:
        _, tags = classify_document(card["title"], doc.standard_no or "", card["content"])
        row = KnowledgeCard(
            document_id=document_id,
            card_type=card["card_type"],
            title=card["title"],
            content=card["content"],
            scope=card.get("scope"),
            clause_no=card.get("clause_no"),
            page_no=card.get("page_no"),
            status="draft",
            confidence=card.get("confidence"),
            topic_tags=tags,
        )
        db.add(row)
        saved.append({**card, "status": "draft", "topic_tags": tags})
    db.commit()
    return saved
