"""标准版本管理测试"""
from types import SimpleNamespace
from unittest.mock import MagicMock

from app.services.versioning import doc_version, normalize_standard_no, refresh_version_states, version_key


def _doc(id_, standard_no, version, state="current", superseded=None):
    return SimpleNamespace(
        id=id_, standard_no=standard_no, version=version,
        version_state=state, superseded_by_id=superseded,
    )


def _db_with(rows):
    db = MagicMock()
    db.query().all.return_value = rows
    return db


def test_normalize_standard_no():
    assert normalize_standard_no(" gb  26640 ") == "GB26640"
    assert normalize_standard_no("GB 26640-2011") == "GB26640"
    assert normalize_standard_no("GB/T 12220-2015") == normalize_standard_no("GB T 12220")
    assert normalize_standard_no(None) == ""


def test_version_key_ordering():
    assert version_key("2011") < version_key("2015")
    assert version_key("2008+A1:2011") < version_key("2015")
    assert version_key("") < version_key("2015")


def test_refresh_marks_old_version_historical():
    rows = [_doc(1, "GB 26640", "2011"), _doc(2, "GB 26640", "2015")]
    refresh_version_states(_db_with(rows), "GB 26640")
    by_id = {d.id: d for d in rows}
    assert by_id[2].version_state == "current"
    assert by_id[2].superseded_by_id is None
    assert by_id[1].version_state == "historical"
    assert by_id[1].superseded_by_id == 2


def test_refresh_groups_by_normalized_standard_no():
    rows = [_doc(1, "GB 26640-2011", ""), _doc(2, "GB 26640-2015", "")]
    refresh_version_states(_db_with(rows), "GB 26640")
    assert rows[0].version_state == "historical"
    assert rows[1].version_state == "current"


def test_doc_version_falls_back_to_year_suffix():
    assert doc_version(_doc(1, "GB 26640-2011", "")) == "2011"
    assert doc_version(_doc(1, "GB 26640-2011", "2011+A1")) == "2011+A1"


def test_obsolete_state_not_overwritten():
    rows = [_doc(1, "GB 26640", "2011", state="obsolete"), _doc(2, "GB 26640", "2015")]
    refresh_version_states(_db_with(rows), "GB 26640")
    assert rows[0].version_state == "obsolete"
    assert rows[1].version_state == "current"
