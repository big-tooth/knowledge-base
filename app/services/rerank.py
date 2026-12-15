"""Rerank 服务 — 召回后二次精排（API 模式）

Cohere 兼容 /rerank 契约（SiliconFlow / Xinference / 自部署 bge-rerank 均适用）：
  POST {base}/rerank  {model, query, documents, top_n}
  -> {"results": [{"index": 0, "relevance_score": 0.92}]}
兼容 TEI 风格响应 [{"index": 0, "score": 0.92}]。
"""
import logging
import time

import httpx

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

_CONNECT_TIMEOUT = 10


class RerankError(Exception):
    """Rerank API 调用失败"""


class RerankService:
    def __init__(self, settings: Settings | None = None, transport=None) -> None:
        settings = settings or get_settings()
        self.base_url = (settings.rerank_api_base or "").rstrip("/")
        self.api_key = settings.rerank_api_key or ""
        self.model = settings.rerank_model or ""
        self.enabled = bool(self.base_url)
        self._client = httpx.Client(
            timeout=httpx.Timeout(30, connect=_CONNECT_TIMEOUT), transport=transport
        )

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def rerank(self, query: str, documents: list[str], top_n: int | None = None) -> list[tuple[int, float]]:
        """重排，返回 [(index, score)] 按相关度降序；失败抛 RerankError 由调用方兜底"""
        if not self.enabled:
            raise RerankError("未配置 rerank_api_base")
        payload: dict = {"query": query, "documents": documents}
        if self.model:
            payload["model"] = self.model
        if top_n:
            payload["top_n"] = top_n
        try:
            resp = self._client.post(
                f"{self.base_url}/rerank", json=payload, headers=self._headers()
            )
        except Exception as exc:
            raise RerankError(f"连接失败: {exc}") from exc
        if resp.status_code != 200:
            raise RerankError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        data = resp.json()
        results = data.get("results") if isinstance(data, dict) else data
        if not isinstance(results, list):
            raise RerankError(f"响应格式异常: {str(data)[:200]}")
        parsed: list[tuple[int, float]] = []
        for item in results:
            try:
                index = int(item["index"])
                score = float(item.get("relevance_score", item.get("score", 0.0)))
            except (KeyError, TypeError, ValueError) as exc:
                raise RerankError(f"结果项格式异常: {item}") from exc
            parsed.append((index, score))
        parsed.sort(key=lambda pair: -pair[1])
        return parsed

    def test_connection(self) -> dict:
        """连通性测试：最小重排请求"""
        start = time.perf_counter()
        if not self.enabled:
            return {
                "success": False,
                "message": "Rerank 连接测试未通过：未配置 API 地址（rerank_api_base）",
                "latency_ms": 0,
                "detail": {"api_base": ""},
            }
        try:
            order = self.rerank("测试查询", ["文档A", "文档B"], top_n=2)
            latency_ms = int((time.perf_counter() - start) * 1000)
            return {
                "success": True,
                "message": f"Rerank 连接成功（{self.base_url}，耗时 {latency_ms} ms）",
                "latency_ms": latency_ms,
                "detail": {"api_base": self.base_url, "model": self.model, "top": order[:2]},
            }
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start) * 1000)
            return {
                "success": False,
                "message": f"Rerank 连接测试未通过：{str(exc)[:200]}",
                "latency_ms": latency_ms,
                "detail": {"api_base": self.base_url, "error": str(exc)[:500]},
            }
