"""管理端配置 Schema"""
from pydantic import BaseModel, Field


class ConfigItem(BaseModel):
    key: str
    value: str | None
    category: str
    description: str | None
    is_secret: bool = False


class ConfigUpdate(BaseModel):
    value: str | None = Field(None, description="配置值，null 表示清空")


class ConfigBatchUpdate(BaseModel):
    items: dict[str, str | None] = Field(..., description="key -> value 映射")


class ConnectionTestRequest(BaseModel):
    provider: str = Field(..., description="测试对象: llm | embedding")
    values: dict[str, str | None] = Field(
        default_factory=dict,
        description="临时覆盖的配置值（如表单中未保存的内容），空值表示沿用已保存配置",
    )


class ConnectionTestResult(BaseModel):
    provider: str
    success: bool
    message: str
    latency_ms: int | None = None
    detail: dict | None = None
