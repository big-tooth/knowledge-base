"""多域分类：文档域定义（后台 doc_domains JSON 配置，含默认操作权限与二级分类）"""
import json

from app.config import get_settings

DEFAULT_DOMAINS = {
    "iso": {"name": "ISO标准", "ops": {"preview": True, "query": True, "download": True, "edit": True}, "categories": []},
    "admin_system": {"name": "行政制度", "ops": {"preview": True, "query": True, "download": False, "edit": False}, "categories": []},
    "dept_rule": {"name": "部门规章", "ops": {"preview": True, "query": True, "download": False, "edit": False}, "categories": []},
}

_CACHE: dict = {"map": None}


def load_domains(raw: str | None) -> dict:
    """解析 doc_domains JSON；非法或为空时回落内置三域"""
    if not raw:
        return {k: dict(v) for k, v in DEFAULT_DOMAINS.items()}
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return {k: dict(v) for k, v in DEFAULT_DOMAINS.items()}
    if not isinstance(data, dict) or not data:
        return {k: dict(v) for k, v in DEFAULT_DOMAINS.items()}
    merged = {}
    for key, val in data.items():
        if not isinstance(val, dict):
            continue
        key = str(key).strip().lower()
        base = dict(DEFAULT_DOMAINS.get(key, {}))
        base.update(val)
        merged[key] = base
    return merged or {k: dict(v) for k, v in DEFAULT_DOMAINS.items()}


def get_domains_map(db=None) -> dict:
    """域定义映射；带 db 时从配置刷新缓存，否则读缓存"""
    if db is not None:
        try:
            from app.services.config_store import ConfigStore

            _CACHE["map"] = load_domains(ConfigStore(db).get_settings().doc_domains)
        except Exception:
            pass
    return _CACHE["map"] or {k: dict(v) for k, v in DEFAULT_DOMAINS.items()}


def list_domains(cfg=None) -> list[dict]:
    raw = getattr(cfg, "doc_domains", None) if cfg is not None else None
    domains = load_domains(raw)
    return [{"key": key, **val} for key, val in domains.items()]
