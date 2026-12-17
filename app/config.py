"""应用配置管理"""
from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # 数据库（二选一，后端类型由 URL 前缀决定）
    #   PostgreSQL: postgresql+psycopg2://user:pass@host:5432/dbname  （向量走 pgvector）
    #   MySQL:      mysql+pymysql://user:pass@host:3306/dbname?charset=utf8mb4  （向量存 JSON，应用层检索）
    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/iso_knowledge"

    @property
    def use_pgvector(self) -> bool:
        """是否使用 pgvector 向量检索（仅 PostgreSQL）。

        其他后端（如 MySQL）向量存 JSON 字段，相似度检索在应用层计算。
        """
        scheme = self.database_url.split("://", 1)[0].lower()
        return scheme.startswith("postgres")

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/1"
    celery_result_backend: str = "redis://localhost:6379/2"
    celery_task_always_eager: bool = False  # true 时任务同步执行（开发模式）

    # MinIO / 本地存储
    storage_backend: str = "minio"  # minio | local
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_bucket: str = "iso-documents"
    minio_secure: bool = False

    # LLM
    llm_api_base: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.1
    llm_max_tokens: int = 2048

    # Embedding
    embedding_api_base: str = "https://api.openai.com/v1"
    embedding_api_key: str = ""
    embedding_model: str = "text-embedding-3-small"
    embedding_dim: int = 1536

    # 解析
    parser_backend: str = "mineru"  # mineru | pymupdf
    parser_timeout: int = 300
    chunk_size: int = 512
    chunk_overlap: int = 64

    # MinerU API（远程解析/OCR；SaaS 或自部署 api-server，均走 /v1/tasks 统一契约）
    mineru_api_base: str = ""  # 空则回退本地 SDK/CLI
    mineru_api_key: str = ""
    mineru_tier: str = "standard"  # flash | basic | standard | advanced；仅 PDF/图片生效
    mineru_ocr_mode: str = "auto"  # auto | txt | ocr
    mineru_timeout: int = 600  # 解析任务轮询预算（秒）

    # Rerank 重排 API（Cohere 兼容 /rerank 契约；空地址则使用权重兜底）
    rerank_api_base: str = ""
    rerank_api_key: str = ""
    rerank_model: str = ""

    # 文档生命周期（审核发布流程）
    review_required: bool = False  # true 时新文档需人工审核后才发布
    review_cycle_days: int = 365  # 复核周期（天）

    # 安全（敏感内容与水印，均可后台配置）
    sensitive_words: str = ""  # 逗号/换行分隔
    sensitive_action: str = "mask"  # mask 脱敏 | block 拦截 | warn 仅提示
    watermark_enabled: bool = True
    watermark_template: str = "{username} · {employee_no} · {now}"
    watermark_opacity: float = 0.12
    watermark_angle: int = -22
    copy_protect: bool = True  # 预览区禁用复制/右键

    # OA / 钉钉集成连接（后台配置）
    oa_enabled: bool = False
    oa_api_base: str = ""
    oa_app_id: str = ""
    oa_app_secret: str = ""
    dingtalk_enabled: bool = False
    dingtalk_app_key: str = ""
    dingtalk_app_secret: str = ""
    dingtalk_agent_id: str = ""
    dingtalk_seed_userids: str = ""  # 通讯录同步种子 userid（逗号分隔），反查部门后爬取

    # 多域分类（JSON：域定义与默认操作权限、二级分类）
    doc_domains: str = ""

    # 检索
    retrieval_top_k: int = 10
    rerank_top_k: int = 5
    vector_weight: float = 0.7    # 兜底排序：向量相似度权重
    retrieval_exclude_versions: str = "obsolete"  # 问答检索排除的版本状态（逗号分隔；obsolete/historical）
    keyword_weight: float = 0.3   # 兜底排序：关键词重叠权重

    # 认证
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 720

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


@lru_cache
def get_settings() -> Settings:
    return Settings()
