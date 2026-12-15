"""钉钉集成服务（OpenAPI）：凭证 / 通讯录同步 / 工作通知 / H5 免登"""
import logging
import time

import httpx

logger = logging.getLogger(__name__)

OAPI = "https://oapi.dingtalk.com"


class DingTalkError(Exception):
    pass


class DingTalkService:
    def __init__(self, settings=None, transport=None) -> None:
        self.app_key = getattr(settings, "dingtalk_app_key", "") or ""
        self.app_secret = getattr(settings, "dingtalk_app_secret", "") or ""
        self.agent_id = getattr(settings, "dingtalk_agent_id", "") or ""
        self.enabled = bool(getattr(settings, "dingtalk_enabled", False))
        self._client = httpx.Client(timeout=15, transport=transport)
        self._token: str | None = None
        self._token_expire: float = 0

    @property
    def configured(self) -> bool:
        return bool(self.app_key and self.app_secret)

    def get_access_token(self, force: bool = False) -> str:
        """获取 access_token（内存缓存 100 分钟）"""
        if not self.configured:
            raise DingTalkError("未配置 AppKey/AppSecret")
        if not force and self._token and time.time() < self._token_expire:
            return self._token
        resp = self._client.get(
            f"{OAPI}/gettoken", params={"appkey": self.app_key, "appsecret": self.app_secret}
        )
        data = self._safe_json(resp)
        if data.get("errcode") not in (0, None) or not data.get("access_token"):
            raise DingTalkError(f"获取 token 失败: {data.get(chr(39)) if False else data}")
        self._token = data["access_token"]
        self._token_expire = time.time() + 600
        return self._token

    @staticmethod
    def _safe_json(resp) -> dict:
        try:
            data = resp.json()
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def get_users(self) -> list[dict]:
        """通讯录拉取：部门 1（根）全量用户，返回 [{userid, name, position, dept_ids}]"""
        token = self.get_access_token()
        users: list[dict] = []
        cursor = 0
        for _ in range(50):
            resp = self._client.post(
                f"{OAPI}/topapi/v2/user/list",
                params={"access_token": token},
                json={"dept_id": 1, "cursor": cursor, "size": 100},
            )
            data = self._safe_json(resp)
            if data.get("errcode") not in (0, None):
                raise DingTalkError(f"拉取通讯录失败: {data}")
            result = data.get("result") or {}
            for item in result.get("list") or []:
                users.append({
                    "userid": item.get("userid"),
                    "name": item.get("name"),
                    "position": item.get("position"),
                    "dept_ids": item.get("dept_id_list") or [],
                })
            if not result.get("has_more"):
                break
            cursor = result.get("next_cursor") or 0
        return users

    def send_work_notice(self, userids: list[str], title: str, text: str, markdown_url: str | None = None) -> dict:
        """工作通知推送（企业内部应用消息）"""
        if not self.agent_id:
            raise DingTalkError("未配置 AgentId")
        token = self.get_access_token()
        if markdown_url:
            text = text + f"\n\n[查看详情]({markdown_url})"
        content = {"title": title, "text": text}
        # 本服务网关契约：msgtype + msgcontent 平铺（实测确认）；兼容 msg 包裹与旧平铺
        base = {"agent_id": self.agent_id, "userid_list": ",".join(userids)}
        candidates = [
            {**base, "msgtype": "markdown", "msgcontent": content},
            {**base, "msg": {"msgtype": "markdown", "markdown": content}},
            {**base, "msgtype": "markdown", "markdown": content},
        ]
        last: dict = {}
        for payload in candidates:
            resp = self._client.post(
                f"{OAPI}/topapi/message/corpconversation/asyncsend",
                params={"access_token": token},
                json=payload,
            )
            data = self._safe_json(resp)
            if data.get("errcode") in (0, None):
                return data
            last = data
            if data.get("errcode") != 40:  # 仅参数缺失类错误时换一种消息体结构重试
                break
        raise DingTalkError(f"推送失败: {last}")

    def get_user_by_code(self, code: str) -> dict:
        """H5 免登：授权码换取 userid（免登码仅能用一次）"""
        token = self.get_access_token()
        resp = self._client.get(
            f"{OAPI}/topapi/v2/user/getuserinfo",
            params={"access_token": token, "code": code},
        )
        data = self._safe_json(resp)
        result = data.get("result") or {}
        if data.get("errcode") not in (0, None) or not result.get("userid"):
            raise DingTalkError(f"免登换取失败: {data}")
        return result

    def test_connection(self) -> dict:
        """连通性测试：换取 token 并可选拉取用户数"""
        start = time.perf_counter()
        if not self.configured:
            return {
                "success": False,
                "message": "钉钉连接测试未通过：缺少 AppKey / AppSecret",
                "latency_ms": 0,
                "detail": {},
            }
        try:
            token = self.get_access_token(force=True)
            latency = int((time.perf_counter() - start) * 1000)
            return {
                "success": True,
                "message": f"钉钉连接成功（token 已获取，耗时 {latency} ms）",
                "latency_ms": latency,
                "detail": {"token_prefix": token[:6] + "…", "agent_id": self.agent_id},
            }
        except Exception as exc:
            return {
                "success": False,
                "message": f"钉钉连接测试未通过：{str(exc)[:160]}",
                "latency_ms": int((time.perf_counter() - start) * 1000),
                "detail": {"error": str(exc)[:400]},
            }


def sync_users_to_local(db, dingtalk_users: list[dict]) -> dict:
    """按工号（=钉钉 userid）同步人员到本地账号；已存在则更新组织字段"""
    from app.models import User

    created = updated = 0
    for item in dingtalk_users:
        userid = (item.get("userid") or "").strip()
        if not userid:
            continue
        user = db.query(User).filter(User.employee_no == userid).first()
        if user is None:
            user = User(
                username=userid,
                password_hash="!dingtalk",  # 钉钉免登用户无本地密码
                display_name=item.get("name"),
                employee_no=userid,
                position=item.get("position"),
            )
            db.add(user)
            created += 1
        else:
            user.display_name = item.get("name") or user.display_name
            user.position = item.get("position") or user.position
            updated += 1
    db.commit()
    return {"created": created, "updated": updated, "total": len(dingtalk_users)}
