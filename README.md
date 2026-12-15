# 通用知识库

基于 RAG（检索增强生成）的 ISO 标准智能问答系统 MVP，面向离散型制造业企业的标准查询场景。

核心闭环：**上传 PDF → 自动解析 → 向量化 → 智能问答 → 引用溯源**。

## 核心能力

- **文档上传**：上传 ISO 标准 PDF，自动解析入库，状态全程可跟踪
- **智能解析**：MinerU / PyMuPDF 双引擎解析，页眉页脚过滤 + 条款号提取 + 条款感知切分
- **向量检索**：语义检索 + 关键词混合重排（PostgreSQL 走 pgvector，MySQL 走应用层计算）
- **智能问答**：基于标准条款的精准问答，答案自带引用出处（标准号、版本、条款号、页码）
- **版本管理**：同一标准多版本归档，旧版自动标记「历史版本」并标注替代关系，支持作废/恢复管理
- **知识质检**：入库自动质检（标准号/版本/内容占比/重复检测/时效性），评分 + 问题清单 + 自动分类标签，不通过自动「待修正」并排除出检索
- **知识卡片**：自动提炼定义/指标/要求/流程/方法五类结构化卡片（绑定条款出处），人工审核后发布
- **权限 v2.0**：RBAC + 文档域 ACL（ISO/行政制度/部门规章）+ 操作级权限（预览/问答/下载/编辑），用户组织字段（工号/部门/岗位）
- **高级检索**：条款号精准匹配、标准号筛选、发布日期区间、仅现行有效、章节范围检索
- **审计日志**：上传/预览/下载/问答/删除/权限/配置变更全链路留痕，管理端可追溯
- **解析质检**：页眉页脚残留、条款完整性、标准号一致性校验 + 表格/条款指标统计
- **引用跳转**：回答引用卡片一键跳转原文对应页码
- **安全合规**：敏感词库（mask/block/warn 三策略）、预览水印（模板可配）与防复制——均可后台配置
- **多域分类**：ISO/行政制度/部门规章域与二级分类后台可定义，域级默认权限
- **条款对比**：跨文档条款差异分析（新增/删除/修改 + 核心变化总结）
- **钉钉集成**：管理后台 OA 集成栏目——连接测试、通讯录同步（工号映射建号）、工作通知推送、H5 免登接口
- **部门与用户管理**：树形部门（编码唯一/防环/成员保护）、用户全生命周期（建号/编辑/重置密码/启停/部门归属）——为 RBAC 角色权限管理预留
- **体验增强**：标准详情弹层（元数据/版本族/质检一览）、个人中心（我的信息/修改密码/问答历史）
- **运营闭环**：运营看板（处理量/问答数/无答案率/高频问题/预警）、bad case 台账（回答一键报错 → 状态流转 → 根因迭代）
- **运营闭环**：运营看板（处理量/问答数/无答案率/高频问题/预警）、bad case 台账（回答一键报错 → 状态流转 → 根因迭代）
- **精排与生命周期**：Rerank API 二次精排（权重兜底）；文档审核发布流程（送审/通过/驳回/定期复核提醒）
- **权限与角色**：JWT 认证，管理员 / 普通用户两级角色，首个注册用户自动成为管理员

## 技术栈

| 组件 | 技术 |
|------|------|
| API 网关 | FastAPI |
| 异步任务 | Celery + Redis |
| 数据库 | PostgreSQL + pgvector 或 MySQL 8.0+（二选一） |
| 对象存储 | RustFS（S3 兼容，原 MinIO）/ 本地文件降级 |
| 文档解析 | MinerU API / 本地（降级 PyMuPDF） |
| LLM | OpenAI 兼容接口 |
| Embedding | OpenAI 兼容接口 |
| 前端 | 原生 HTML/CSS/JS |
| 认证 | JWT（pyjwt + passlib/bcrypt） |

## 测试目标机器

