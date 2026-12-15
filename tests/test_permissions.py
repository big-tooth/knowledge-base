"""权限标签与可见性判断测试"""
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.models import UserRole
from app.services.permissions import (
    can,
    can_access,
    can_access_doc,
    effective_ops,
    normalize_tags,
    visible_document_ids,
)


def _user(role=UserRole.USER, tags=None):
    return SimpleNamespace(role=role, permission_tags=tags)


def test_normalize_tags_variants():
    assert normalize_tags(None) == set()
    assert normalize_tags([]) == set()
    assert normalize_tags(["Valve", " energy "]) == {"valve", "energy"}
    assert normalize_tags({"valve": True, "hidden": False}) == {"valve"}
    assert normalize_tags("valve") == {"valve"}


def test_public_doc_visible_to_all():
    assert can_access(_user(tags=None), []) is True
    assert can_access(_user(tags=["other"]), {}) is True
    assert can_access(None, None) is True


def test_admin_sees_everything():
    assert can_access(_user(role=UserRole.ADMIN), ["secret"]) is True


def test_tag_intersection_required():
    assert can_access(_user(tags=["valve", "energy"]), ["valve"]) is True
    assert can_access(_user(tags=["hr"]), ["valve"]) is False
    assert can_access(_user(tags=None), ["valve"]) is False
    assert can_access(None, ["valve"]) is False


def test_visible_document_ids():
    db = MagicMock()
    rows = [
        SimpleNamespace(id=1, permission_tags=[]),
        SimpleNamespace(id=2, permission_tags=["valve"]),
        SimpleNamespace(id=3, permission_tags=["hr"]),
    ]
    db.query().all.return_value = rows

    assert visible_document_ids(db, _user(tags=["valve"])) == [1, 2]
    assert visible_document_ids(db, _user(role=UserRole.ADMIN)) is None


def _doc2(domain="iso", tags=None, ops_mask=None):
    return SimpleNamespace(id=1, permission_tags=tags or [], doc_domain=domain, ops_mask=ops_mask)


def test_domain_ops_defaults():
    assert effective_ops(_doc2("iso"))["download"] is True
    assert effective_ops(_doc2("admin_system"))["download"] is False
    assert effective_ops(_doc2("dept_rule"))["query"] is True


def test_ops_mask_overrides_domain_default():
    doc = _doc2("admin_system", ops_mask={"download": True})
    assert effective_ops(doc)["download"] is True
    assert effective_ops(doc)["edit"] is False


def test_domain_access_restriction():
    restricted = _user(tags=None)
    restricted.domain_access = None
    restricted.domain_access = ["iso"]
    assert can_access_doc(restricted, _doc2("iso")) is True
    assert can_access_doc(restricted, _doc2("dept_rule")) is False
    open_user = _user(tags=None)
    open_user.domain_access = []
    assert can_access_doc(open_user, _doc2("dept_rule")) is True


def test_operation_gate():
    user = _user(tags=None)
    user.domain_access = []
    doc = _doc2("dept_rule")
    assert can(user, doc, "query") is True
    assert can(user, doc, "download") is False
    assert can(user, _doc2("iso"), "download") is True
