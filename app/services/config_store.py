"""系统配置存储: 以 DB 为准读写配置，缺失项回落到 Settings 的 env 默认值"""
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import SystemConfig

# 初始化默认配置（init_defaults 幂等写入 DB）
DEFAULT_CONFIGS: list[dict] = [
    {"key": "llm_api_base", "value": "https://api.openai.com/v1", "category": "llm", "description": "LLM API 地址"},
    {"key": "llm_api_key", "value": "", "category": "llm", "description": "LLM API Key", "is_secret": True},
    {"key": "llm_model", "value": "gpt-4o-mini", "category": "llm", "description": "LLM 模型名称"},
    {"key": "llm_temperature", "value": "0.1", "category": "llm", "description": "LLM 温度"},
    {"key": "llm_max_tokens", "value": "2048", "category": "llm", "description": "LLM 最大 Token"},
    {"key": "embedding_api_base", "value": "https://api.openai.com/v1", "category": "embedding", "description": "Embedding API 地址"},
    {"key": "embedding_api_key", "value": "", "category": "embedding", "description": "Embedding API Key", "is_secret": True},
    {"key": "embedding_model", "value": "text-embedding-3-small", "category": "embedding", "description": "Embedding 模型"},
    {"key": "embedding_dim", "value": "1536", "category": "embedding", "description": "Embedding 维度"},
    {"key": "parser_backend", "value": "mineru", "category": "parser", "description": "解析器: mineru | pymupdf"},
    {"key": "chunk_size", "value": "512", "category": "parser", "description": "文本块大小"},
    {"key": "chunk_overlap", "value": "64", "category": "parser", "description": "文本块重叠"},
    {"key": "retrieval_top_k", "value": "10", "category": "retrieval", "description": "召回数量"},
    {"key": "rerank_top_k", "value": "20", "category": "retrieval", "description": "精排候选池大小（≥ 召回数时扩大精排范围）"},
    {"key": "vector_weight", "value": "0.7", "category": "retrieval", "description": "兜底排序向量权重（无 Rerank 时生效）"},
    {"key": "keyword_weight", "value": "0.3", "category": "retrieval", "description": "兜底排序关键词权重（无 Rerank 时生效）"},
    {"key": "mineru_api_base", "value": "", "category": "mineru", "description": "MinerU API 地址（SaaS 或自部署 api-server），留空回退本地 SDK"},
    {"key": "mineru_api_key", "value": "", "category": "mineru", "description": "MinerU API Key", "is_secret": True},
    {"key": "mineru_tier", "value": "standard", "category": "mineru", "description": "解析档位: flash / basic / standard / advanced"},
    {"key": "mineru_ocr_mode", "value": "auto", "category": "mineru", "description": "OCR 模式: auto / txt / ocr（扫描件选 ocr）"},
    {"key": "mineru_timeout", "value": "600", "category": "mineru", "description": "解析任务超时（秒）"},
    {"key": "rerank_api_base", "value": "", "category": "rerank", "description": "Rerank API 地址（Cohere 兼容 /rerank），留空使用权重兜底"},
    {"key": "rerank_api_key", "value": "", "category": "rerank", "description": "Rerank API Key", "is_secret": True},
    {"key": "rerank_model", "value": "", "category": "rerank", "description": "Rerank 模型名，如 bge-reranker-v2-m3"},
    {"key": "review_required", "value": "false", "category": "lifecycle", "description": "新文档需人工审核后发布（true/false）"},
    {"key": "review_cycle_days", "value": "365", "category": "lifecycle", "description": "文档复核周期（天）"},
    {"key": "sensitive_words", "value": "", "category": "security", "description": "敏感词库（逗号或换行分隔）"},
    {"key": "sensitive_action", "value": "mask", "category": "security", "description": "敏感词策略: mask 脱敏 / block 拦截 / warn 仅提示"},
    {"key": "watermark_enabled", "value": "true", "category": "security", "description": "预览水印开关"},
    {"key": "watermark_template", "value": "{username} · {employee_no} · {now}", "category": "security", "description": "水印模板（{username}/{employee_no}/{department}/{now}）"},
    {"key": "watermark_opacity", "value": "0.12", "category": "security", "description": "水印透明度 0-1"},
    {"key": "watermark_angle", "value": "-22", "category": "security", "description": "水印旋转角度"},
    {"key": "copy_protect", "value": "true", "category": "security", "description": "预览区禁用复制与右键"},
    {"key": "doc_domains", "value": "", "category": "domains", "description": "文档域定义 JSON（名称/默认权限/二级分类），留空用内置三域"},
    {"key": "oa_enabled", "value": "false", "category": "integration", "description": "泛微 OA 集成开关"},
    {"key": "oa_api_base", "value": "", "category": "integration", "description": "泛微 OA API 地址"},
    {"key": "oa_app_id", "value": "", "category": "integration", "description": "泛微集成应用 AppID"},
    {"key": "oa_app_secret", "value": "", "category": "integration", "description": "泛微 AppSecret", "is_secret": True},
    {"key": "dingtalk_enabled", "value": "false", "category": "integration", "description": "钉钉集成开关"},
    {"key": "dingtalk_app_key", "value": "", "category": "integration", "description": "钉钉应用 AppKey"},
    {"key": "dingtalk_app_secret", "value": "", "category": "integration", "description": "钉钉 AppSecret", "is_secret": True},
    {"key": "dingtalk_agent_id", "value": "", "category": "integration", "description": "钉钉应用 AgentId"},
]

