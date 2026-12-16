# 开发指南

本文档面向开发人员，涵盖本地开发环境搭建、项目结构、编码规范、测试与常见扩展任务。

## 1. 环境要求

- Python **3.10+**（推荐 3.12）
- PostgreSQL 16 + pgvector 或 MySQL 8.0+（二选一）
- Redis
- 可选：MinerU（`pip install -e ".[mineru]"`，未安装时自动降级 PyMuPDF）

## 2. 本地开发环境

### 2.1 安装依赖

```bash
git clone <仓库地址>
cd 知识库

# 基础依赖 + 开发工具（pytest、ruff 等）
pip install -e ".[dev]"

# 可选：MinerU 解析引擎
pip install -e ".[mineru]"
```

### 2.2 配置

```bash
cp .env.example .env
# 编辑 .env：数据库连接、LLM_API_KEY、EMBEDDING_API_KEY
```

开发模式关键配置：

```ini
# 任务同步执行，无需启动 Celery Worker
CELERY_TASK_ALWAYS_EAGER=true

# 本地文件存储，无需 MinIO/RustFS
STORAGE_BACKEND=local
```

### 2.3 建表

```powershell
# PostgreSQL 需先建库并启用扩展
psql -U postgres -c "CREATE DATABASE iso_knowledge;"
psql -U postgres -d iso_knowledge -c "CREATE EXTENSION IF NOT EXISTS vector;"

# 建表（create_all，启动时也会自动执行）
python -c "from app.database import init_db; init_db()"
```

### 2.4 启动

```bash
# 方式一：Eager 模式（单进程，适合快速开发）
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 方式二：完整模式（API + Worker 分离）
# 终端 1
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
# 终端 2
celery -A app.tasks.celery_app worker --loglevel=info --pool=solo
```

或使用一键脚本：`.\scripts\run-native.ps1 -Eager`。

### 2.5 验证

- Web：`http://localhost:8000`
- Swagger：`http://localhost:8000/docs`
- 健康检查：`curl http://localhost:8000/api/health`

## 3. 项目结构

```
app/
├── main.py                 # FastAPI 入口：CORS、路由挂载、静态文件、启动初始化
├── config.py               # Settings（pydantic-settings，读 .env）
├── database.py             # 引擎、Session、get_db、init_db (create_all)
├── models/                 # SQLAlchemy 模型
│   ├── document.py         # documents 表 + DocumentStatus 枚举
│   ├── chunk.py            # chunks 表
│   ├── conversation.py     # conversations / messages 表
│   ├── user.py             # users 表 + UserRole 枚举
│   └── config_store.py     # system_configs 表
├── schemas/                # Pydantic 请求/响应模型
│   ├── document.py         # DocumentCreate/Out/UploadResponse
│   ├── query.py            # QueryRequest/Response、Citation、ChatMessage
│   ├── auth.py             # Login/Register/TokenResponse/UserOut
│   └── admin.py            # ConfigItem/ConfigUpdate/ConfigBatchUpdate
├── services/
│   ├── parser/
│   │   ├── pipeline.py     # parse_document 入口，MinerU→PyMuPDF 降级、超时控制
│   │   ├── chunker.py      # 条款感知切分（页眉页脚过滤、条款分组、token 装箱）
│   │   ├── mineru_parser.py
│   │   └── pymupdf_parser.py
│   ├── embedding.py        # EmbeddingService（单条/批量，维度校验）
│   ├── vector_store.py     # VectorStore + ChunkVector（pgvector / JSON 双后端）
│   ├── retrieval.py        # RetrievalService（检索 + rerank + 问答组装）
│   ├── llm.py              # LLMService（OpenAI 兼容、RAG 提示词、引用提取）
│   ├── storage.py          # StorageService（RustFS/MinIO → 本地降级）
│   ├── auth.py             # AuthServer、get_current_user、require_admin
│   └── config_store.py     # ConfigStore（DB 优先）+ DEFAULT_CONFIGS + init_defaults
├── api/
│   ├── deps.py             # 依赖注入工厂
│   └── routes/             # auth / documents / query / admin / health
└── tasks/
    ├── celery_app.py       # Celery 实例与全局配置
    └── pipeline.py         # process_document 知识生产任务

web/                        # 前端（原生 HTML/CSS/JS，无构建步骤）
├── login.html              # 登录/注册
├── index.html + app.js     # 用户主界面（上传 + 问答）
├── style.css
└── admin/                  # 管理后台（index.html + app.js + style.css）

tests/                      # pytest 单元测试
scripts/                    # check-deps / init-db / run-native（PS1 + BAT）
```

## 4. 编码约定

