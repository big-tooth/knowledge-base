"""文档生命周期测试"""
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.models import DocumentStatus
from app.services.lifecycle import (
    approve_document,
    apply_review_policy,
    reject_document,
)


def _doc(status=DocumentStatus.PUBLISHED):
    return SimpleNamespace(
        status=status, review_state=None, review_note=None, next_review_at=None
    )


def test_review_required_sends_to_review():
    doc = _doc()
    apply_review_policy(MagicMock(), doc, SimpleNamespace(review_required=True, review_cycle_days=30))
    assert doc.status == DocumentStatus.NEEDS_REVIEW
    assert doc.review_state == "pending"


def test_auto_publish_sets_review_date():
    doc = _doc()
    apply_review_policy(MagicMock(), doc, SimpleNamespace(review_required=False, review_cycle_days=30))
    assert doc.status == DocumentStatus.PUBLISHED
    assert doc.review_state == "approved"
    assert doc.next_review_at is not None


def test_skip_when_not_published():
    doc = _doc(status=DocumentStatus.FAILED)
    apply_review_policy(MagicMock(), doc, SimpleNamespace(review_required=True))
    assert doc.review_state is None


def test_approve_publishes_pending_doc():
    doc = _doc(status=DocumentStatus.NEEDS_REVIEW)
    doc.review_state = "pending"
    approve_document(MagicMock(), doc)
    assert doc.status == DocumentStatus.PUBLISHED
    assert doc.review_state == "approved"
    assert doc.next_review_at is not None


def test_reject_returns_with_note():
    doc = _doc()
    reject_document(MagicMock(), doc, "内容不完整")
    assert doc.status == DocumentStatus.NEEDS_REVIEW
    assert doc.review_state == "rejected"
    assert doc.review_note == "内容不完整"
