"""用户模型"""
import enum
from datetime import datetime
from sqlalchemy import JSON, DateTime, Enum, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class UserRole(str, enum.Enum):
    ADMIN = "admin"
    USER = "user"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    display_name: Mapped[str | None] = mapped_column(String(128))
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.USER)
    permission_tags: Mapped[list | None] = mapped_column(JSON, default=list, comment="权限标签")
    employee_no: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="工号（OA 同步主键）")
    department: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="部门")
    department_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("departments.id"), nullable=True, comment="所属部门（部门表外键）"
    )
    position: Mapped[str | None] = mapped_column(String(128), nullable=True, comment="岗位")
    domain_access: Mapped[list | None] = mapped_column(
        JSON, default=list, comment="可访问文档域，空=全部域"
    )
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    last_login: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
