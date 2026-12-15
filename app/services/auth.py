"""认证服务: 密码哈希、JWT 签发与校验、FastAPI 认证依赖"""
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import User, UserRole

# Authorization: Bearer <token>
_bearer_scheme = HTTPBearer(auto_error=False)


class AuthServer:
    """密码哈希 + JWT 签发/校验，密钥与过期时间取自 Settings"""

    def __init__(self) -> None:
        settings = get_settings()
        self.jwt_secret = settings.jwt_secret
        self.jwt_algorithm = settings.jwt_algorithm
        self.jwt_expire_minutes = settings.jwt_expire_minutes
        self._pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

    def hash_password(self, password: str) -> str:
        return self._pwd_context.hash(password)

    def verify_password(self, plain: str, hashed: str) -> bool:
        try:
            return self._pwd_context.verify(plain, hashed)
        except (ValueError, TypeError):
            return False

    def create_token(self, user_id: int, username: str, role: str) -> str:
        expire = datetime.now(timezone.utc) + timedelta(minutes=self.jwt_expire_minutes)
        payload = {
            "sub": str(user_id),
            "id": user_id,
            "username": username,
            "role": role,
            "exp": expire,
        }
        return jwt.encode(payload, self.jwt_secret, algorithm=self.jwt_algorithm)

    def decode_token(self, token: str) -> dict:
        try:
            return jwt.decode(token, self.jwt_secret, algorithms=[self.jwt_algorithm])
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=401,
                detail="无效或过期的认证凭证",
                headers={"WWW-Authenticate": "Bearer"},
            ) from exc


# 全局实例：路由与依赖共用同一密码上下文与密钥配置
auth_server = AuthServer()


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """从 Authorization: Bearer 头解析 token，返回当前登录用户"""
    if credentials is None:
        raise HTTPException(
            status_code=401,
            detail="未提供认证凭证",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = auth_server.decode_token(credentials.credentials)
    user_id = payload.get("id", payload.get("sub"))
    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="无效的认证凭证",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user_id = int(user_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=401,
            detail="无效的认证凭证",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="用户不存在或凭证无效",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.is_active:
        raise HTTPException(status_code=403, detail="账号已禁用")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    """在 get_current_user 基础上要求管理员角色"""
    if user.role != UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="需要管理员权限")
    return user
