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
        self._new_token: str | None = None
        self._new_token_expire: float = 0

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

    def get_new_token(self, force: bool = False) -> str:
        """新版开放平台 token（api.dingtalk.com，部门接口用）"""
        if not self.configured:
            raise DingTalkError("未配置 AppKey/AppSecret")
        if not force and self._new_token and time.time() < self._new_token_expire:
            return self._new_token
        resp = self._client.post(
            "https://api.dingtalk.com/v1.0/oauth2/accessToken",
            json={"appKey": self.app_key, "appSecret": self.app_secret},
        )
        data = self._safe_json(resp)
        if not data.get("accessToken"):
            raise DingTalkError(f"获取新 token 失败: {data}")
        self._new_token = data["accessToken"]
        self._new_token_expire = time.time() + 600
        return self._new_token

    def get_dept_ids(self) -> list[int]:
        """部门树遍历（新版 /v1.0/departments 接口；旧版 dept 接口已下线）"""
        try:
            token = self.get_new_token()
        except Exception as exc:
            logger.warning("部门树拉取失败（仅同步根部门人员）: %s", exc)
            return []
        ids: list[int] = []
        queue = [1]
        seen = {1}
        while queue:
            parent = queue.pop(0)
            next_token = ""
            for _ in range(20):
                params = {"maxResults": 100}
                if next_token:
                    params["nextToken"] = next_token
                resp = self._client.get(
                    f"https://api.dingtalk.com/v1.0/departments/{parent}/children",
                    headers={"x-acs-dingtalk-access-token": token},
                    params=params,
                )
                data = self._safe_json(resp)
                result = data.get("result") or {}
                for child in result.get("children") or []:
                    cid = child.get("deptId")
                    if cid and int(cid) not in seen:
                        seen.add(int(cid))
                        ids.append(int(cid))
                        queue.append(int(cid))
                next_token = result.get("nextToken") or ""
                if not next_token:
                    break
        return ids

    def _get_user(self, token: str, userid: str) -> dict:
        resp = self._client.post(
            f"{OAPI}/topapi/v2/user/get",
            params={"access_token": token},
            json={"userid": userid},
        )
        data = self._safe_json(resp)
        if data.get("errcode") not in (0, None):
            raise DingTalkError(f"查询用户失败: {data}")
        return data.get("result") or {}

    def _list_dept_users(self, token: str, dept_id) -> list[dict]:
        items: list[dict] = []
        cursor = 0
        for _ in range(50):
            resp = self._client.post(
                f"{OAPI}/topapi/v2/user/list",
                params={"access_token": token},
                json={"dept_id": dept_id, "cursor": cursor, "size": 100},
            )
            data = self._safe_json(resp)
            if data.get("errcode") not in (0, None):
                break
            result = data.get("result") or {}
            items.extend(result.get("list") or [])
            if not result.get("has_more"):
                break
            cursor = result.get("next_cursor") or 0
        return items

    def get_users(self, seed_userids: list[str] | None = None) -> list[dict]:
        """通讯录拉取：遍历部门树全量用户，返回 [{userid, name, position, dept_ids}]"""
        token = self.get_access_token()
        users: dict[str, dict] = {}
        queue: list[int] = []
        seen_depts: set[int] = set()
        # 部门树（网关可用时）+ 种子用户反查部门，双路汇聚起始部门
        for did in self.get_dept_ids():
            if did not in seen_depts:
                seen_depts.add(did)
                queue.append(did)
        for uid in (seed_userids or []):
            uid = str(uid).strip()
            if not uid:
                continue
            try:
                info = self._get_user(token, uid)
            except Exception as exc:
                logger.warning("种子用户 %s 反查失败: %s", uid, exc)
                continue
            for did in info.get("dept_id_list") or []:
                did = int(did)
                if did not in seen_depts:
                    seen_depts.add(did)
                    queue.append(did)
        # 全组织部门树（根=1）：拉人范围覆盖所有部门
        for info in self._dept_list(token, 1):
            did = int(info["id"])
            if did not in seen_depts:
                seen_depts.add(did)
                queue.append(did)
        # 爬取：部门成员的 dept_id_list 继续扩展部门，直至收敛
        while queue:
            dept_id = queue.pop(0)
            for item in self._list_dept_users(token, dept_id):
                uid = item.get("userid")
                if not uid:
                    continue
                users[uid] = {
                    "userid": uid,
                    "name": item.get("name"),
                    "position": item.get("position"),
                    "dept_ids": item.get("dept_id_list") or [],
                }
                for did in item.get("dept_id_list") or []:
                    did = int(did)
                    if did not in seen_depts:
                        seen_depts.add(did)
                        queue.append(did)
        return list(users.values())

    def _dept_get(self, token: str, dept_id) -> dict | None:
        resp = self._client.get(
            f"{OAPI}/department/get", params={"access_token": token, "id": dept_id}
        )
        data = self._safe_json(resp)
        if data.get("errcode") not in (0, None) or not data.get("id"):
            return None
        return {"id": int(data["id"]), "name": data.get("name"), "parent_id": data.get("parentid")}

    def _dept_list(self, token: str, dept_id) -> list[dict]:
        resp = self._client.get(
            f"{OAPI}/department/list", params={"access_token": token, "id": dept_id}
        )
        data = self._safe_json(resp)
        if data.get("errcode") not in (0, None):
            return []
        return [
            {"id": int(d["id"]), "name": d.get("name"), "parent_id": d.get("parentid")}
            for d in data.get("department") or []
            if d.get("id")
        ]

    def get_depts_info(self, dept_ids: list[int]) -> list[dict]:
        """部门信息：经典 /department/get|list（含祖先链与子孙树，带真名与层级）"""
        token = self.get_access_token()
        known: dict[int, dict] = {}
        for did in dict.fromkeys(dept_ids):
            cur = int(did)
            for _ in range(12):
                if not cur or cur == 1 or cur in known:
                    break
                info = self._dept_get(token, cur)
                if not info:
                    break
                known[info["id"]] = info
                cur = int(info.get("parent_id") or 0)
        for child in self._dept_list(token, 1):
            known.setdefault(child["id"], child)
        seeds = list(known.keys()) + [int(d) for d in dict.fromkeys(dept_ids)]
        for did in dict.fromkeys(seeds):
            for child in self._dept_list(token, did):
                known.setdefault(child["id"], child)
        return list(known.values())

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