测试的目标机器是一台远程服务器，部署与联调均在该机器上进行，服务运行目录为 `/opt/iso-knowledge`：

| 项目 | 值 |
|------|-----|
| IP | 192.168.2.131 |
| 登录用户 | root |
| 登录方式 | SSH 密钥免密登录 |
| 运行目录 | /opt/iso-knowledge |

本机已用 `ssh-keygen` 生成登录密钥，目标机已授权该公钥，因此登录无需密码：

```bash
ssh root@192.168.2.131
```

## 快速开始

### Docker 部署（推荐）

```bash
# 1. 配置
cp .env.example .env
# 编辑 .env 填入 LLM/Embedding API Key

# 2. 启动全部服务（api / worker / postgres / redis / rustfs）
docker-compose up -d

# 3. 访问
# Web 界面:  http://localhost:8000
# API 文档:  http://localhost:8000/docs
# 健康检查:  http://localhost:8000/api/health
```

### 原生部署（不用 Docker）

适用于已安装 PostgreSQL（或 MySQL）、Redis 的开发机或服务器：

```powershell
# 1. 检查依赖（自动识别 .env 中的数据库类型）
.\scripts\check-deps.ps1

# 2. 初始化数据库（仅首次）
.\scripts\init-db.ps1 -DbPassword "your_password"                # PostgreSQL
.\scripts\init-db.ps1 -DbType mysql -DbPassword "your_password"  # MySQL

# 3. 启动（含 Celery Worker）
.\scripts\run-native.ps1

# 或 Eager 模式（任务同步执行，无需 Worker）
.\scripts\run-native.ps1 -Eager
```

> 无 PowerShell 时可用同目录下的 BAT 版本（功能一致）。详细步骤见 [docs/deployment.md](docs/deployment.md)。

### 手动启动（开发模式）

```bash
pip install -e ".[dev]"

# 终端 1：API 服务
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 终端 2：Celery Worker
celery -A app.tasks.celery_app worker --loglevel=info
```

## 数据库选择（PostgreSQL / MySQL）

数据库后端由 `.env` 中 `DATABASE_URL` 的前缀决定，无需其他开关：

| 后端 | DATABASE_URL 示例 | 向量方案 |
|------|-------------------|----------|
| PostgreSQL（默认） | `postgresql+psycopg2://postgres:pwd@localhost:5432/iso_knowledge` | pgvector 扩展，SQL 层检索 |
| MySQL 8.0+ | `mysql+pymysql://root:pwd@localhost:3306/iso_knowledge?charset=utf8mb4` | 向量存 JSON 字段，应用层 numpy 计算余弦相似度 |

- 两种后端建表、业务逻辑完全一致，`scripts/init-db.*` 按类型自动执行对应初始化
- MySQL 建库必须使用 `utf8mb4` 字符集，否则中文乱码
- MySQL 模式为全量相似度计算，文本块**万级以内**性能可用，更大规模建议 PostgreSQL + pgvector

## 使用流程

1. **注册/登录**：打开 `http://localhost:8000`，首个注册用户自动成为管理员
2. **上传文档**：填写标准名称、标准号、版本等信息，上传 PDF，系统后台自动解析并向量化
3. **智能问答**：输入问题，系统检索相关条款并生成带引用的答案，支持多轮会话
4. **管理配置**：管理员在管理后台维护 LLM/Embedding/MinerU OCR/解析/检索共 19 项系统配置，管理用户；模型配置保存前后均可一键连接测试

## API 端点概览

全部路径以 `/api` 开头，完整参数与响应结构见 [docs/api-reference.md](docs/api-reference.md)。

