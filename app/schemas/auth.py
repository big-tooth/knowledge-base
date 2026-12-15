"""认证相关 Schema"""
from datetime import datetime
from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9_]+$")
    password: str = Field(..., min_length=6, max_length=128)
    display_name: str | None = Field(None, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    username: str


class UserOut(BaseModel):
    id: int
    username: str
    display_name: str | None
    role: str
    employee_no: str | None = None
    department: str | None = None
    department_id: int | None = None
    position: str | None = None
    domain_access: list[str] | None = None
    is_active: bool
    created_at: datetime
    last_login: datetime | None

    model_config = {"from_attributes": True}


class UserCreate(BaseModel):
    """管理员创建用户"""

    username: str
    password: str
    display_name: str | None = None
    role: str = "user"
    employee_no: str | None = None
    department_id: int | None = None
    position: str | None = None
    permission_tags: list[str] | None = None
    domain_access: list[str] | None = None


class UserUpdate(BaseModel):
    """管理员维护用户组织信息与访问范围（OA 同步的本地落点）"""

    employee_no: str | None = None
    department: str | None = None
    department_id: int | None = None
    position: str | None = None
    domain_access: list[str] | None = None
    permission_tags: list[str] | None = None
    role: str | None = None