def sync_depts_to_local(db, dept_infos: list[dict]) -> dict:
    """部门同步：按 code=钉钉部门 id 建立/更新本地部门（名称可后台改，接口可用时自动刷新）"""
    from app.models import Department

    created = updated = 0
    code_map: dict[str, int] = {}
    for info in dept_infos:
        did = str(info.get("id"))
        if not did or did == "None":
            continue
        dept = db.query(Department).filter(Department.code == did).first()
        name = (info.get("name") or "").strip() or None
        if dept is None:
            dept = Department(name=name or f"部门{did}", code=did)
            db.add(dept)
            created += 1
        else:
            if name:
                dept.name = name
            updated += 1
        db.flush()
        code_map[did] = dept.id
    for info in dept_infos:
        did = str(info.get("id"))
        parent = info.get("parent_id")
        if did in code_map and parent and str(parent) in code_map:
            row = db.query(Department).filter(Department.id == code_map[did]).first()
            if row and row.id != code_map[str(parent)]:
                row.parent_id = code_map[str(parent)]
    db.commit()
    return {"created": created, "updated": updated, "total": len(code_map)}


def _match_dept(dept_ids, dept_code_map: dict) -> int | None:
    """钉钉部门 id 与本地部门 code 匹配（后台部门编码填钉钉部门 id 即自动挂接）"""
    for did in dept_ids or []:
        if str(did) in dept_code_map:
            return dept_code_map[str(did)]
    return None


def sync_users_to_local(db, dingtalk_users: list[dict]) -> dict:
    """按工号（=钉钉 userid）同步人员到本地账号；已存在则更新组织字段"""
    from app.models import Department, User

    created = updated = 0
    dept_code_map = {
        str(d.code): d.id for d in db.query(Department).all() if d.code
    }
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
                department_id=_match_dept(item.get("dept_ids"), dept_code_map),
            )
            db.add(user)
            created += 1
        else:
            user.display_name = item.get("name") or user.display_name
            user.position = item.get("position") or user.position
            matched = _match_dept(item.get("dept_ids"), dept_code_map)
            if matched:
                user.department_id = matched
            updated += 1
    db.commit()
    return {"created": created, "updated": updated, "total": len(dingtalk_users)}
