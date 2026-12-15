"""LLM 服务：OpenAI 兼容接口封装与 RAG 引用式问答"""
import logging
import re
from typing import cast

import openai
from openai.types.chat import ChatCompletionMessageParam

from app.config import Settings, get_settings

logger = logging.getLogger(__name__)

# 引用标注格式: [来源: 标准号 版本, 条款号]
_CITATION_PATTERN = re.compile(r"\[来源[:：]\s*([^\]]+)\]")

# 连通性测试的请求超时（秒）
_TEST_TIMEOUT_SECONDS = 15

_SYSTEM_PROMPT = (
    "你是一个通用知识库的智能问答助手，服务于离散型制造业企业的标准查询场景。\n"
    "\n"
    "回答规则：\n"
    "1. 仅基于用户消息中提供的【标准条款内容】回答，禁止编造、推测或引入条款内容之外的信息。\n"
    "2. 每一处结论都必须标注引用来源，格式为 [来源: 标准号 版本, 条款号]，"
    "例如 [来源: ISO 9001 2015, 条款 4.1]；条款号缺失时可省略条款号部分。\n"
    "3. 若标准条款内容不足以回答问题，必须明确说明「根据现有标准条款内容，无法回答该问题」，"
    "并指出缺少哪方面的条款信息，不得给出猜测性答案。\n"
    "4. 严谨区分规范性要求与资料性说明：\n"
    "   - 规范性条款（shall/should/may，对应「应/不得/宜/可」）：保留原文的约束力表述，"
    "不得擅自加强或减弱要求的强度。\n"
    "   - 资料性内容（注、示例、资料性附录）：明确标注为「资料性说明」，不得作为强制要求陈述。\n"
    "5. 涉及多个条款或多个标准时，逐一标注来源，不要合并引用。\n"
    "6. 使用简体中文回答，术语沿用标准原文中的规范表述。\n"
    "7. 【标准条款内容】中的图片以 Markdown 图片语法给出（如 ![图 1 阀体颈部](/api/documents/2/images/xxx.jpg)）。"
    "当答案涉及图示、结构、型式、示意图时，必须在回答中以 Markdown 图片语法原样引用对应图片（URL 不要改动），"
    "图片说明沿用原文图题；不要用文字描述替代图片引用。"
)


def _format_context(context_chunks: list[dict]) -> str:
    """将检索到的条款块格式化为带出处标注的上下文文本。"""
    if not context_chunks:
        return "【标准条款内容】\n（未检索到相关条款）"

    blocks = ["【标准条款内容】"]
    for i, chunk in enumerate(context_chunks, start=1):
        clause_no = chunk.get("clause_no") or "无"
        page_no = chunk.get("page_no")
        blocks.append(
            f"[{i}] 文档标题: {chunk.get('document_title') or '未知'}\n"
            f"标准号: {chunk.get('standard_no') or '未知'}\n"
            f"版本: {chunk.get('version') or '未知'}\n"
            f"条款号: {clause_no}\n"
            f"页码: {page_no if page_no is not None else '无'}\n"
            f"内容:\n{chunk.get('content') or ''}"
        )
    return "\n\n".join(blocks)


class LLMService:
    """LLM 服务：统一封装 OpenAI 兼容接口调用与引用式 RAG 问答。"""

    def __init__(self, settings: Settings | None = None) -> None:
        settings = settings or get_settings()
        self.client = openai.OpenAI(
            base_url=settings.llm_api_base,
            api_key=settings.llm_api_key,
        )
        self.model = settings.llm_model
        self.temperature = settings.llm_temperature
        self.max_tokens = settings.llm_max_tokens

    def chat(
        self,
        messages: list[dict],
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> str:
        """调用 LLM 完成一轮对话。

        messages 格式: [{"role": "system"|"user"|"assistant", "content": "..."}]
        """
        response = self.client.chat.completions.create(
            model=self.model,
            messages=cast(list[ChatCompletionMessageParam], messages),
            temperature=self.temperature if temperature is None else temperature,
            max_tokens=self.max_tokens if max_tokens is None else max_tokens,
        )
        content = response.choices[0].message.content
        return content if content is not None else ""

    def rewrite_question(self, question: str, conversation_history: list[dict]) -> str:
        """结合多轮上下文把问题改写为独立完整的检索查询；失败时返回原问题。"""
        if not conversation_history:
            return question
        try:
            history_lines = []
            for item in conversation_history[-6:]:
                role = "用户" if item.get("role") == "user" else "助手"
                history_lines.append(f"{role}：{str(item.get('content') or '')[:200]}")
            messages = [
                {
                    "role": "system",
                    "content": (
                        "你是检索查询改写器。结合对话上下文，把用户最新的问题改写成一个独立、完整的检索查询："
                        "补全指代（它/该标准/上面那个等），保留标准号、条款号与专业术语原文。"
                        "只输出改写后的查询文本，不要任何解释；问题本身已独立完整时原样输出。"
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"对话上下文：\n{chr(10).join(history_lines)}\n\n"
                        f"最新问题：{question}\n\n改写后的检索查询："
                    ),
                },
            ]
            rewritten = self.chat(messages, max_tokens=256).strip()
            return rewritten or question
        except Exception as exc:
            logger.warning("问题改写失败，使用原问题检索: %s", exc)
            return question

    def test_connection(self) -> dict:
        """连通性测试：发送最小对话请求，验证 API 地址 / Key / 模型是否可用。

        返回: {"success": bool, "message": str, "latency_ms": int, "detail": dict}
        """
        import time

        start = time.perf_counter()
        try:
            response = self.client.with_options(
                timeout=_TEST_TIMEOUT_SECONDS
            ).chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": "请只回复两个字母：OK"}],
                max_tokens=8,
            )
            latency_ms = int((time.perf_counter() - start) * 1000)
            reply = (response.choices[0].message.content or "").strip()
            return {
                "success": True,
                "message": f"LLM 连接成功（模型 {self.model}，耗时 {latency_ms} ms）",
                "latency_ms": latency_ms,
                "detail": {"model": self.model, "reply": reply[:50]},
            }
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start) * 1000)
            return {
                "success": False,
                "message": f"LLM 连接测试未通过：{str(exc)[:200]}",
                "latency_ms": latency_ms,
                "detail": {"model": self.model, "error": str(exc)[:500]},
            }

    def chat_with_citations(
        self,
        question: str,
        context_chunks: list[dict],
        conversation_history: list[dict] | None = None,
    ) -> dict:
        """基于检索到的条款块生成带引用标注的答案。

        context_chunks 格式: [{document_title, standard_no, version,
        clause_no, page_no, content, ...}]
        conversation_history 格式: [{"role": "user"|"assistant", "content": "..."}]

        返回: {"answer": str, "citations_used": list[str]}
        """
        messages: list[dict] = [{"role": "system", "content": _SYSTEM_PROMPT}]
        if conversation_history:
            for item in conversation_history:
                messages.append(
                    {"role": item["role"], "content": item["content"]}
                )

        user_content = (
            f"{_format_context(context_chunks)}\n\n【问题】\n{question}"
        )
        messages.append({"role": "user", "content": user_content})

        answer = self.chat(messages)

        # 从答案中提取 [来源: ...] 标注，去重并保持出现顺序
        citations_used: list[str] = []
        for cite in _CITATION_PATTERN.findall(answer):
            cite = cite.strip()
            if cite and cite not in citations_used:
                citations_used.append(cite)

        return {"answer": answer, "citations_used": citations_used}
