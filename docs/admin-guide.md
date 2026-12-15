# 管理员使用手册

本文档面向系统管理员，涵盖管理后台的使用、19 项系统配置的维护、用户管理与文档治理。

## 1. 管理员账号

- 系统**首个注册用户自动成为管理员**（role=admin）
- 后续注册的用户均为普通用户（role=user）
- 管理员与普通用户均可上传文档、智能问答；管理员额外拥有管理后台

**若已存在普通用户而需要管理员**：MVP 阶段未提供界面改角色功能，可在数据库中执行：

```sql
UPDATE users SET role = 'admin' WHERE username = '你的用户名';
-- PostgreSQL 枚举类型；MySQL 同样适用（role 存为枚举字符串）
```

## 2. 进入管理后台

1. 打开 `http://localhost:8000`，用管理员账号登录
2. 登录后访问 `http://localhost:8000/admin/`（或从前端入口进入管理后台）
3. 非管理员访问会被自动重定向回用户首页；token 失效会跳回登录页

后台包含两个面板：**系统配置**、**用户管理**。

## 3. 系统配置

### 3.1 配置说明

配置按分类分组展示，共 **19 项、5 类**。配置持久化在数据库 `system_configs` 表，**数据库优先**，缺失时回落 `.env` 默认值。修改保存后立即生效，无需重启服务。

- **区块保存**：每个区块修改后点该区块右上角的「保存」，一次保存该区块全部修改
- **密钥字段**（llm_api_key、embedding_api_key）：显示为密码框，当前值脱敏为 `****`，**留空不会修改**，输入新值才会覆盖
- **连接测试**：LLM、Embedding、MinerU 分组标题右侧的「测试连接」按钮，实测当前配置是否可用（详见 §3.7）

### 3.2 LLM 配置（5 项）

| 键 | 默认值 | 说明 | 调优建议 |
|----|--------|------|----------|
| llm_api_base | https://api.openai.com/v1 | LLM API 地址 | 使用国内兼容网关时改为对应地址 |
| llm_api_key | 空（secret） | LLM API Key | 必填，否则问答失败 |
| llm_model | gpt-4o-mini | 模型名称 | 换模型时确认网关支持 |
| llm_temperature | 0.1 | 采样温度 | 标准问答建议保持低温（0-0.3） |
| llm_max_tokens | 2048 | 回答最大 Token | 长答案可调大，注意成本 |

### 3.3 Embedding 配置（4 项）

| 键 | 默认值 | 说明 | 调优建议 |
|----|--------|------|----------|
| embedding_api_base | https://api.openai.com/v1 | Embedding API 地址 | 与 LLM 可为不同网关 |
| embedding_api_key | 空（secret） | Embedding API Key | 必填，否则上传解析后向量化失败 |
| embedding_model | text-embedding-3-small | 向量模型 | 换模型必须同步改 embedding_dim |
| embedding_dim | 1536 | 向量维度 | 必须与模型输出维度一致；**变更后系统自动重建向量列**（旧向量清空、受影响文档标记「待修正」），删除文档重新上传即可恢复检索 |

### 3.4 解析配置（3 项）

| 键 | 默认值 | 说明 | 调优建议 |
|----|--------|------|----------|
| parser_backend | mineru | 解析器：mineru / pymupdf | MinerU 未安装或失败时自动降级 PyMuPDF |
| chunk_size | 512 | 文本块目标 Token 数 | 调大可减少块数、提高上下文完整性；调小更精准 |
| chunk_overlap | 64 | 相邻块重叠 Token 数 | 一般为 chunk_size 的 10%-15% |

> 解析配置仅影响**之后上传**的文档，已入库文档不会自动重新切分。修改后如需重建，删除文档重新上传。

> 检索配置中的 retrieval_top_k、rerank_top_k 为预留项，当前问答链路的召回数由每次请求的 `top_k` 参数控制（见 [api-reference.md](api-reference.md)）。

### 3.5 检索配置（2 项）

| 键 | 默认值 | 说明 | 调优建议 |
|----|--------|------|----------|
| retrieval_top_k | 10 | 向量召回数量 | 预留配置：检索服务默认召回数，问答接口实际使用请求中的 top_k 参数（默认 5） |
| rerank_top_k | 5 | 重排数量 | 预留配置，与问答接口 top_k 默认值一致 |

检索排序公式：**综合得分 = 向量相似度 × 0.7 + 关键词重叠率 × 0.3**，权重为代码内置常量，暂不可配置。

