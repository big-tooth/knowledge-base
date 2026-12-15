"""文档相关 Pydantic schema"""
from datetime import datetime
from pydantic import BaseModel, Field


class DocumentCreate(BaseModel):
    title: str = Field(..., description="标准名称")
    standard_no: str = Field(..., description="标准号 如 ISO 9001")
    version: str = Field("", description="版本 如 2015")
    publish_date: str = Field("", description="发布日期")
    permission_tags: dict = Field(default_factory=dict, description="权限标签")


class DocumentOut(BaseModel):
    id: int
    title: str
    standard_no: str
    version: str
    publish_date: str
    file_name: str
    status: str
    parse_error: str | None = None
    version_state: str = "current"
    superseded_by_id: int | None = None
    quality_score: int | None = None
    quality_passed: bool | None = None
    doc_domain: str = "iso"
    category: str | None = None
    ops_mask: dict | None = None
    can_download: bool = True
    review_state: str | None = None
    review_note: str | None = None
    next_review_at: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocumentUploadResponse(BaseModel):
    id: int
    status: str
    message: str
