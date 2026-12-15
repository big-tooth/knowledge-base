# API 参考手册

本文档覆盖系统全部 50 个 API 端点。所有路径以 `/api` 开头，服务默认地址为 `http://localhost:8000`。

- **在线交互文档**：启动服务后访问 `http://localhost:8000/docs`（Swagger UI）
- **数据格式**：请求与响应均为 JSON（上传接口除外，使用 multipart/form-data）
- **认证方式**：`Authorization: Bearer <token>`

## 1. 端点总览

| # | 方法 | 路径 | 认证 | 说明 |
|---|------|------|------|------|
| 1 | POST | /api/auth/register | 无需 token | 注册，首个用户自动成为 admin |
| 2 | POST | /api/auth/login | 无需 token | 登录，返回 JWT |
| 3 | GET | /api/auth/me | Bearer token | 当前用户信息 |
| 4 | POST | /api/documents/upload | Bearer token | 上传 PDF 文档 |
| 5 | GET | /api/documents | Bearer token | 文档列表 |
| 6 | GET | /api/documents/{id} | Bearer token | 文档详情 |
| 7 | DELETE | /api/documents/{id} | Bearer token | 删除文档 |
| 8 | GET | /api/documents/{id}/images/{name} | Bearer token | 文档图片（解析产物） |
| 9 | GET | /api/documents/{id}/file | Bearer token | 文档在线预览/下载 |
| 10 | POST | /api/documents/{id}/obsolete | admin token | 标记文档作废 |
| 11 | POST | /api/documents/{id}/restore | admin token | 取消作废（自动重算版本状态） |
| 12 | GET | /api/documents/{id}/quality-report | Bearer token | 最新质检报告 |
| 13 | POST | /api/documents/{id}/quality-check | admin token | 手动触发质检 |
| 14 | POST | /api/documents/{id}/generate-cards | admin token | 生成知识卡片 |
| 15 | GET | /api/cards | Bearer token | 知识卡片列表（普通用户仅已发布） |
| 16 | POST | /api/cards/{id}/publish | admin token | 审核通过发布卡片 |
| 17 | POST | /api/cards/{id}/reject | admin token | 审核驳回卡片 |
| 18 | POST | /api/query | Bearer token | 智能问答 |
| 19 | GET | /api/conversations/{id}/messages | Bearer token | 会话历史 |
| 20 | GET | /api/admin/config | admin token | 全部配置（secret 脱敏） |
| 21 | PUT | /api/admin/config/{key} | admin token | 更新单项配置 |
| 22 | PUT | /api/admin/config | admin token | 批量更新配置 |
| 23 | POST | /api/admin/config/test-connection | admin token | 模型配置连接测试 |
| 24 | GET | /api/admin/users | admin token | 用户列表 |
| 25 | PUT | /api/admin/users/{id} | admin token | 维护用户组织字段与访问范围 |
| 26 | GET | /api/admin/audit-logs | admin token | 审计日志查询 |
| 27 | POST | /api/documents/{id}/approve | admin token | 审核通过发布 |
| 28 | POST | /api/documents/{id}/reject | admin token | 审核驳回 |
| 29 | GET | /api/admin/review-due | admin token | 复核到期文档 |
| 30 | GET | /api/settings | Bearer token | 前端配置（水印/文档域） |
| 31 | POST | /api/compare | Bearer token | 条款对比分析 |
| 32 | GET | /api/admin/integration | admin token | 集成配置读取（密钥脱敏） |
| 33 | POST | /api/admin/integration | admin token | 保存集成配置 |
| 34 | POST | /api/admin/integration/dingtalk/test | admin token | 钉钉连接测试 |
| 35 | POST | /api/admin/integration/dingtalk/sync-users | admin token | 钉钉通讯录同步 |
| 36 | POST | /api/admin/integration/dingtalk/notice | admin token | 钉钉工作通知 |
| 37 | POST | /api/auth/dingtalk-login | 无需 token | 钉钉 H5 免登 |
| 38 | GET | /api/admin/departments | admin token | 部门列表（含成员数） |
| 39 | POST | /api/admin/departments | admin token | 新建部门 |
| 40 | PUT | /api/admin/departments/{id} | admin token | 更新部门（防环） |
| 41 | DELETE | /api/admin/departments/{id} | admin token | 删除部门（成员保护） |
| 42 | POST | /api/admin/users | admin token | 创建用户 |
| 43 | POST | /api/admin/users/{id}/reset-password | admin token | 重置密码 |
| 44 | POST | /api/admin/users/{id}/toggle-active | admin token | 启用/停用用户 |
| 45 | POST | /api/auth/change-password | Bearer token | 自助修改密码 |
| 46 | GET | /api/conversations | Bearer token | 我的问答历史 |
| 47 | GET | /api/admin/dashboard | admin token | 运营看板统计 |
| 48 | POST | /api/bad-cases | Bearer token | 标记回答有误（bad case） |
| 49 | GET | /api/admin/bad-cases | admin token | bad case 台账 |
| 50 | PUT | /api/admin/bad-cases/{id} | admin token | bad case 状态流转与根因备注 |
| 26 | GET | /api/health | 无需 token | 健康检查 |

