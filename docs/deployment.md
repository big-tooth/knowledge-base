# 部署指南

本文档提供两种部署方式：**Docker 部署**（推荐，一键启动全部服务）与**原生部署**（适用于已有 PostgreSQL/MySQL、Redis 的机器）。

## 端口一览

| 端口 | 服务 | 说明 |
|------|------|------|
| 8000 | API + 前端 | FastAPI 服务，同时托管 Web 界面 |
| 5432 | PostgreSQL | 仅 Docker 部署时映射 |
| 6379 | Redis | 仅 Docker 部署时映射 |
| 9000 | RustFS | S3 兼容存储 API |
| 9001 | RustFS 控制台 | 存储管理界面 |

---

## 一、Docker 部署

### 1.1 前置条件

- Docker + Docker Compose
- 可访问 LLM / Embedding 的 OpenAI 兼容 API（需要 API Key）

### 1.2 步骤

```bash
# 1. 准备配置
cp .env.example .env
# 编辑 .env，至少填入：
#   LLM_API_KEY=sk-xxxx
#   EMBEDDING_API_KEY=sk-xxxx
#   LLM_API_BASE / EMBEDDING_API_BASE（如使用国内兼容网关则改为对应地址）

# 2. 启动全部服务
docker-compose up -d

# 3. 查看服务状态（等待全部 healthy）
docker-compose ps

# 4. 查看日志
docker-compose logs -f api
docker-compose logs -f worker
```

启动的服务：

| 服务 | 说明 |
|------|------|
| api | FastAPI 应用（构建本地 Dockerfile） |
| worker | Celery Worker（解析/向量化流水线） |
| postgres | pgvector/pgvector:pg16，自动执行 `scripts/init-db.sql`（创建 vector 扩展） |
| redis | redis:7-alpine，Celery Broker/Result |
| rustfs | rustfs/rustfs:latest，S3 兼容对象存储 |

服务启动顺序由健康检查控制：postgres、redis、rustfs 全部 healthy 后 api 与 worker 才启动。

### 1.3 验证

- Web 界面：`http://localhost:8000`
- API 文档：`http://localhost:8000/docs`
- 健康检查：`http://localhost:8000/api/health`，期望返回 `{"status":"ok","version":"0.1.0"}`

### 1.4 常用操作

```bash
# 重建（修改代码或依赖后）
docker-compose up -d --build

# 停止
docker-compose down

# 停止并删除数据卷（会清空数据库与存储文件，慎用）
docker-compose down -v
```

### 1.5 Docker 环境变量

docker-compose 中 api/worker 服务读取的环境变量（来自 `.env`）：

| 变量 | 默认值 | 说明 |
|------|--------|------|
| LLM_API_KEY | 空 | LLM API Key（必填） |
| LLM_API_BASE | https://api.openai.com/v1 | LLM 接口地址 |
| LLM_MODEL | gpt-4o-mini | LLM 模型名 |
| EMBEDDING_API_KEY | 空 | Embedding API Key（必填） |
| EMBEDDING_API_BASE | https://api.openai.com/v1 | Embedding 接口地址 |
| EMBEDDING_MODEL | text-embedding-3-small | Embedding 模型名 |
| APT_MIRROR | mirrors.aliyun.com | 构建时 apt 镜像源 |
| PIP_INDEX_URL | mirrors.aliyun.com/pypi/simple | 构建时 pip 镜像源 |
| RUSTFS_ACCESS_KEY | rustfsadmin | RustFS 访问密钥 |
| RUSTFS_SECRET_KEY | rustfsadmin | RustFS 秘密密钥 |

数据库、Redis、MinIO 端点在 compose 中已按服务名硬编码（如 `postgres:5432`、`rustfs:9000`），无需修改。

---

## 二、原生部署（不用 Docker）

适用于已安装 PostgreSQL（或 MySQL）、Redis 的开发机或服务器（脚本面向 Windows，Linux/macOS 可按「手动启动」操作）。

### 2.1 前提安装

