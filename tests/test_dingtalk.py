"""钉钉集成测试（httpx.MockTransport）"""
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx

from app.services.dingtalk import DingTalkError, DingTalkService, sync_users_to_local


def _settings(**kw):
    base = dict(dingtalk_enabled=True, dingtalk_app_key="key", dingtalk_app_secret="sec", dingtalk_agent_id="123")
    base.update(kw)
    return SimpleNamespace(**base)


def test_get_token_cached():
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, json={"errcode": 0, "access_token": "tok123", "expires_in": 7200})

    svc = DingTalkService(settings=_settings(), transport=httpx.MockTransport(handler))
    a = svc.get_access_token()
    b = svc.get_access_token()
    assert a == b == "tok123"
    assert len(calls) == 1  # 第二次走缓存


def test_get_users_seed_crawl():
    import json as _json

    def handler(request):
        if request.url.path.endswith("gettoken"):
            return httpx.Response(200, json={"errcode": 0, "access_token": "t"})
        if "accessToken" in request.url.path:
            return httpx.Response(200, json={"accessToken": "nt"})
        if request.url.path.endswith("/department/get"):
            pid = {5: 0, 6: 5}.get(int(str(request.url.params.get("id"))), 0)
            return httpx.Response(200, json={"errcode": 0, "id": int(str(request.url.params.get("id"))), "name": "部门" + str(request.url.params.get("id")), "parentid": pid})
        if request.url.path.endswith("/department/list"):
            return httpx.Response(200, json={"errcode": 0, "department": [{"id": 6, "name": "质量部", "parentid": 5}]})
        body = _json.loads(request.content.decode("utf-8")) if request.content else {}
        if body.get("userid"):
            return httpx.Response(200, json={"errcode": 0, "result": {"name": "种子", "dept_id_list": [5]}})
        if body.get("dept_id") == 5:
            return httpx.Response(200, json={"errcode": 0, "result": {"has_more": False, "list": [
                {"userid": "u1", "name": "甲", "dept_id_list": [5, 6]},
                {"userid": "u2", "name": "乙", "dept_id_list": [5]},
            ]}})
        return httpx.Response(200, json={"errcode": 0, "result": {"has_more": False, "list": [
            {"userid": "u3", "name": "丙", "dept_id_list": [6]},
        ]}})

    svc = DingTalkService(settings=_settings(), transport=httpx.MockTransport(handler))
    users = svc.get_users(seed_userids=["999"])
    assert sorted(u["userid"] for u in users) == ["u1", "u2", "u3"]


def test_send_notice_and_code_exchange():
    seen = []

    def handler(request):
        if request.url.path.endswith("gettoken"):
            return httpx.Response(200, json={"errcode": 0, "access_token": "t"})
        seen.append((request.url.path, str(request.url.params)))
        if "getuserinfo" in request.url.path:
            return httpx.Response(200, json={"errcode": 0, "result": {"userid": "u1"}})
        return httpx.Response(200, json={"errcode": 0})

    bodies = []

    def capture_handler(request):
        if request.url.path.endswith("gettoken"):
            return httpx.Response(200, json={"errcode": 0, "access_token": "t"})
        if "getuserinfo" in request.url.path:
            return httpx.Response(200, json={"errcode": 0, "result": {"userid": "u1"}})
        bodies.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(200, json={"errcode": 0})

    svc = DingTalkService(settings=_settings(), transport=httpx.MockTransport(capture_handler))
    svc.send_work_notice(["u1"], "标题", "内容")
    assert bodies[0].get("msgtype") == "markdown"  # 本服务网关契约：msgtype 平铺
    assert "title" in (bodies[0].get("msgcontent") or {})
    info = svc.get_user_by_code("code123")
    assert info["userid"] == "u1"
    assert bodies  # asyncsend 已实际调用


def test_unconfigured_and_errors():
    svc = DingTalkService(settings=_settings(dingtalk_app_key="", dingtalk_app_secret=""))
    assert svc.configured is False
    assert svc.test_connection()["success"] is False
    try:
        svc.get_access_token()
        raise AssertionError("应当抛出")
    except DingTalkError:
        pass


def test_sync_depts_to_local():
    from app.models import Department
    from app.services.dingtalk import sync_depts_to_local

    db = MagicMock()
    existing = None

    def fake_query(*args, **kwargs):
        q = MagicMock()
        return q

    db.query(Department).filter().first.return_value = None
    result = sync_depts_to_local(db, [
        {"id": 5, "name": "质量部", "parent_id": None},
        {"id": 6, "name": None, "parent_id": 5},
    ])
    assert result["created"] == 2
    db.commit.assert_called()


def test_sync_users_to_local():
    db = MagicMock()
    existing = SimpleNamespace(display_name="旧名", position=None)
    db.query().filter().first.side_effect = [None, existing]
    result = sync_users_to_local(db, [{"userid": "u1", "name": "甲"}, {"userid": "u2", "name": "乙"}])
    assert result["created"] == 1
    assert result["updated"] == 1