---

## 2. 认证接口

### 2.1 POST /api/auth/register：注册

无需 token。

**请求体**（application/json）：

| 字段 | 类型 | 必填 | 约束 | 说明 |
|------|------|------|------|------|
| username | string | 是 | 2-64 位，`^[a-zA-Z0-9_]+$` | 用户名 |
| password | string | 是 | 6-128 位 | 密码 |
| display_name | string | 否 | ≤128 位 | 显示名 |

**行为**：系统中无任何用户时，首个注册用户自动成为 `admin`，之后注册的用户均为 `user`。

**成功响应** 200：

```json
{
  "access_token": "eyJhbGciOiJIUzI1NiIs...",
  "token_type": "bearer",
  "role": "admin",
  "username": "admin"
}
```

**错误**：

| 状态码 | detail | 条件 |
|--------|--------|------|
| 400 | 用户名已存在 | 用户名重复 |
| 422 | 校验错误详情 | 字段格式不合法 |

### 2.2 POST /api/auth/login：登录

无需 token。

**请求体**：

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| username | string | 是 | 用户名（1-64 位） |
| password | string | 是 | 密码（1-128 位） |

**成功响应** 200：与注册相同的 `TokenResponse` 结构，并更新 `last_login`。

**错误**：

| 状态码 | detail | 条件 |
|--------|--------|------|
| 401 | 用户名或密码错误 | 用户不存在或密码不匹配 |
| 403 | 账号已禁用 | `is_active` 为 false |

### 2.3 GET /api/auth/me：当前用户信息

需 `Authorization: Bearer <token>`。

**成功响应** 200：

```json
{
  "id": 1,
  "username": "admin",
  "display_name": null,
  "role": "admin",
  "is_active": true,
  "created_at": "2026-01-01T00:00:00",
  "last_login": "2026-01-02T08:30:00"
}
```

**错误**：

| 状态码 | detail | 条件 |
|--------|--------|------|
| 401 | 未提供认证凭证 | 缺少 Authorization 头 |
| 401 | 无效或过期的认证凭证 | token 无效或超过 720 分钟过期 |
| 401 | 用户不存在或凭证无效 | token 中的用户已不存在 |
| 403 | 账号已禁用 | 用户被禁用 |

---

## 3. 文档管理接口

以下接口均需 `Authorization: Bearer <token>`。

### 3.1 POST /api/documents/upload：上传文档

**请求体**（multipart/form-data）：

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| file | file | 是 | PDF 文件 |
| title | string | 是 | 标准名称 |
| standard_no | string | 是 | 标准号，如 ISO 9001 |
| version | string | 否 | 版本，如 2015（默认空） |
| publish_date | string | 否 | 发布日期（默认空） |
| permission_tags | string | 否 | 权限标签 JSON 字符串数组（如 `"[\"valve\"]"`，默认空=公开） |