| 组件 | Windows 安装方式 | 必须 |
|------|-----------------|------|
| PostgreSQL 16 + pgvector | [EDB 安装器](https://www.postgresql.org/download/windows/) + Stack Builder 装 pgvector | 二选一 |
| MySQL 8.0+ | [MySQL Installer](https://dev.mysql.com/downloads/installer/) | 二选一 |
| Redis | [Memurai](https://memurai.com/) 或 `choco install memurai` | ✅ |
| RustFS/MinIO | 无需安装（代码自动降级到 `./uploads/` 本地目录） | ❌ |

Python 要求 3.10+。

### 2.2 脚本一键启动

```powershell
# 1. 检查依赖（自动识别 .env 中的数据库类型）
.\scripts\check-deps.ps1

# 2. 初始化数据库（仅首次）
#    参数: -DbType postgresql|mysql  -DbUser 用户  -DbPassword 密码  -DbName 库名
#    不传 -DbType 时按 .env 的 DATABASE_URL 自动识别
.\scripts\init-db.ps1 -DbPassword "your_password"                # PostgreSQL
.\scripts\init-db.ps1 -DbType mysql -DbPassword "your_password"  # MySQL

# 3. 启动（自动建表 + 启动 Celery Worker + 启动 API）
.\scripts\run-native.ps1

# 或使用 Eager 模式（任务同步执行，无需 Worker）
.\scripts\run-native.ps1 -Eager
```

`run-native.ps1` 行为：

1. 若无 `.env`，从 `.env.native` 复制并提示编辑（填入 API Key 后重新运行）
2. `-Eager` 时设置 `CELERY_TASK_ALWAYS_EAGER=true` 并跳过 Worker
3. 执行 `python -c "from app.database import init_db; init_db()"` 建表
4. 启动 Celery Worker（`--pool=solo`，Eager 模式跳过）
5. 前台启动 API 服务，Ctrl+C 停止

**BAT 版本**（功能一致，`init-db.bat` 用位置参数 `[DBType] [User] [Password] [DbName]`，DBType 可省略按 `.env` 自动识别）：

```bat
scripts\check-deps.bat
scripts\init-db.bat postgresql postgres your_password
scripts\init-db.bat mysql root your_password
scripts\run-native.bat
scripts\run-native.bat -Eager
```

### 2.3 手动启动

**步骤 1：配置环境**

```powershell
Copy-Item .env.native .env
# 编辑 .env：填入数据库密码、LLM_API_KEY、EMBEDDING_API_KEY
```

**步骤 2：建库**

PostgreSQL（需启用 pgvector 扩展）：

```powershell
psql -U postgres -c "CREATE DATABASE iso_knowledge;"
psql -U postgres -d iso_knowledge -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

MySQL（必须 utf8mb4 字符集）：

```powershell
mysql -u root -p -e "CREATE DATABASE iso_knowledge CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;"
```

**步骤 3：安装依赖并建表**

```powershell
pip install -e ".[dev]"
python -c "from app.database import init_db; init_db()"
```

**步骤 4：启动服务**

```powershell
# 终端 1：API 服务
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 终端 2：Celery Worker（Eager 模式可跳过）
celery -A app.tasks.celery_app worker --loglevel=info --pool=solo
```

### 2.4 数据库二选一

由 `.env` 中 `DATABASE_URL` 前缀决定，无需其他开关：

| 后端 | DATABASE_URL | 向量方案 |
|------|--------------|----------|
| PostgreSQL | `postgresql+psycopg2://postgres:pwd@localhost:5432/iso_knowledge` | pgvector 扩展，SQL 层 `<=>` cosine 检索 |
| MySQL 8.0+ | `mysql+pymysql://root:pwd@localhost:3306/iso_knowledge?charset=utf8mb4` | 向量存 JSON，应用层 numpy 计算余弦相似度 |

注意：

- MySQL 模式相似度为全量计算，文本块**万级以内**可用，更大规模建议 PostgreSQL + pgvector
- MySQL 建库必须 utf8mb4，否则中文乱码

### 2.5 `.env.native` 关键配置

```ini
# 存储后端：local = 本地目录（无需 MinIO/RustFS）
STORAGE_BACKEND=local

# 开发模式：true = 任务同步执行（无需 Celery Worker）
CELERY_TASK_ALWAYS_EAGER=true

# PostgreSQL 连接（改密码）
DATABASE_URL=postgresql+psycopg2://postgres:your_password@localhost:5432/iso_knowledge
# 或 MySQL（二选一，注释切换）
# DATABASE_URL=mysql+pymysql://root:your_password@localhost:3306/iso_knowledge?charset=utf8mb4
```

### 2.6 完整环境变量清单

`.env.example` 中的全部变量：

| 分类 | 变量 | 说明 |
|------|------|------|
| 构建镜像源 | APT_MIRROR, PIP_INDEX_URL | 仅 Docker 构建使用 |
| 数据库 | DATABASE_URL | postgresql+ / mysql+ 前缀决定后端 |
| Redis | REDIS_URL, CELERY_BROKER_URL, CELERY_RESULT_BACKEND | 分别使用 db 0/1/2 |
| 存储 | STORAGE_BACKEND, MINIO_ENDPOINT, MINIO_ACCESS_KEY, MINIO_SECRET_KEY, MINIO_BUCKET, MINIO_SECURE | STORAGE_BACKEND=local 时用本地目录 |
| LLM | LLM_API_BASE, LLM_API_KEY, LLM_MODEL, LLM_TEMPERATURE, LLM_MAX_TOKENS | OpenAI 兼容 |
| Embedding | EMBEDDING_API_BASE, EMBEDDING_API_KEY, EMBEDDING_MODEL, EMBEDDING_DIM | 维度需与模型一致 |
| 解析 | PARSER_BACKEND, PARSER_TIMEOUT, CHUNK_SIZE, CHUNK_OVERLAP | mineru / pymupdf |
| 检索 | RETRIEVAL_TOP_K, RERANK_TOP_K | 召回与重排数量 |
| 认证 | JWT_SECRET, JWT_ALGORITHM, JWT_EXPIRE_MINUTES | 生产必须修改 JWT_SECRET 默认值 |

> 环境变量为启动时默认值；运行期修改请用管理后台（19 项业务配置 DB 优先），详见 [admin-guide.md](admin-guide.md)。

---

## 三、国内网络加速

### 3.1 Docker 镜像拉取加速

编辑 Docker Desktop 配置（设置 → Docker Engine）：

```json
{
  "registry-mirrors": [
    "https://docker.m.daocloud.io",
    "https://dockerproxy.com",
    "https://docker.nju.edu.cn",
    "https://mirror.ccs.tencentyun.com"
  ]
}
```

### 3.2 构建时 apt/pip 加速

Dockerfile 已内置阿里云镜像源（默认）。切换方式：

```bash
# 清华源
APT_MIRROR=mirrors.tuna.tsinghua.edu.cn \
PIP_INDEX_URL=https://mirrors.tuna.tsinghua.edu.cn/pypi/simple/ \
docker-compose up -d --build

# 海外环境官方源
APT_MIRROR=deb.debian.org \
PIP_INDEX_URL=https://pypi.org/simple/ \
docker-compose up -d --build
```

| 组件 | 默认镜像源 | 可切换变量 |
|------|-----------|-----------|
| apt (Debian) | mirrors.aliyun.com | APT_MIRROR |
| pip (PyPI) | mirrors.aliyun.com | PIP_INDEX_URL |
| Docker 镜像 | 需配置 daemon.json | registry-mirrors |

---

## 四、生产环境建议

1. **修改 JWT_SECRET**：`.env` 中 `JWT_SECRET` 默认为 `change-me-in-production`，生产必须改为随机强密钥
2. **保护管理端口**：5432 / 6379 / 9000 / 9001 不要对公网开放，通过防火墙或安全组限制
3. **存储凭据**：RustFS 默认密钥 `rustfsadmin/rustfsadmin`，生产通过 `.env` 的 `RUSTFS_ACCESS_KEY` / `RUSTFS_SECRET_KEY` 修改
4. **数据库备份**：定期备份 postgres 卷（`pgdata`）与 rustfs 卷（`rustfsdata`）
5. **HTTPS**：前置 Nginx/Caddy 做 TLS 终结与反向代理
6. **日志与监控**：`docker-compose logs -f` 查看运行日志；健康检查端点 `/api/health` 可接入监控探针
