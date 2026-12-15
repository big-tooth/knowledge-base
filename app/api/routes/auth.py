"""认证路由: 注册、登录、当前用户"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import User, UserRole
from app.schemas import LoginRequest, RegisterRequest, TokenResponse, UserOut
from app.services.auth import auth_server

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse)
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.username == req.username).first()
    if existing is not None:
        raise HTTPException(status_code=400, detail="用户名已存在")

    # 系统中无任何用户时，首个注册用户自动成为管理员
    role = UserRole.ADMIN if db.query(User).count() == 0 else UserRole.USER

    user = User(
        username=req.username,
        password_hash=auth_server.hash_password(req.password),
        display_name=req.display_name,
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()

    return TokenResponse(
        access_token=auth_server.create_token(user.id, user.username, user.role.value),
        role=user.role.value,
        username=user.username,
    )


@router.post("/login", response_model=TokenResponse)
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == req.username).first()
    if user is None or not auth_server.verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="账号已禁用")

    user.last_login = datetime.utcnow()
    db.commit()
    from app.services.audit import record as audit_record

    audit_record(db, user.username, "login", "user", user.id)

    return TokenResponse(
        access_token=auth_server.create_token(user.id, user.username, user.role.value),
        role=user.role.value,
        username=user.username,
    )


@router.get("/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user)):
    return UserOut.model_validate(user)
