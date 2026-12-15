"""MinerU API 客户端 — 基于 /v1/tasks 统一契约

该契约是 MinerU 本地 API Server、Router 与 SaaS 云服务的共同异步接口：
创建任务(POST /v1/tasks) → PUT 上传原始字节 → 轮询(GET /v1/tasks/{id})
→ 从 files[].result_url 下载产物 ZIP（default 格式内含 markdown.md）。

参考: https://opendatalab.github.io/MinerU/zh/usage/tasks/
"""
import hashlib
import io
import logging
import time
import zipfile
from urllib.parse import urlparse

import httpx

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

_CONNECT_TIMEOUT_SECONDS = 10
_POLL_INTERVAL_SECONDS = 3


class MinerUApiError(Exception):
    """MinerU API 调用失败（含任务失败与网络错误）"""


def _extract_error(resp: httpx.Response) -> str:
    """从错误响应提取可读信息（错误统一为 {\"error\": {code, message, ...}}）"""
    try:
        err = resp.json().get("error") or {}
        code = err.get("code") or ""
        message = err.get("message") or ""
        return f"{code}: {message}" if code or message else f"HTTP {resp.status_code}"
    except Exception:
        return f"HTTP {resp.status_code}"


class MinerUApiService:
    """MinerU API 连通性测试与单文件解析（提交 → 上传 → 轮询 → 下载 Markdown）"""

    def __init__(
        self,
        settings: Settings | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        settings = settings or get_settings()
        self.base_url = (settings.mineru_api_base or "").rstrip("/")
        self.api_key = settings.mineru_api_key or ""
        self.tier = settings.mineru_tier or ""
        self.ocr_mode = settings.mineru_ocr_mode or "auto"
        self.timeout = int(settings.mineru_timeout or 600)
        self._client = httpx.Client(
            timeout=httpx.Timeout(self.timeout, connect=_CONNECT_TIMEOUT_SECONDS),
            transport=transport,
        )

    # ---------- 基础设施 ----------

    def _api_headers(self) -> dict:
        """API 同源请求头；未配置 Key 的服务可省略认证"""
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def _same_origin(self, url: str) -> bool:
        """是否与 API 基地址同源（对象存储/跨源地址不得携带 API Key）"""
        base = urlparse(self.base_url)
        target = urlparse(url)
        return (base.scheme, base.netloc) == (target.scheme, target.netloc)

    def _request_headers(self, url: str, extra: dict | None = None) -> dict:
        headers = dict(extra or {})
        if self._same_origin(url):
            headers.update(self._api_headers())
        return headers

    # ---------- 连通性测试 ----------

    def test_connection(self) -> dict:
        """连通性测试：GET /v1/tiers 能力发现，验证 API 地址与 Key。

        返回: {"success": bool, "message": str, "latency_ms": int, "detail": dict}
        """
        start = time.perf_counter()
        if not self.base_url:
            return {
                "success": False,
                "message": "MinerU API 连接测试未通过：未配置 API 地址（mineru_api_base）",
                "latency_ms": 0,
                "detail": {"api_base": ""},
            }
        try:
            resp = self._client.get(
                f"{self.base_url}/v1/tiers", headers=self._api_headers()
            )
            latency_ms = int((time.perf_counter() - start) * 1000)
            if resp.status_code != 200:
                return {
                    "success": False,
                    "message": f"MinerU API 连接测试未通过：{_extract_error(resp)}",
                    "latency_ms": latency_ms,
                    "detail": {"api_base": self.base_url},
                }
            tiers = None
            try:
                body = resp.json()
                if isinstance(body, dict):
                    tiers = body.get("tiers")
            except Exception:
                pass
            suffix = f"，支持档位 {','.join(map(str, tiers))}" if tiers else ""
            return {
                "success": True,
                "message": f"MinerU API 连接成功（{self.base_url}{suffix}，耗时 {latency_ms} ms）",
                "latency_ms": latency_ms,
                "detail": {"api_base": self.base_url, "tiers": tiers},
            }
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start) * 1000)
            return {
                "success": False,
                "message": f"MinerU API 连接测试未通过：{str(exc)[:200]}",
                "latency_ms": latency_ms,
                "detail": {"api_base": self.base_url, "error": str(exc)[:500]},
            }

    # ---------- 解析主流程 ----------

    def parse_pdf(self, file_name: str, data: bytes) -> tuple[str, dict[str, bytes]]:
        """解析单个文件，返回 (Markdown 文本, {图片名: 图片字节})；失败抛 MinerUApiError。"""
        if not self.base_url:
            raise MinerUApiError("未配置 mineru_api_base")

        task_id, files = self._create_task(file_name, data)

        for item in files:
            upload = item.get("upload")
            if upload:
                self._upload(upload, data)

        deadline = time.monotonic() + self.timeout
        while True:
            detail = self._get_task(task_id)
            item = (detail.get("files") or [{}])[0]
            status = item.get("status")
            if status == "completed" and item.get("result_url"):
                return self._download_result(item["result_url"])
            if status in ("failed", "canceled"):
                err = item.get("error") or detail.get("error") or {}
                code = err.get("code") or status
                message = err.get("message") or ""
                raise MinerUApiError(f"MinerU 任务失败({code}): {message}".strip())
            if time.monotonic() > deadline:
                raise MinerUApiError(
                    f"MinerU 解析超时(>{self.timeout}s)，任务 {task_id} 可继续查询"
                )
            time.sleep(_POLL_INTERVAL_SECONDS)

    def _create_task(self, file_name: str, data: bytes) -> tuple[str, list[dict]]:
        """POST /v1/tasks 提交 JSON 清单（202 接单）"""
        import posixpath

        name = posixpath.basename(file_name.replace("\\", "/")) or "document.pdf"
        payload: dict = {
            "files": [
                {
                    "file_name": name,
                    "bytes": len(data),
                    "sha256sum": hashlib.sha256(data).hexdigest(),
                }
            ],
            "output_formats": ["default"],
        }
        if self.tier:
            payload["tier"] = self.tier
        if self.ocr_mode:
            payload["ocr_mode"] = self.ocr_mode

        resp = self._client.post(
            f"{self.base_url}/v1/tasks", json=payload, headers=self._api_headers()
        )
        if resp.status_code not in (200, 202):
            raise MinerUApiError(f"创建解析任务失败: {_extract_error(resp)}")
        body = resp.json()
        task_id = body.get("task_id")
        files = body.get("files") or []
        if not task_id or not files:
            raise MinerUApiError(f"创建解析任务响应异常: {str(body)[:200]}")
        return task_id, files

    def _upload(self, upload: dict, data: bytes) -> None:
        """PUT 原始字节到 files[].upload.url（使用其 headers，签名 URL 原样使用）"""
        url = upload.get("url")
        if not url:
            raise MinerUApiError("上传地址缺失")
        resp = self._client.put(
            url, content=data, headers=self._request_headers(url, upload.get("headers"))
        )
        if resp.status_code // 100 != 2:
            raise MinerUApiError(f"文件上传失败: {_extract_error(resp)}")

    def _get_task(self, task_id: str) -> dict:
        """GET /v1/tasks/{task_id} 查询完整状态快照"""
        resp = self._client.get(
            f"{self.base_url}/v1/tasks/{task_id}", headers=self._api_headers()
        )
        if resp.status_code != 200:
            raise MinerUApiError(f"查询解析任务失败: {_extract_error(resp)}")
        return resp.json()

    def _download_result(self, result_url: str) -> tuple[str, dict[str, bytes]]:
        """下载产物 ZIP，提取 markdown.md 与 images/ 图片（跨源下载不携带 API Key）"""
        resp = self._client.get(result_url, headers=self._request_headers(result_url))
        if resp.status_code // 100 != 2:
            raise MinerUApiError(f"下载解析结果失败: {_extract_error(resp)}")
        content = resp.content
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                names = zf.namelist()
                target = None
                for candidate in ("markdown.md",):
                    if candidate in names:
                        target = candidate
                        break
                if target is None:
                    md_files = [n for n in names if n.endswith("markdown.md") or n.endswith(".md")]
                    if md_files:
                        target = md_files[0]
                if target is None:
                    raise MinerUApiError(f"解析结果中没有 markdown.md（{names[:5]}）")
                markdown = zf.read(target).decode("utf-8", errors="replace")
                images: dict[str, bytes] = {}
                for name in names:
                    parts = name.split("/")
                    if len(parts) >= 2 and parts[-2] == "images" and not name.endswith("/"):
                        images[parts[-1]] = zf.read(name)
                return markdown, images
        except zipfile.BadZipFile:
            # 个别服务可能直接返回 Markdown 原文
            text = content.decode("utf-8", errors="replace")
            if text.lstrip().startswith("#") or len(text) > 100:
                return text, {}
            raise MinerUApiError("解析结果既不是 ZIP 也不是 Markdown")