- **语言**：代码注释与文档使用简体中文；标识符用英文
- **Lint**：ruff，行宽 100，目标 Python 3.10
  ```bash
  ruff check app tests
  ruff format app tests
  ```
- **分层**：路由只做参数校验与编排，业务逻辑放 `services/`，通过 `api/deps.py` 注入
- **配置**：业务配置一律走 `ConfigStore`（DB 优先），基础设施配置走 `Settings`；不要在业务代码中直接读 `os.environ`
- **错误处理**：对外用 `HTTPException(status_code, detail=中文描述)`；后台任务失败写 `status=FAILED` + `parse_error`

### 4.1 新增 API 端点

1. 在 `app/schemas/` 定义请求/响应模型
2. 在 `app/api/routes/` 对应文件（或新建文件）添加路由，前缀 `/api`
3. 需要认证时加 `user: User = Depends(get_current_user)`；管理端加 `Depends(require_admin)`
4. 在 `app/main.py` 中 `include_router`
5. 补充 `tests/test_api.py` 测试
6. 更新 `docs/api-reference.md`

### 4.2 新增系统配置项

1. 在 `app/services/config_store.py` 的 `DEFAULT_CONFIGS` 添加条目（含 category、description、is_secret）
2. 在 `app/config.py` 的 `Settings` 添加同名字段与默认值
3. 启动时 `init_defaults` 自动幂等写入 DB，管理后台自动出现该项

### 4.3 修改解析/切分逻辑

- 解析器入口：`app/services/parser/pipeline.py`（降级与超时在此控制）
- 切分规则：`app/services/parser/chunker.py`（条款正则 `_CLAUSE_RE`、附录正则 `_APPENDIX_RE`、页眉页脚过滤阈值）
- 修改后补充 `tests/test_chunker.py` / `test_parser_pipeline.py` 用例

## 5. 测试

### 5.1 运行

```bash
pytest                 # 全部
pytest tests/test_chunker.py -v   # 单文件
pytest -k clause       # 按名称过滤
```

配置位于 `pyproject.toml`：`testpaths = ["tests"]`，`asyncio_mode = "auto"`。

### 5.2 测试清单（141 个）

> 覆盖：解析切分 / 存储 / OCR 客户端 / 权限 / 质检 / 卡片 / 版本 / 生命周期 / 精排 / 敏感词 / 域 / 对比 / 钉钉 / 组织管理 / bad case / 审计 / schema / API。

| 文件 | 数量 | 覆盖内容 |
|------|------|----------|
| test_chunker.py | 8 | token 计数、空输入、无条款切分、条款元数据、重叠、序号连续、页眉页脚过滤 |
| test_parser_pipeline.py | 5 | 空 PDF、非法字节、解析器不可用降级、PyMuPDF 正常解析 |
| test_parser_smoke.py | 6 | 冒烟：token 计数、空输入、无条款、附录处理、chunk 必需键、解析异常优雅处理 |
| test_schemas.py | 4 | Citation、QueryRequest、QueryResponse、DocumentOut 模型校验 |
| test_api.py | 4 | 健康检查、OpenAPI 文档、缺文件上传 422、缺问题字段 422 |
| test_admin_connection.py | 7 | 模型连接测试接口：LLM/Embedding/MinerU、非法 provider 422、需管理员鉴权、表单覆盖值传递、非法覆盖值 422 |
| test_storage.py | 4 | 存储服务：缺桶自动建桶、已有桶不重建、S3 认证错误不降级、连接异常降级本地 |
| test_mineru_api.py | 6 | MinerU API 客户端：创建→上传→轮询→下载全链路、任务失败、轮询超时、连通测试成功/鉴权失败/未配置 |
| test_vector_dim.py | 3 | 向量维度同步：维度变更迁移、维度一致不动、列缺失不动 |
| test_image_refs.py | 2 | 图片引用改写：相对引用改 API 地址、非图片内容不动 |
| test_doc_file.py | 2 | 文档预览/下载接口：inline 预览、attachment 下载 |
| test_doc_file.py 补充 | +1 | 权限门禁：带标签文档对无标签用户不可见 |
| test_storage.py 补充 | +2 | 前缀删除：本地目录删除、远端对象列举删除 |
| test_permissions.py | 5 | 权限标签：归一化、公开可见、管理员全可见、交集判断、可见文档列表 |
| test_history_citations.py | 1 | 会话历史回传引用卡片 |
| test_citation_verify.py | 6 | 引用核验：标准+条款匹配、条款不符、标准不符、纯标准引用、空值忽略、内容提及有据 |
| test_rewrite_question.py | 5 | 问题改写：LLM 改写、无历史跳过、异常回退、改写查询用于检索、路由透传防回归 |
| test_versioning.py | 6 | 版本管理：标准号归一化、版本排序、自动标历史、归一分组、作废不覆盖、年份后缀推断 |
| test_quality.py | 6 | 知识质检：合格通过、空内容不通过、重复上传不通过、历史版本告警、自动打标签、最新报告判定 |
| test_cards.py | 5 | 知识卡片：候选类型识别、数量上限、JSON 解析归一化、非法输出拒绝、LLM 失败兜底 |
| test_permissions.py 补充 | +4 | 权限 v2：域默认操作、掩码覆盖、域访问限制、操作门禁 |
| test_search_filters.py | 2 | 高级检索：章节范围判定（含子条款边界）、检索条件透传 |
| test_clause_heading.py | 2 | 条款号提取：Markdown 标题形式、普通条款行 |
| test_audit.py | 3 | 审计：记录落库、异常不影响业务、列表过滤 |
| test_parse_quality.py | 4 | 解析质检：页眉残留、条款缺口、标准号一致性、指标统计 |
| test_rerank.py | 6 | 精排：Cohere/TEI 响应解析、未配置禁用、连接测试、失败兜底、精排重排 |
| test_lifecycle.py | 5 | 生命周期：送审、直发、跳过非发布、通过发布、驳回留痕 |
| test_config_save.py | 2 | 配置保存：批量/单项接口回归（防审计埋点缺参） |
| test_security.py | 4 | 敏感词：词库解析、脱敏、拦截、提示与放行 |
| test_domains.py | 3 | 多域分类：内置三域、自定义覆盖、非法回落 |
| test_compare.py | 1 | 条款对比：新增/删除/修改/未变分类 |
| test_dingtalk.py | 5 | 钉钉：token 缓存、种子爬取通讯录、工作通知/免登、未配置报错、人员同步 |
| test_org_management.py | 8 | 组织管理与运营：部门/用户/改密/会话历史/看板/bad case 校验 |

