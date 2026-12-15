# 系统架构与数据流

本文档描述 通用知识库 MVP 的整体架构、模块职责、核心数据流与数据库设计。

## 1. 总体架构

系统采用经典的「API 网关 + 异步任务 + 双存储」架构，分为四层：

```
┌─────────────────────────────────────────────────────────┐
│  前端层 (web/)                                          │
│  login.html / index.html + app.js / admin/              │
│  原生 HTML/CSS/JS，JWT 存 localStorage                   │
└──────────────────────────┬──────────────────────────────┘
                           │ HTTP + Bearer Token
┌──────────────────────────▼──────────────────────────────┐
│  应用层 (app/)                                          │
│  ┌──────────────┐  ┌──────────────┐  ┌───────────────┐  │
│  │ FastAPI 路由  │  │ 业务服务      │  │ Celery 任务    │  │
│  │ api/routes/  │→ │ services/    │  │ tasks/        │  │
│  └──────────────┘  └──────────────┘  └───────────────┘  │
└───────┬──────────────────┬──────────────────┬───────────┘
        │                  │                  │
┌───────▼──────┐  ┌────────▼───────┐  ┌───────▼──────────┐
│ 数据库        │  │ 对象存储        │  │ 消息队列          │
│ PostgreSQL   │  │ RustFS/MinIO   │  │ Redis            │
│ + pgvector   │  │ 或本地文件       │  │ (Celery Broker)  │
│ 或 MySQL     │  │                │  │                  │
└──────────────┘  └────────────────┘  └──────────────────┘
```

### 1.1 技术选型

| 组件 | 技术 | 说明 |
|------|------|------|
| API 网关 | FastAPI | 同时托管前端静态文件（`/` 挂载 `web/`） |
| 异步任务 | Celery + Redis | 文档解析、向量化流水线异步执行 |
| 数据库 | PostgreSQL + pgvector 或 MySQL 8.0+ | 由 `DATABASE_URL` 前缀自动选择 |
| 对象存储 | RustFS（S3 兼容，原 MinIO）/ 本地文件 | 连接失败自动降级到 `./uploads/` |
| 文档解析 | MinerU（降级 PyMuPDF） | 解析失败/超时自动降级 |
| LLM | OpenAI 兼容接口 | 支持任意 OpenAI 兼容网关 |
| Embedding | OpenAI 兼容接口 | 向量维度由配置校验 |
| 认证 | JWT（HS256，720 分钟过期） | 密码经 bcrypt 哈希 |

### 1.2 部署拓扑（Docker）

`docker-compose.yml` 编排 5 个服务：

| 服务 | 镜像/构建 | 端口 | 职责 |
|------|-----------|------|------|
| api | 本地 Dockerfile 构建 | 8000 | FastAPI 应用 + 前端静态文件 |
| worker | 本地 Dockerfile 构建 | - | Celery Worker（解析/向量化流水线） |
| postgres | pgvector/pgvector:pg16 | 5432 | 业务数据 + 向量 |
| redis | redis:7-alpine | 6379 | Celery Broker/Result + 缓存 |
| rustfs | rustfs/rustfs:latest | 9000 / 9001 | S3 兼容对象存储（API/控制台） |

api 与 worker 共享 `uploads` 卷；postgres、rustfs 各有持久化卷。服务间通过健康检查（`service_healthy`）保证启动顺序。

## 2. 模块职责

### 2.1 API 路由层（app/api/routes/）

| 模块 | 路由前缀 | 职责 |
|------|----------|------|
| auth.py | /api/auth | 注册、登录、当前用户信息 |
| documents.py | /api/documents | 文档上传、列表、详情、删除 |
| query.py | /api | 智能问答、会话历史 |
| admin.py | /api/admin | 系统配置读写、用户列表 |
| health.py | /api | 健康检查 |

`app/api/deps.py` 提供依赖注入工厂：`get_storage`、`get_embedding_service`、`get_vector_store`、`get_llm_service`、`get_retrieval_service`、`get_config_store`，并转出 `get_current_user`、`require_admin` 认证依赖。

### 2.2 业务服务层（app/services/）

| 服务 | 职责 |
|------|------|
| parser/ | 解析流水线入口、MinerU/PyMuPDF 解析器、条款感知切分器 |
| embedding.py | 文本向量化（单条/批量），校验向量维度与配置一致 |
| vector_store.py | 向量写入与相似度检索，按 DATABASE_URL 自动选择 pgvector 或 JSON 双后端 |
| retrieval.py | 混合检索：向量召回 + 关键词 Rerank + 引用式问答组装 |
| llm.py | OpenAI 兼容调用、RAG 系统提示词、引用标注提取 |
| storage.py | 对象存储：RustFS/MinIO 优先，不可用自动降级本地目录 |
| auth.py | 密码哈希、JWT 签发/校验、`get_current_user` / `require_admin` 依赖 |
| config_store.py | 运行时系统配置：DB 优先，缺失回落 `.env` 默认值 |

### 2.3 异步任务层（app/tasks/）