**行为**：文件存入对象存储，创建 `documents` 记录（`status=uploaded`），随后触发 Celery 异步解析任务。解析在后台进行，接口立即返回。

> **权限可见性**（全部文档/问答/图片/预览接口强制执行）：无标签文档公开；管理员可见全部；其余需用户标签与文档标签有交集。无权文档直链返回 404，检索不召回。

**成功响应** 200：

```json
{
  "id": 1,
  "status": "uploaded",
  "message": "文档已上传，正在后台解析"
}
```

**错误**：

| 状态码 | detail | 条件 |
|--------|--------|------|
| 422 | permission_tags 不是有效 JSON: ... | permission_tags 不是合法 JSON |
| 400 | 上传文件为空 | 文件内容为空 |

### 3.2 GET /api/documents：文档列表

**查询参数**：

| 参数 | 类型 | 默认 | 说明 |
|------|------|------|------|
| status | string | 无 | 按状态过滤（uploaded / parsing / parsed / vectorizing / published / failed / needs_review） |
| skip | int | 0 | 分页偏移 |
| limit | int | 20 | 每页条数 |

**成功响应** 200（按创建时间倒序）：

```json
[
  {
    "id": 1,
    "title": "质量管理体系 要求",
    "standard_no": "ISO 9001",
    "version": "2015",
    "publish_date": "2015-09",
    "file_name": "iso9001-2015.pdf",
    "status": "published",
    "parse_error": null,
    "created_at": "2026-01-01T00:00:00",
    "updated_at": "2026-01-01T00:05:00"
  }
]
```

### 3.3 GET /api/documents/{id}：文档详情

**路径参数**：`id`（int，文档 ID）

**成功响应** 200：单个 `DocumentOut` 对象，结构同上。

**错误**：404 `文档不存在`。

### 3.4 DELETE /api/documents/{id}：删除文档

**路径参数**：`id`（int，文档 ID）

**行为**：删除对象存储中的原始文件与解析结果 Markdown，删除 `documents` 记录并级联删除其 `chunks`（`chunk_vectors` 经外键级联一并删除）。

**成功响应** 200：

```json
{ "message": "文档已删除", "id": 1 }
```

**错误**：404 `文档不存在`。

### 3.5 GET /api/documents/{id}/images/{name}：文档图片

需 `Authorization: Bearer <token>`。返回 MinerU 解析产物 `images/` 中的图片字节（图片在解析入库时保存，Markdown 与文本块中的引用已改写为本接口地址）。

**路径参数**：`id`（文档 ID）、`name`（图片文件名，仅允许字母/数字/下划线/点/短横线）。

**成功响应** 200：图片二进制（Content-Type 按扩展名推断，默认 image/jpeg）。

**错误**：400 `非法图片名`；404 `文档不存在` / `图片不存在`。

> 前端聊天界面通过 fetch 带鉴权头获取图片后以 blob URL 展示，`<img>` 直接引用本接口会因缺少鉴权头返回 401。

### 3.6 GET /api/documents/{id}/file：文档在线预览/下载

需 `Authorization: Bearer <token>`。返回原始文档字节，浏览器内置 PDF 阅读器可直接渲染。

**查询参数**：`download`（bool，默认 false）。默认 `Content-Disposition: inline`（在线预览）；`download=1` 时为 `attachment`（下载）。

**成功响应** 200：原始文件字节（Content-Type 按文件名推断，默认 application/pdf），文件名以 UTF-8 编码保真返回。

**错误**：404 `文档不存在` / `文件不存在`。

---

## 4. 问答接口

以下接口均需 `Authorization: Bearer <token>`。

### 4.1 POST /api/query：智能问答

**请求体**（application/json）：

