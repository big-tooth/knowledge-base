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


@router.post("/dingtalk-login", response_model=TokenResponse)
def dingtalk_login(req: dict, db: Session = Depends(get_db)):
    """钉钉 H5 免登：授权码换 userid（工号）→ 本地登录态"""
    code = str(req.get("code") or "").strip()
    if not code:
        raise HTTPException(status_code=422, detail="code 必填")
    from app.services.config_store import ConfigStore
    from app.services.dingtalk import DingTalkError, DingTalkService

    service = DingTalkService(settings=ConfigStore(db).get_settings())
    try:
        info = service.get_user_by_code(code)
    except DingTalkError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    userid = info.get("userid")
    user = db.query(User).filter(User.employee_no == userid).first()
    if user is None:
        raise HTTPException(status_code=401, detail="钉钉账号未同步到知识库，请先由管理员同步通讯录")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="账号已禁用")
    user.last_login = datetime.utcnow()
    db.commit()
    return TokenResponse(
        access_token=auth_server.create_token(user.id, user.username, user.role.value),
        role=user.role.value,
        username=user.username,
    )


@router.post("/change-password")
def change_password(
    req: dict,
    db: Session = Depends(get_db),
    current: User = Depends(get_current_user),
):
    """用户自助修改密码（校验原密码）"""
    old_password = str(req.get("old_password") or "")
    new_password = str(req.get("new_password") or "")
    if not auth_server.verify_password(old_password, current.password_hash):
        raise HTTPException(status_code=400, detail="原密码不正确")
    if len(new_password) < 6:
        raise HTTPException(status_code=422, detail="新密码至少 6 位")
    if old_password == new_password:
        raise HTTPException(status_code=422, detail="新密码不能与原密码相同")
    current.password_hash = auth_server.hash_password(new_password)
    db.commit()
    from app.services.audit import record as audit_record

    audit_record(db, current.username, "permission_change", "user", current.id, {"action": "change_password"})
    return {"changed": True}


@router.get("/me", response_model=UserOut)
def get_me(user: User = Depends(get_current_user)):
    return UserOut.model_validate(user)