- `celery_app.py`：Celery 应用配置。JSON 序列化、`Asia/Shanghai` 时区、`task_acks_late`、`worker_prefetch_multiplier=1`，`CELERY_TASK_ALWAYS_EAGER=true` 时任务同步执行（开发模式，无需 Worker）。
- `pipeline.py`：`process_document` 任务，知识生产流水线（见 §4.1），幂等可重跑，失败时置 `status=FAILED` 并记录 `parse_error`。

### 2.4 领域服务（治理与集成）

| 服务 | 职责 |
|------|------|
| `rerank.py` | Rerank API 客户端（Cohere 兼容 `/rerank`，token/失败降级权重排序） |
| `quality.py` | 知识质检（E001/E002 + W001-W008 规则、评分、排除检索） |
| `cards.py` | 知识卡片生成（条款提取 → LLM JSON 提炼 → 兜底，审核流） |
| `lifecycle.py` | 文档生命周期（送审/发布/复核日期/到期清单） |
| `security.py` | 敏感词检测与脱敏（mask/block/warn） |
| `domains.py` | 文档域定义（后台 JSON 配置，含默认权限与二级分类） |
| `compare.py` | 条款对比分析（条款对齐 + 差异分类 + LLM 总结） |
| `dingtalk.py` | 钉钉集成（gettoken 缓存、通讯录同步、工作通知、H5 免登） |
| `mineru_api.py` | MinerU 远程解析客户端（`/v1/tasks` 契约轮询） |

## 3. 数据库设计

共 7 张表（`app/models/` + `app/services/vector_store.py`）：

### 3.1 documents（文档表）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | int PK | 自增主键 |
| title | varchar(512) | 标准名称 |
| standard_no | varchar(128) | 标准号，如 ISO 9001（索引） |
| version | varchar(64) | 版本，如 2015 |
| publish_date | varchar(32) | 发布日期 |
| file_name | varchar(512) | 原始文件名 |
| file_path | varchar(1024) | 对象存储路径 |
| file_size | int | 文件字节数 |
| status | enum | 文档状态（见下） |
| parse_result_path | varchar(1024) | 解析结果 Markdown 路径 |
| parse_error | text | 解析错误信息 |
| permission_tags | json | 权限标签 |
| metadata | json | 扩展元数据 |
| created_at / updated_at | datetime | 创建/更新时间 |

文档状态机（`DocumentStatus`）：

```
uploaded → parsing → vectorizing → published
    ↓          ↓           ↓
  failed ←─────┴───────────┘   （任一环节异常）
```

### 3.2 chunks（文本块表）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | int PK | 自增主键 |
| document_id | int FK | 关联 documents.id，级联删除 |
| content | text | 文本块内容 |
| clause_no | varchar(64) | 条款号，如 4.1（索引） |
| section | varchar(256) | 章节标题 |
| page_no | int | 页码 |
| token_count | int | Token 数 |
| chunk_index | int | 块序号 |
| metadata | json | 扩展元数据（含解析器来源等） |
| created_at | datetime | 创建时间 |

### 3.3 chunk_vectors（向量表）

| 字段 | 类型 | 说明 |
|------|------|------|
| chunk_id | int PK/FK | 与 chunks 一对一，级联删除 |
| embedding | vector(1536) 或 json | PostgreSQL 走 pgvector 类型；其他后端存 JSON float 列表 |
| document_id | int | 冗余文档 ID（索引），加速按文档过滤 |

### 3.4 conversations / messages（会话与消息表）

**conversations**：id、user_id（字符串，默认 anonymous）、title（取问题前 100 字）、created_at。

**messages**：id、conversation_id（FK 级联删除）、role（`user` / `assistant`）、content、citations（JSON 引用列表）、created_at。

### 3.5 users（用户表）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | int PK | 自增主键 |
| username | varchar(64) | 用户名，唯一 |
| password_hash | varchar(256) | bcrypt 哈希 |
| display_name | varchar(128) | 显示名 |
| role | enum | `admin` / `user` |
| is_active | bool | 是否启用 |
| created_at | datetime | 创建时间 |
| last_login | datetime | 最后登录时间 |

### 3.6 system_configs（系统配置表）

| 字段 | 类型 | 说明 |
|------|------|------|
| key | varchar(128) PK | 配置键 |
| value | text | 配置值 |
| category | varchar(32) | 分类（llm / embedding / mineru / parser / retrieval） |
| description | varchar(256) | 描述 |
| is_secret | bool | 是否敏感（API 返回时脱敏为 `****`） |
| updated_at | datetime | 更新时间 |

启动时 `init_defaults` 幂等写入 19 项默认配置，读取顺序为 **DB 优先，缺失/空值回落 `.env` 的 Settings 默认值**。

### 3.7 治理与组织扩展表

| 表 | 用途 |
|------|------|
| `quality_reports` | 质检报告（评分、passed、issue JSON、parse_metrics） |
| `knowledge_cards` | 知识卡片（类型、标题、内容、条款绑定、draft/published/rejected） |
| `audit_logs` | 全链路审计（action/target/detail/用户名/时间） |
| `departments` | 部门树（code 唯一、parent_id、sort_order） |
| `bad_cases` | 问答错误台账（question/answer/reason/note/status 流转） |