| 字段 | 类型 | 必填 | 默认 | 约束 | 说明 |
|------|------|------|------|------|------|
| question | string | 是 | - | - | 用户问题 |
| conversation_id | int | 否 | null | - | 会话 ID，为空则新建会话 |
| user_id | string | 否 | "anonymous" | - | 用户标识（新建会话时写入） |
| top_k | int | 否 | 5 | 1-20 | 召回数量 |
| standard_filter | string | 否 | null | - | 标准号前缀过滤，如 "GB 26640" |
| clause_no | string | 否 | null | - | 条款号精准匹配（含子条款），如 "3.1" |
| chapter_range | string | 否 | null | - | 章节范围，如 "3.1-3.4" |
| publish_from | string | 否 | null | - | 发布日期起（YYYY / YYYY-MM） |
| publish_to | string | 否 | null | - | 发布日期止 |
| current_only | bool | 否 | false | - | 仅检索现行有效标准 |

**行为**：执行完整 RAG 流程（向量化 → 相似度检索 → Rerank → LLM 生成），保存用户与助手消息到会话。

**成功响应** 200：

```json
{
  "answer": "根据 ISO 9001:2015 条款 4.1，组织应确定... [来源: ISO 9001 2015, 条款 4.1]",
  "citations": [
    {
      "document_id": 1,
      "document_title": "质量管理体系 要求",
      "standard_no": "ISO 9001",
      "version": "2015",
      "clause_no": "4.1",
      "section": "理解组织及其环境",
      "page_no": 12,
      "content": "组织应确定与其宗旨和战略方向相关...",
      "score": 0.87
    }
  ],
  "conversation_id": 3,
  "confidence": 0.72,
  "is_low_confidence": false
}
```

| 响应字段 | 说明 |
|----------|------|
| answer | 自然语言回答，含 `[来源: ...]` 引用标注 |
| citations | 引用列表，content 为原文片段（前 200 字） |
| conversation_id | 会话 ID，下次提问传入可延续多轮 |
| confidence | 置信度 0-1（召回块平均相似度） |
| is_low_confidence | 置信度低于 0.3 时为 true，前端提示「仅供参考，请以原文为准」 |
| unverified_citations | 回答中未能在检索结果核验的来源标注（前端黄色提示） |
| rewritten_query | 多轮上下文改写后的检索查询（未发生改写时为 null） |

**错误**：404 `会话不存在`（传入的 conversation_id 无效）。

### 4.2 GET /api/conversations/{id}/messages：会话历史

**路径参数**：`id`（int，会话 ID）

**成功响应** 200（按时间顺序）：

```json
[
  { "role": "user", "content": "ISO 9001 对内审有何要求？" },
  { "role": "assistant", "content": "根据条款 9.2..." }
]
```

**错误**：404 `会话不存在`。

---

## 5. 管理端接口

以下接口均需 **admin 角色** 的 Bearer token（普通用户返回 403 `需要管理员权限`）。

### 5.1 GET /api/admin/config：全部配置

返回全部系统配置项（19 项，按分类、键排序）。`is_secret=true` 的配置项（`llm_api_key`、`embedding_api_key`、`mineru_api_key`）的 value 固定返回 `****`，不泄露真实值。

**成功响应** 200：

```json
[
  {
    "key": "llm_api_base",
    "value": "https://api.openai.com/v1",
    "category": "llm",
    "description": "LLM API 地址",
    "is_secret": false
  },
  {
    "key": "llm_api_key",
    "value": "****",
    "category": "llm",
    "description": "LLM API Key",
    "is_secret": true
  }
]
```

### 5.2 PUT /api/admin/config/{key}：更新单项配置

**路径参数**：`key`（string，配置键）

**请求体**：

| 字段 | 类型 | 说明 |
|------|------|------|
| value | string \| null | 配置值，null 表示清空 |

**行为**：按 key 更新（不存在则新建），返回更新后的配置项。

**成功响应** 200：更新后的 `ConfigItem`（结构同上）。

