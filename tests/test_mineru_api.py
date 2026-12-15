"""MinerU API 客户端测试（httpx.MockTransport 模拟 /v1/tasks 统一契约）"""
import io
import zipfile

import httpx
import pytest

import app.services.mineru_api as mineru_api_mod
from app.config import Settings
from app.services.mineru_api import MinerUApiError, MinerUApiService


def _settings(**kw):
    base = dict(
        mineru_api_base="http://mineru.test",
        mineru_api_key="test-key",
        mineru_tier="standard",
        mineru_ocr_mode="ocr",
        mineru_timeout=30,
    )
    base.update(kw)
    return Settings(**base)


def _zip_bytes(markdown: str = "# 标题\n\n正文") -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("markdown.md", markdown)
        zf.writestr("middle_json.json", "{}")
        zf.writestr("images/page_1_image_1.jpg", b"fake-image-bytes")
    return buf.getvalue()


class FakeMinerU:
    """模拟创建→上传→轮询→下载 的状态机服务端"""

    def __init__(self, fail: bool = False, always_running: bool = False, http_error: int = 0):
        self.fail = fail
        self.always_running = always_running
        self.http_error = http_error
        self.polls = 0
        self.uploaded: dict = {}
        self.auth_headers: dict = {}

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.auth_headers[url] = request.headers.get("authorization")
        if self.http_error:
            return httpx.Response(
                self.http_error,
                json={"error": {"code": "unauthorized", "message": "bad key"}},
            )
        if url.endswith("/v1/tiers"):
            return httpx.Response(200, json={"tiers": ["standard", "flash"]})
        if url.endswith("/v1/tasks") and request.method == "POST":
            return httpx.Response(
                202,
                json={
                    "task_id": "job-1",
                    "status": "waiting-file",
                    "files": [
                        {
                            "file_id": "file-1",
                            "file_name": "a.pdf",
                            "status": "waiting-file",
                            "upload": {
                                "url": "http://mineru.test/upload/file-1",
                                "headers": {"Content-Type": "application/octet-stream"},
                                "expires_at": 9999999999,
                            },
                        }
                    ],
                },
            )
        if url.endswith("/v1/tasks/job-1") and request.method == "GET":
            self.polls += 1
            if self.fail:
                return httpx.Response(
                    200,
                    json={
                        "task_id": "job-1",
                        "status": "failed",
                        "files": [
                            {
                                "file_id": "file-1",
                                "file_name": "a.pdf",
                                "status": "failed",
                                "error": {"code": "parse_failed", "message": "boom"},
                            }
                        ],
                    },
                )
            if self.always_running or self.polls == 1:
                return httpx.Response(
                    200,
                    json={
                        "task_id": "job-1",
                        "status": "running",
                        "files": [{"file_id": "file-1", "file_name": "a.pdf", "status": "running"}],
                    },
                )
            return httpx.Response(
                200,
                json={
                    "task_id": "job-1",
                    "status": "completed",
                    "files": [
                        {
                            "file_id": "file-1",
                            "file_name": "a.pdf",
                            "status": "completed",
                            "result_url": "http://oss.test/results/file-1.zip",
                        }
                    ],
                },
            )
        if url.endswith("/upload/file-1"):
            self.uploaded["data"] = request.content
            return httpx.Response(
                200, json={"task_id": "job-1", "file_id": "file-1", "status": "pending"}
            )
        if url.endswith("/results/file-1.zip"):
            return httpx.Response(200, content=_zip_bytes())
        return httpx.Response(404, json={"error": {"code": "not_found", "message": url}})


def _service(fake: FakeMinerU, **kw) -> MinerUApiService:
    return MinerUApiService(
        settings=_settings(**kw), transport=httpx.MockTransport(fake.handle)
    )


def test_parse_full_flow(monkeypatch):
    """创建→上传→轮询→下载 ZIP 提取 markdown.md 全链路"""
    monkeypatch.setattr(mineru_api_mod, "_POLL_INTERVAL_SECONDS", 0)
    fake = FakeMinerU()
    svc = _service(fake)

    md, images = svc.parse_pdf("GB 26640-2011.pdf", b"%PDF-1.4 test")

    assert md.startswith("# 标题")
    assert images == {"page_1_image_1.jpg": b"fake-image-bytes"}
    assert fake.uploaded["data"] == b"%PDF-1.4 test"
    # API 同源请求携带 Bearer，跨源结果下载不携带 API Key
    assert fake.auth_headers["http://mineru.test/v1/tasks"] == "Bearer test-key"
    assert fake.auth_headers["http://oss.test/results/file-1.zip"] is None


def test_parse_task_failed(monkeypatch):
    """任务失败时抛 MinerUApiError 并带错误码"""
    monkeypatch.setattr(mineru_api_mod, "_POLL_INTERVAL_SECONDS", 0)
    fake = FakeMinerU(fail=True)

    with pytest.raises(MinerUApiError, match="parse_failed"):
        _service(fake).parse_pdf("a.pdf", b"%PDF")


def test_parse_timeout(monkeypatch):
    """轮询超时抛 MinerUApiError"""
    monkeypatch.setattr(mineru_api_mod, "_POLL_INTERVAL_SECONDS", 0.05)
    fake = FakeMinerU(always_running=True)

    with pytest.raises(MinerUApiError, match="超时"):
        _service(fake, mineru_timeout=1).parse_pdf("a.pdf", b"%PDF")


def test_test_connection_success():
    fake = FakeMinerU()
    result = _service(fake).test_connection()
    assert result["success"] is True
    assert "standard" in result["message"]


def test_test_connection_auth_error():
    fake = FakeMinerU(http_error=401)
    result = _service(fake).test_connection()
    assert result["success"] is False
    assert "unauthorized" in result["message"]


def test_test_connection_not_configured():
    fake = FakeMinerU()
    result = _service(fake, mineru_api_base="").test_connection()
    assert result["success"] is False
    assert "未配置" in result["message"]
