"""知识卡片生成测试"""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.services.cards import (
    _parse_cards_json,
    generate_for_document,
    select_candidates,
)


def _chunk(clause_no, content, section="小节", page_no=7):
    return SimpleNamespace(
        clause_no=clause_no, section=section, content=content, page_no=page_no, token_count=300
    )


def test_select_candidates_types():
    chunks = [
        _chunk("3.1", "阀门是指用于控制流体的装置。"),
        _chunk("4.2", "壁厚应不小于 5 mm，且不得有裂纹。"),
        _chunk("7.1", "试验方法：按 GB/T 13927 执行压力试验。"),
        _chunk("9.9", "背景性描述，无关内容。"),
    ]
    cands = select_candidates(chunks)
    types = [c["card_type"] for c in cands]
    assert types == ["definition", "metric", "method"]


def test_select_candidates_cap():
    chunks = [_chunk("4.%d" % i, "应满足要求 %d" % i) for i in range(20)]
    assert len(select_candidates(chunks)) == 10


def test_parse_and_normalize():
    raw = '[{"card_type": "WRONG", "title": " t ", "content": "c", "confidence": 1.8, "clause_no": "4.2"}]'
    items = _parse_cards_json(raw)
    from app.services.cards import _normalize_card

    norm = _normalize_card(items[0], {"card_type": "metric", "clause_no": "4.2"})
    assert norm["card_type"] == "metric"
    assert norm["confidence"] == 1.0
    assert norm["title"] == "t"


def test_parse_cards_json_rejects_non_array():
    import pytest

    with pytest.raises(ValueError):
        _parse_cards_json("not json at all")


def test_generate_falls_back_to_rule_cards():
    doc = SimpleNamespace(id=1, title="GB 26640", standard_no="GB 26640", version="2011")
    chunks = [_chunk("3.1", "阀体是指承受压力的壳体。"), _chunk("4.1", "壁厚不应小于 5 mm。")]
    db = MagicMock()
    db.query().filter().first.return_value = doc
    db.query().filter().all.return_value = chunks

    with patch("app.services.llm.LLMService") as mock_llm:
        mock_llm.return_value.chat.side_effect = RuntimeError("llm down")
        saved = generate_for_document(db, 1)

    assert len(saved) == 2
    assert all(card["status"] == "draft" for card in saved)
    assert all(card["confidence"] == 0.3 for card in saved)
