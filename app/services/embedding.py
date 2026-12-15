"""向量化 (Embedding) 服务 — OpenAI 兼容接口"""
import logging

from openai import OpenAI

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

# 连通性测试的请求超时（秒）
_TEST_TIMEOUT_SECONDS = 15


class EmbeddingService:
    """文本向量化服务, 支持单条与批量调用, 向量维度由配置校验"""

    def __init__(self, settings: Settings | None = None):
        settings = settings or get_settings()
        self.model = settings.embedding_model
        self.dim = settings.embedding_dim
        self.client = OpenAI(
            base_url=settings.embedding_api_base,
            api_key=settings.embedding_api_key,
        )

    def embed_text(self, text: str) -> list[float]:
        """单文本向量化, 返回一维向量"""
        return self.embed_batch([text])[0]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """批量向量化, 返回与输入顺序对齐的向量列表"""
        if not texts:
            return []
        response = self.client.embeddings.create(model=self.model, input=texts)
        # API 返回按 index 标识顺序, 排序后保证与输入 texts 对齐
        vectors = [item.embedding for item in sorted(response.data, key=lambda d: d.index)]
        for i, vector in enumerate(vectors):
            if len(vector) != self.dim:
                raise ValueError(
                    f"向量维度不匹配: 第 {i} 个向量维度为 {len(vector)}, 期望 {self.dim}"
                )
        return vectors

    def test_connection(self) -> dict:
        """连通性测试：对短文本做一次向量化，校验返回维度与配置一致。

        返回: {"success": bool, "message": str, "latency_ms": int, "detail": dict}
        """
        import time

        start = time.perf_counter()
        try:
            response = self.client.with_options(
                timeout=_TEST_TIMEOUT_SECONDS
            ).embeddings.create(model=self.model, input=["连通性测试"])
            vector = min(response.data, key=lambda d: d.index).embedding
            latency_ms = int((time.perf_counter() - start) * 1000)
            dim = len(vector)
            if dim != self.dim:
                return {
                    "success": False,
                    "message": (
                        f"Embedding 连接成功但向量维度不匹配：返回 {dim}，配置期望 {self.dim}"
                    ),
                    "latency_ms": latency_ms,
                    "detail": {"model": self.model, "dim": dim, "expected_dim": self.dim},
                }
            return {
                "success": True,
                "message": (
                    f"Embedding 连接成功（模型 {self.model}，维度 {dim}，耗时 {latency_ms} ms）"
                ),
                "latency_ms": latency_ms,
                "detail": {"model": self.model, "dim": dim},
            }
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start) * 1000)
            return {
                "success": False,
                "message": f"Embedding 连接测试未通过：{str(exc)[:200]}",
                "latency_ms": latency_ms,
                "detail": {"model": self.model, "error": str(exc)[:500]},
            }