扩展列：`documents` 增加 `category`（二级分类）、`superseded_by_id`（替代关系）、`review_state/review_note/next_review_at`（生命周期）、`doc_domain/ops_mask`（域与操作权限）；`users` 增加 `employee_no/department/position/department_id/domain_access`。

## 4. 核心数据流

### 4.1 文档解析流水线（知识生产）

```
用户上传 PDF (POST /api/documents/upload)
    │
    ▼
存入对象存储 (RustFS/MinIO，失败降级本地 ./uploads/)
    │
    ▼
写入 documents 记录 (status=uploaded) → 触发 Celery 任务 process_document
    │
    ▼  [Celery Worker]
下载文件 → status=parsing
    │
    ▼
PDF 解析 (MinerU，失败/超时降级 PyMuPDF，超时 300s 线程池隔离)
    │
    ▼
Markdown 后处理：
  1. 页眉页脚过滤（出现在 ≥50% 页面的短行、纯页码行）
  2. 条款号提取（正则匹配 "4.1 xxx" / "附录 A" 等边界）
  3. 按条款 + token 双重切分（chunk_size=512, chunk_overlap=64）
    │
    ▼
保存解析结果 Markdown → status=vectorizing
    │
    ▼
批量 Embedding 向量化（维度校验）
    │
    ▼
清理旧 chunks → 写入 chunks + chunk_vectors（保证幂等）
    │
    ▼
status=published（异常则 status=failed + parse_error）
```

要点：

- 切分器保留 `clause_no`、`section`、`page_no`、`token_count`、`chunk_index` 到每个块的元数据
- Token 计数优先用 tiktoken（cl100k_base），不可用时降级为 `len(text) // 3` 近似
- 流水线幂等：重跑会先删除该文档旧 chunks 再写入

### 4.2 RAG 问答流程（知识应用）

```
用户提问 (POST /api/query)
    │
    ▼
获取/创建会话 → 加载会话历史 (messages)
    │
    ▼
问题 Embedding 向量化
    │
    ▼
pgvector / 应用层 相似度检索 Top-K（可按 standard_filter 过滤标准号）
    │
    ▼
Rerank 重排：综合得分 = 向量相似度 × 0.7 + 关键词重叠率 × 0.3
    │  （关键词提取：中文按二元词切分，英文/数字按词切分小写化）
    ▼
LLM 生成答案（系统提示词限定仅基于召回条款回答，标注 [来源: 标准号 版本, 条款号]）
    │
    ▼
组装返回：
  - answer          自然语言回答
  - citations       引用列表（标准号、版本、条款号、章节、页码、原文片段前 200 字、得分）
  - confidence      置信度 = 召回块平均相似度（0-1）
  - is_low_confidence  置信度 < 0.3 时为 true
    │
    ▼
保存 user / assistant 消息（含 citations）→ 返回客户端
```

低置信度时前端展示「仅供参考，请以原文为准」提示（见 user-guide）。

### 4.3 认证流程

```
POST /api/auth/register
    ├─ 用户名已存在 → 400
    └─ 系统中无任何用户 → 首个用户 role=admin，否则 role=user
         └─ 返回 { access_token, role, username }

POST /api/auth/login
    ├─ 密码错误 → 401
    ├─ 账号禁用 → 403
    └─ 成功 → 更新 last_login，返回 JWT

后续请求：Authorization: Bearer <token>
    ├─ get_current_user → 校验 JWT、用户存在、账号启用
    └─ require_admin    → 在前者基础上要求 role=admin
```

JWT 使用 HS256 算法，720 分钟（12 小时）过期，密钥由 `JWT_SECRET` 环境变量配置（生产环境必须修改默认值）。

## 5. 配置体系

配置分两层，优先级从高到低：

1. **数据库 system_configs 表**：管理后台可在线修改，19 项配置分 5 类
2. **`.env` 环境变量**：`app/config.py` 的 Settings 默认值

| 分类 | 配置项 |
|------|--------|
| llm | llm_api_base, llm_api_key(secret), llm_model, llm_temperature, llm_max_tokens |
| embedding | embedding_api_base, embedding_api_key(secret), embedding_model, embedding_dim |
| parser | parser_backend, chunk_size, chunk_overlap |
| retrieval | retrieval_top_k, rerank_top_k |

另有基础设施配置（数据库、Redis、存储、JWT）仅通过 `.env` 配置，不在管理后台修改范围。

## 6. 权限模型

- **角色**：`admin`（管理后台）与 `user`（普通用户），存于 users.role
- **前端控制**：admin 页面检查 `user_role === "admin"` 才允许进入
- **后端控制**：`/api/admin/*` 全部经 `require_admin` 依赖强制校验；`/api/auth/me` 经 `get_current_user` 校验
- **文档权限**：documents 表带 `permission_tags` 字段，为后续按权限过滤召回预留（MVP 阶段检索尚未按其过滤）