| 分类 | 端点数 | 代表端点 |
|------|--------|----------|
| 认证与个人 | 6 | register / login / me / change-password / dingtalk-login |
| 文档与预览 | 8 | upload / list / detail / preview / download / 质检 / 版本管理 / 审核发布 |
| 问答与知识 | 8 | query / conversations / bad-cases / cards / compare / settings |
| 管理·配置 | 4 | config 读写（secret 脱敏）/ 连接测试 |
| 管理·组织 | 7 | departments CRUD / users 建号·重置·启停 |
| 管理·运营与集成 | 17 | dashboard / bad case 台账 / 审计日志 / 集成配置 / 钉钉测试·同步·通知 |
| 公开 | 1 | health |

## 项目结构

```
├── app/
│   ├── main.py              # FastAPI 入口（路由挂载 + 启动初始化）
│   ├── config.py            # 环境变量配置（Settings）
│   ├── database.py          # 数据库连接与建表
│   ├── models/              # SQLAlchemy 模型（document/chunk/conversation/user/department/quality/card/audit/bad_case）
│   ├── schemas/             # Pydantic Schema（document/query/auth/admin）
│   ├── services/            # 业务服务
│   │   ├── parser/          # 解析流水线（pipeline/chunker/mineru_parser/pymupdf_parser）
│   │   ├── embedding.py     # 向量化服务
│   │   ├── vector_store.py  # 向量存储（pgvector / JSON 双后端）
│   │   ├── retrieval.py     # 混合检索 + API 精排 + 引用式问答
│   │   ├── rerank.py        # Rerank API 客户端（Cohere 兼容，权重兜底）
│   │   ├── quality.py       # 知识质检（规则 + 评分 + 排除检索）
│   │   ├── cards.py         # 知识卡片生成（LLM 提炼 + 审核流）
│   │   ├── lifecycle.py     # 文档生命周期（送审/发布/复核）
│   │   ├── security.py      # 敏感词检测与脱敏
│   │   ├── domains.py       # 多域分类定义（后台 JSON 配置）
│   │   ├── compare.py       # 条款对比分析
│   │   ├── dingtalk.py      # 钉钉集成（通讯录/通知/免登）
│   │   ├── llm.py           # LLM 服务（OpenAI 兼容）
│   │   ├── storage.py       # 对象存储（RustFS/MinIO，降级本地）
│   │   ├── auth.py          # JWT 认证与角色鉴权
│   │   └── config_store.py  # 运行时系统配置（DB 优先）
│   ├── api/                 # API 路由（deps + routes）
│   └── tasks/               # Celery 异步任务（celery_app + pipeline）
├── web/                     # 前端界面（login/index/admin）
├── tests/                   # 单元测试（141 个）
├── scripts/                 # PowerShell + BAT 部署脚本
├── docs/                    # 项目文档
├── docker-compose.yml       # Docker 服务编排
├── Dockerfile               # 应用镜像
└── pyproject.toml           # 项目配置与依赖
```

## 文档导航

| 文档 | 内容 |
|------|------|
| [docs/architecture.md](docs/architecture.md) | 系统架构与数据流 |
| [docs/api-reference.md](docs/api-reference.md) | 完整 API 参考手册 |
| [docs/deployment.md](docs/deployment.md) | 部署指南（Docker + 原生） |
| [docs/admin-guide.md](docs/admin-guide.md) | 管理员使用手册 |
| [docs/user-guide.md](docs/user-guide.md) | 用户使用手册 |
| [docs/development.md](docs/development.md) | 开发指南 |

## 运行测试

```bash
pip install -e ".[dev]"
pytest
```

共 141 个单元测试，覆盖 chunker、parser、storage、mineru api、image refs、vector dim、permissions、quality、cards、versioning、lifecycle、rerank、security、domains、compare、dingtalk、bad case、org management、audit、schemas、api、admin。

## 项目状态与路线图

对应 AGENTS.md 规划中的「核心闭环」：

- [x] 文档解析与知识萃取 Agent
- [x] 标准智能问答 Agent

后续阶段：

- 阶段 2：知识质检与治理、知识卡片生成
- 阶段 3：条款对比分析、运维巡检