_DEFAULT_META = {item["key"]: item for item in DEFAULT_CONFIGS}


class ConfigStore:
    """系统配置存取：DB 优先，缺失/空值回落 Settings 默认值"""

    def __init__(self, db_session: Session) -> None:
        self.db = db_session

    def get(self, key: str, default: str | None = None) -> str | None:
        row = self.db.query(SystemConfig).filter(SystemConfig.key == key).first()
        if row is not None and row.value is not None:
            return row.value

        # DB 无值 → 回落 Settings（env 默认值）
        settings = get_settings()
        if key in Settings.model_fields:
            val = getattr(settings, key)
            if val is None:
                return default
            return val if isinstance(val, str) else str(val)
        return default

    def get_all(self) -> list[dict]:
        rows = self.db.query(SystemConfig).order_by(SystemConfig.category, SystemConfig.key).all()
        return [
            {
                "key": row.key,
                "value": row.value,
                "category": row.category,
                "description": row.description,
                "is_secret": row.is_secret,
            }
            for row in rows
        ]

    def set(self, key: str, value: str | None) -> None:
        self._upsert(key, value)
        self.db.commit()

    def set_batch(self, items: dict[str, str | None]) -> None:
        for key, value in items.items():
            self._upsert(key, value)
        self.db.commit()

    def get_settings(self, overrides: dict[str, str | None] | None = None) -> Settings:
        """用 DB 配置覆盖 env 默认值，返回新的 Settings 实例。

        overrides: 临时覆盖值（如管理后台表单中尚未保存的内容），优先级高于 DB。
        空字符串视为「不覆盖」（与密钥留空不修改的交互一致）；
        非法值抛出 ValueError，由调用方转为用户可读的错误。
        """
        merged = get_settings().model_dump()
        for row in self.db.query(SystemConfig).all():
            if row.value is None:
                continue
            field = Settings.model_fields.get(row.key)
            if field is None:
                continue
            try:
                merged[row.key] = TypeAdapter(field.annotation).validate_python(row.value)
            except ValidationError:
                # 非法值不覆盖，保留 env 默认
                continue
        for key, value in (overrides or {}).items():
            if value is None or value == "":
                continue
            field = Settings.model_fields.get(key)
            if field is None:
                continue
            try:
                merged[key] = TypeAdapter(field.annotation).validate_python(value)
            except ValidationError as exc:
                raise ValueError(f"配置项 {key} 的值无效: {value}") from exc
        return Settings(**merged)

    def _upsert(self, key: str, value: str | None) -> None:
        row = self.db.query(SystemConfig).filter(SystemConfig.key == key).first()
        if row is not None:
            row.value = value
            return
        meta = _DEFAULT_META.get(key, {})
        self.db.add(
            SystemConfig(
                key=key,
                value=value,
                category=meta.get("category", "common"),
                description=meta.get("description"),
                is_secret=meta.get("is_secret", False),
            )
        )


def init_defaults(db_session: Session) -> None:
    """将 DEFAULT_CONFIGS 中 DB 不存在的 key 插入（幂等）"""
    existing = {row.key for row in db_session.query(SystemConfig).all()}
    for item in DEFAULT_CONFIGS:
        if item["key"] in existing:
            continue
        db_session.add(
            SystemConfig(
                key=item["key"],
                value=item.get("value"),
                category=item["category"],
                description=item.get("description"),
                is_secret=item.get("is_secret", False),
            )
        )
    db_session.commit()