### 3.6 MinerU OCR 配置（5 项）

MinerU 解析器支持**远程 API 模式**（推荐，无需在本服务器部署模型）与本地 SDK/CLI 模式：配置了 `mineru_api_base` 时走远程 API，否则尝试本地 SDK，二者均不可用自动降级 PyMuPDF。API 模式基于 MinerU `/v1/tasks` 统一契约，官方 SaaS 云服务与自部署 `mineru-kit api-server` 通用。

| 键 | 默认值 | 说明 | 调优建议 |
|----|--------|------|----------|
| mineru_api_base | 空 | MinerU API 基地址（SaaS 或自部署 api-server） | 必填才启用 API 模式；留空回退本地 SDK/CLI |
| mineru_api_key | 空（secret） | MinerU API Key | 服务启用认证时必填 |
| mineru_tier | standard | 解析档位：flash / basic / standard / advanced | 仅 PDF/图片生效；扫描件建议 standard 及以上 |
| mineru_ocr_mode | auto | OCR 模式：auto / txt / ocr | **纯扫描件（无文字层）选 ocr**，混合文档用 auto |
| mineru_timeout | 600 | 解析任务超时（秒） | 大文档/OCR 慢时调大 |

> 扫描版标准（整页图片、无文字层）必须走 MinerU OCR 才能提取文本；PyMuPDF 对此类文档解析结果为空。

### 3.7 模型连接测试

LLM、Embedding 与 MinerU 分组标题右侧各有一个「测试连接」按钮，用于验证模型配置是否真正可用：

1. **LLM 测试**：发送一条最小对话请求（15 秒超时），验证 API 地址、API Key、模型名；成功时展示模型与耗时
2. **Embedding 测试**：对短文本做一次向量化（15 秒超时），并校验返回向量维度与 `embedding_dim` 一致；维度不匹配会明确提示实际值与期望值
3. **MinerU 测试**：调用 API 能力发现接口（15 秒超时），验证 API 地址与 Key，并展示服务支持的解析档位

使用要点：

- **保存前即可测试**：测试会带上当前输入框中的值（含尚未保存的密钥），密钥留空则沿用已保存值，确认可用后再点区块「保存」
- 测试**不写入任何配置**，可反复执行；结果在分组内以绿/红提示条展示，同时弹出 Toast
- 典型失败原因：API 地址不可达、API Key 无效、模型名不存在、Embedding 维度与配置不一致、请求超时（默认 15 秒）
- 建议流程：**修改配置 → 测试连接通过 → 保存**；上传文档前先测 Embedding，问答前先测 LLM

## 4. 用户管理

### 4.1 文档权限标签（权限前置）

文档可见性规则（检索、问答、图片、预览、删除全部强制执行）：

- 文档**无权限标签 = 公开**，所有登录用户可见
- **管理员**可见全部文档
- 其余情况：**用户标签与文档标签有交集**才可见，无权文档在列表中不出现、直链返回 404、检索不召回

设置方式：

- **文档标签**：上传接口的 `permission_tags` 参数（JSON 字符串数组，如 `["valve","energy"]`）
- **用户标签**：MVP 阶段通过数据库设置，与改角色一致：

```sql
UPDATE users SET permission_tags = '["valve"]' WHERE username = '某用户';
```

「用户管理」面板以表格展示全部用户：

| 列 | 说明 |
|----|------|
| 用户名 | 登录名 |
| 显示名称 | display_name，未填则为空 |
| 角色 | 管理员 / 普通用户 |
| 状态 | 启用 / 停用（is_active） |
| 创建时间 | 账号创建时间 |
| 最后登录 | 最近一次成功登录时间 |

- 点「刷新」重新拉取列表
- MVP 阶段界面为**只读**：不提供界面新增/禁用/改角色，需通过数据库操作（见 §1 与 §6）

## 5. 文档治理

### 5.0 文档版本管理

同一标准（标准号归一化后相同）的多个版本自动管理时效状态：

| 状态 | 含义 | 产生方式 |
|------|------|----------|
| 现行 | 版本号最大的有效版本 | 自动 |
| 历史版本 | 被更新版本替代，展示「已由新版本替代」 | 自动（上传新版入库后重算） |
| 作废 | 人工判定失效，不再作为现行依据 | 管理员在文档列表点「作废」；「恢复」后按版本规则自动重算 |

