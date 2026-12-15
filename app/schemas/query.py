"""问答相关 Pydantic schema"""
from pydantic import BaseModel, Field


class Citation(BaseModel):
    document_id: int
    document_title: str
    standard_no: str
    version: str
    clause_no: str | None = None
    section: str | None = None
    page_no: int | None = None
    content: str = Field(..., description="原文片段")
    score: float = Field(0.0, description="相关度得分")


class QueryRequest(BaseModel):
    question: str = Field(..., description="用户问题")
    conversation_id: int | None = Field(None, description="会话ID, 为空则新建")
    user_id: str = Field("anonymous", description="用户标识")
    top_k: int = Field(5, ge=1, le=20, description="召回数量")
    standard_filter: str | None = Field(None, description="限定标准号过滤")


class ChatMessage(BaseModel):
    role: str
    content: str
    citations: list[Citation] = Field(default_factory=list, description="引用来源列表")


class QueryResponse(BaseModel):
    answer: str = Field(..., description="自然语言回答")
    citations: list[Citation] = Field(default_factory=list, description="引用来源列表")
    conversation_id: int
    confidence: float = Field(0.0, description="置信度 0-1")
    is_low_confidence: bool = Field(False, description="低置信度标记")
    unverified_citations: list[str] = Field(
        default_factory=list, description="回答中未能在检索结果核验的来源标注"
    )
    rewritten_query: str | None = Field(
        None, description="多轮上下文改写后的检索查询（未改写时为 null）"
    )