> 注意：更新 secret 配置时，传入的 value 会直接覆盖存储值；响应中仍显示 `****`。修改后立即对后续检索/解析生效（配置读取为 DB 优先）。

### 5.3 PUT /api/admin/config：批量更新配置

**请求体**：

```json
{
  "items": {
    "llm_model": "gpt-4o",
    "retrieval_top_k": "15"
  }
}
```

`items` 为 `key -> value` 映射，value 可为 null（清空）。

**成功响应** 200：

```json
{ "updated": 2 }
```

### 5.4 POST /api/admin/config/test-connection：模型配置连接测试

**请求体**（application/json）：

| 字段 | 类型 | 必填 | 说明 |
|------|------|------|------|
| provider | string | 是 | 测试对象：`llm` / `embedding` / `mineru` |
| values | object | 否 | 临时覆盖的配置值（`key -> value`），用于保存前先验证；空值/缺失键表示沿用已保存配置 |

**行为**：按「values 覆盖值 > 数据库配置 > .env 默认值」的优先级取最终配置，实测模型服务连通性（15 秒超时），**不写入任何配置**：

- `llm`：发送一条最小对话请求，验证 API 地址、API Key 与模型名
- `embedding`：对短文本做一次向量化，并校验返回维度与 `embedding_dim` 配置一致

**成功响应** 200（HTTP 层成功，连接结果以 `success` 字段为准）：

```json
{
  "provider": "llm",
  "success": true,
  "message": "LLM 连接成功（模型 gpt-4o-mini，耗时 860 ms）",
  "latency_ms": 860,
  "detail": { "model": "gpt-4o-mini", "reply": "OK" }
}
```

| 响应字段 | 说明 |
|----------|------|
| success | 连接测试是否通过 |
| message | 结果描述（含模型名、耗时；失败时含错误原因） |
| latency_ms | 请求耗时（毫秒），失败时同样返回 |
| detail | 明细：llm 为 model/reply 或 model/error；embedding 为 model/dim 或 model/error；mineru 为 api_base/tiers 或 error |

Embedding 维度不匹配时 `success=false`，`message` 形如「Embedding 连接成功但向量维度不匹配：返回 1024，配置期望 1536」。

**错误**：

| 状态码 | detail | 条件 |
|--------|--------|------|
| 422 | provider 仅支持 llm / embedding / mineru | provider 不合法 |
| 422 | 配置项 xxx 的值无效: ... | values 中的值类型非法（如 embedding_dim 传非数字） |
| 403 | 需要管理员权限 | 普通用户调用 |

### 5.5 GET /api/admin/users：用户列表

**成功响应** 200（按 ID 排序）：

```json
[
  {
    "id": 1,
    "username": "admin",
    "display_name": null,
    "role": "admin",
    "is_active": true,
    "created_at": "2026-01-01T00:00:00",
    "last_login": "2026-01-02T08:30:00"
  }
]
```

---

## 6. 公开接口

### 6.1 GET /api/health：健康检查

无需 token。

**成功响应** 200：

```json
{ "status": "ok", "version": "0.1.0" }
```

---

## 7. 错误响应约定

所有错误响应统一为 FastAPI 默认结构：

```json
{ "detail": "错误描述" }
```

常见状态码：

| 状态码 | 含义 |
|--------|------|
| 400 | 业务校验失败（用户名重复、空文件等） |
| 401 | 未认证 / token 无效或过期 |
| 403 | 无权限（账号禁用、非管理员） |
| 404 | 资源不存在 |
| 422 | 请求体格式不合法 |

## 8. 认证使用示例

```bash
# 登录获取 token
curl -X POST http://localhost:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"your_password"}'

# 携带 token 访问
curl http://localhost:8000/api/documents \
  -H "Authorization: Bearer <access_token>"

# 智能问答
curl -X POST http://localhost:8000/api/query \
  -H "Authorization: Bearer <access_token>" \
  -H "Content-Type: application/json" \
  -d '{"question":"ISO 9001 对文件控制有什么要求？","top_k":5}'
```