- 替代关系：历史版本记录其直接替代者（superseded_by_id），便于追溯换版链路
- 版本号比较按数字段（2011 < 2015），支持 `2008+A1:2011` 这类附录标注

管理员在用户侧界面与普通用户拥有同等的文档能力（详见 [user-guide.md](user-guide.md)），核心治理动作：

### 5.1 跟踪文档状态

| 状态 | 含义 | 处理建议 |
|------|------|----------|
| uploaded | 已上传，等待处理 | 等待 |
| parsing | 解析中 | 等待；耗时过长检查 worker 日志 |
| vectorizing | 向量化中 | 等待 |
| published | 已发布，可检索 | 正常 |
| failed | 处理失败 | 查看详情中的 parse_error，修复后重新上传 |
| parsed | 预留状态 | 当前流水线未使用 |
| needs_review | 已降级为「简易解析」（MinerU 失败自动降级 PyMuPDF） | 内容仍可检索；建议人工复核解析质量或重新上传 |

### 5.2 失败排查

1. 文档列表中状态为 failed 时，查看详情可见 `parse_error`（截断至 2000 字符）
2. 常见原因：
   - Embedding API Key 未配置或错误 → 检查 llm/embedding 配置
   - PDF 为纯扫描件无文字层 → MinerU 需 OCR 能力，或确认 MinerU 可用性
   - 解析超时（默认 300 秒）→ 大文件可等待或检查 worker 资源
3. 查看 Worker 日志：
   ```bash
   docker-compose logs -f worker        # Docker
   # 原生部署查看启动 worker 的终端输出
   ```

### 5.3 删除问题文档

在文档列表删除文档会同时移除：原始文件、解析结果 Markdown、文本块与向量。删除后该文档内容不再参与检索。

### 5.4 重新处理

流水线幂等可重跑，但界面未提供「重新解析」按钮；对失败文档的处理方式是**删除后重新上传**。

## 6. 运维要点

### 6.1 安全

| 事项 | 操作 |
|------|------|
| JWT 密钥 | `.env` 中 `JWT_SECRET` 默认 `change-me-in-production`，生产必须改为随机强密钥并重启 |
| 存储凭据 | RustFS 默认 `rustfsadmin/rustfsadmin`，通过 `RUSTFS_ACCESS_KEY/SECRET_KEY` 修改 |
| 端口暴露 | 5432 / 6379 / 9000 / 9001 勿对公网开放 |
| API Key | 管理后台密钥字段脱敏，截图分享不会泄露 |

### 6.2 健康检查

- 端点：`GET /api/health`，期望 `{"status":"ok","version":"0.1.0"}`
- 可接入监控探针，api 服务不可用时告警

### 6.3 数据备份

需要备份的持久化数据：

| 数据 | Docker 卷 | 原生部署位置 |
|------|-----------|--------------|
| 业务数据 + 向量 | pgdata | PostgreSQL 数据目录 |
| 原始/解析文件 | rustfsdata、uploads | `./uploads/`（local 模式） |
| 系统配置 | 随 pgdata | 数据库 system_configs 表 |

```bash
# Docker 卷备份示例
docker run --rm -v 知识库_pgdata:/data -v $(pwd):/backup alpine \
  tar czf /backup/pgdata-backup.tar.gz -C /data .
```

> 处理失败的任务会**自动重试 2 次**（间隔 30 秒）；重试耗尽才置为 failed。

### 6.4 服务重启

```bash
docker-compose restart api worker     # Docker
# 原生：Ctrl+C 后重新运行 scripts/run-native.ps1
```

配置修改（管理后台）**无需重启**；`.env` 修改需重启 api 与 worker。

## 7. 常见问题

| 问题 | 解决 |
|------|------|
| 登录后进不了管理后台 | 确认账号 role=admin（首个注册用户）；普通用户会被重定向 |
| 配置保存后不生效 | 配置为 DB 优先立即生效；确认保存成功提示；基础设施类（数据库/Redis）不在后台范围，需改 `.env` |
| 密钥字段无法回显 | 设计如此（脱敏 `****`）；留空保存不会覆盖原值 |
| 连接测试失败 | 按提示排查 API 地址 / Key / 模型名；Embedding 维度不匹配需同步修改 embedding_dim 并重建向量；超时检查网络与网关 |
| 上传一直 parsing | 检查 worker 是否运行、Redis 是否可达、MinerU/PyMuPDF 是否可用 |
| 问答提示低置信度 | 知识库内容不足或问题与标准条款匹配度低；补充相关标准文档 |