### 5.3 测试原则

- 测试不依赖外部网络：LLM/Embedding 不在单测中真实调用
- 解析测试用合成 PDF 字节与 monkeypatch 模拟解析器
- 修改业务逻辑时，先写/改测试再改实现

## 6. 数据库说明

- MVP 阶段用 `Base.metadata.create_all` 建表（`init_db`），无迁移版本管理
- `alembic` 已列入依赖但未配置；**生产建议引入 Alembic 管理表结构变更**
- 双后端差异仅在向量层（见 `app/services/vector_store.py`）：
  - PostgreSQL：`pgvector.sqlalchemy.Vector` 列类型，SQL `<=>` cosine 检索
  - 其他（MySQL）：JSON 列存 float 列表，应用层 numpy 计算
  - 判断逻辑：`Settings.use_pgvector`（`DATABASE_URL` 前缀是否为 postgres）

## 7. Celery 任务

- 应用实例：`app/tasks/celery_app.py`，broker/db 分别用 Redis db 1 / db 2
- 业务任务：`app/tasks/pipeline.py` 的 `process_document`
- 开发模式：`CELERY_TASK_ALWAYS_EAGER=true` 时任务在 API 进程内同步执行
- Windows 下 Worker 使用 `--pool=solo`
- 任务幂等：重跑前先删除该文档旧 chunks

## 8. 前端开发

- 无构建工具，直接修改 `web/` 下文件，刷新浏览器生效
- 静态资源引用带 `?v=YYYYMMDD` 版本参数（防浏览器启发式缓存拿到旧文件）；**更新前端资源后请递增该版本号**，用户刷新页面即取到新文件
- API 统一走相对路径 `/api`，token 存 `localStorage.auth_token`
- 认证头在 `getAuthHeaders()` 统一注入；401 时自动跳登录页
- 注意：`main.py` 中静态文件挂载在 API 路由**之后**，新增 API 路由无需调整挂载顺序

## 9. 常见问题

| 问题 | 处理 |
|------|------|
| 启动报数据库连接失败 | 检查 `.env` 的 DATABASE_URL、数据库是否已建库 |
| pgvector 扩展报错 | PostgreSQL 需执行 `CREATE EXTENSION IF NOT EXISTS vector`（代码也会尝试自动创建） |
| 上传后任务不执行 | 确认 Worker 已启动，或设置 `CELERY_TASK_ALWAYS_EAGER=true` |
| 向量维度不匹配 | embedding_dim 必须与模型输出一致；换模型需重建全部向量 |
| MySQL 中文乱码 | 建库使用 `utf8mb4`，URL 带 `?charset=utf8mb4` |
| MinIO/RustFS 连不上 | 自动降级 `./uploads/` 本地存储，看日志中的降级 warning 即可 |
