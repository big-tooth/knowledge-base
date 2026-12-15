"""前端运行所需配置（水印/防复制/文档域），登录即可读"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models import User
from app.services.config_store import ConfigStore
from app.services.domains import list_domains

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("")
def get_app_settings(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """水印样式、防复制与文档域选项（管理后台配置的前端消费口）"""
    cfg = ConfigStore(db).get_settings()
    return {
        "watermark": {
            "enabled": bool(cfg.watermark_enabled),
            "template": cfg.watermark_template,
            "opacity": float(cfg.watermark_opacity or 0.12),
            "angle": int(cfg.watermark_angle if cfg.watermark_angle is not None else -22),
            "copy_protect": bool(cfg.copy_protect),
        },
        "domains": list_domains(cfg),
    }
