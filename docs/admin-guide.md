# 管理员使用手册

面向系统管理员，覆盖配置、组织、文档治理、运营与集成的全部后台操作。

## 1. 管理员账号

- 首个注册用户自动成为管理员（ADMIN）
- 后续用户默认普通用户（USER），由管理员在「用户管理」中提权或建号
- 管理员登录后顶栏出现「管理后台」入口（`/admin/index.html`）

## 2. 管理后台总览

| 页签 | 用途 |
|------|------|
| 系统配置 | 模型、解析、检索、安全、生命周期等全部运行参数 |
| 组织管理 | 部门树 + 用户全生命周期（左 3 : 右 7 布局）+ 钉钉通讯录同步 |
| 运营看板 | 处理量/问答数/无答案率/高频问题/预警 + bad case 台账 |
| 知识卡片 | 卡片审核发布（草稿/通过/驳回） |
| OA 集成 | 钉钉 / 泛微 OA 连接配置与联调 |
| 审计日志 | 全链路操作留痕查询 |

## 3. 系统配置

每个分组修改后点该组「保存」；**密钥类字段留空表示不修改**；模型类配置可点「测试连接」验证（llm / embedding / mineru / rerank）。

### 3.1 LLM 配置（llm 分组）

`llm_api_base` / `llm_api_key` / `llm_model` / `llm_max_tokens` / `llm_temperature`。OpenAI 兼容接口，改完立即生效（问答、卡片、对比总结共用）。

### 3.2 Embedding 配置（embedding 分组）

`embedding_api_base` / `embedding_api_key` / `embedding_model` / `embedding_dim`。**改维度需重建向量**：`python scripts/init_db.py` 会按配置迁移向量列（`vector(N)` 随生效配置 ALTER）。

### 3.3 解析配置（parser 分组）

`chunk_size`（默认 800）/ `chunk_overlap`（默认 120）/ `chunk_strategy`（默认 clause）。条款模式优先按 `## 3.1.3` 式标题切分，失败回落定长。

### 3.4 检索与精排（retrieval + rerank 分组）

| 配置 | 说明 |
|------|------|
| retrieval_top_k | 召回数量（默认 10） |
| rerank_top_k | 精排候选池（默认 20，≥ 召回数时扩大精排范围） |
| vector_weight / keyword_weight | 兜底排序权重（0.7 / 0.3，无 Rerank 时生效） |
| rerank_api_base / rerank_api_key / rerank_model | Rerank API（Cohere 兼容 `/rerank`，如 SiliconFlow bge-reranker）；留空自动权重兜底 |

### 3.5 MinerU OCR（mineru 分组）

`mineru_api_base` / `mineru_api_key` / `mineru_mode` / `mineru_engine` / `mineru_timeout`。支持 SaaS 与自部署 api-server（`/v1/tasks` 契约）；配置后扫描件走 OCR，未配置降级 PyMuPDF。

### 3.6 文档生命周期（lifecycle 分组）

- `review_required`（true/false）：开启后新文档解析完成进入「待审核」，需管理员「通过」才发布并开放检索；「驳回」退回待修正并留意见
- `review_cycle_days`（默认 365）：发布时自动排下次复核日期，到期清单见 `GET /api/admin/review-due`（看板同步显示）

### 3.7 安全（security 分组）

- `sensitive_words` + `sensitive_action`：敏感词库（逗号/换行分隔）与策略（`mask` 脱敏 / `block` 拦截 / `warn` 提示），对问答输出自动执行并记审计
- `watermark_enabled` / `watermark_template` / `watermark_opacity` / `watermark_angle`：预览水印；模板支持 `{username}/{employee_no}/{department}/{now}`
- `copy_protect`：预览区禁用复制与右键（PDF 阅读器在 iframe 内，文本选择无法从页面禁用，水印是主要威慑）

### 3.8 文档域（domains 分组）

`doc_domains` JSON 定义任意文档域（名称 / 默认操作权限 / 二级分类），留空使用内置三域（ISO 标准 / 行政制度 / 部门规章）。上传表单的「文档域/二级分类」下拉随配置动态变化。

## 4. 组织管理

左 3 : 右 7 布局：左侧部门列表（全部成员 / 未分配部门 / 部门树），点选后右侧实时过滤该部门成员。页头「同步钉钉通讯录」按钮：按工号（=钉钉 userid）批量建立/更新本地账号，同步后自动刷新部门与成员列表。

### 4.1 部门管理

- 树形结构：部门列表按树序 DFS 展开（子部门紧跟父部门，带层级连接线与缩进）；上级部门任意层级，编辑弹层可随时调整
- 部门编码唯一（预留 OA 同步主键），重名 409 拒绝
- **防环校验**：上级不能指向自己或自己的下级（422）
- **成员保护**：有子部门或成员的部门不可删除（409），先迁移成员再删

### 4.2 用户管理

- **新建用户**：用户名（2-64 位字母/数字/下划线）/ 密码（≥6 位）/ 角色 / 工号 / 部门 / 岗位 / 文档域授权 / 权限标签
- **编辑**：组织字段、域授权、标签随时调整；编辑时密码留空不修改
- **重置密码 / 启用停用**：停用后无法登录（钉钉免登同步校验）

### 4.3 权限模型

- 角色：管理员 / 普通用户两级（**RBAC 角色权限管理为后续待办**，将引入角色表与权限模板）
- 文档域 ACL + 操作级权限（preview / query / download / edit）+ 用户权限标签（与文档标签交集可见）

## 5. 文档治理

### 5.1 上传与状态跟踪

状态流转：`uploaded → parsing → vectorizing → published`（失败 `failed` / 待修正 `needs_review`）。文档表可「刷新」单文档状态、看解析错误详情。

### 5.2 版本管理

- 同标准多版本自动成族：`current`（现行）/ `historical`（历史）/ `obsolete`（作废）
- 新版本入库自动推断替代关系（国标年份后缀 `GB/T 12220-2015` 直接识别），旧版标「已由新版本替代」
- 「版本」按钮打开版本面板：设为当前 / 作废 / 恢复；普通用户仅现行版本默认可见

### 5.3 知识质检（自动）

解析完成后自动执行：标准号/版本格式、内容占比、重复检测、时效性（E001/E002 错误 + W001-W008 警告），0-100 评分。**不通过自动置「待修正」并排除出检索**。文档表显示质检徽章，可手动「质检」重跑。

### 5.4 解析质量校验

W006 页眉残留 / W007 条款缺口 / W008 标准号一致性（normalize 统一 GB/T≡GB T），附表格数、条款数指标（`GET /api/documents/{id}/parse-quality`）。

### 5.5 知识卡片

解析后自动提炼五类卡片（术语定义 / 技术指标 / 规范要求 / 操作流程 / 测试方法），进入「知识卡片」页签审核：通过 → 发布；驳回 → 带理由退回。卡片绑定条款出处，用户端有独立页签。

### 5.6 高级检索

用户端检索面板：条款号精准、章节范围、发布日期区间、仅现行有效、标准号筛选（5 维过滤组合）。

## 6. 运营

### 6.1 运营看板

文档处理量（总数/状态/近 7 日）、问答次数（总数/7 日/24 小时）、**无答案率**、高频问题 Top 10、最近提问、待审核/复核到期/卡片草稿预警、用户活跃度。进页实时统计。

### 6.2 Bad Case 台账（问答错误闭环）

用户在回答下点「⚠ 报告回答有误」（选分类+备注）自动入账；台账按状态流转：**待处理 → 已分析 → 已解决 / 已忽略**，「根因备注」记录分析结论（如“表格解析偏差，已修切分规则”）驱动分块/检索/Prompt 迭代。

### 6.3 审计日志

12 类操作留痕（登录/上传/预览/下载/问答/删除/权限/配置/审核/集成等），支持用户与时间过滤。

## 7. OA 集成

### 7.1 钉钉

「OA 集成」页签钉钉区块：AppKey / AppSecret（留空不修改）/ AgentId / 开关；支持

- **测试连接**：gettoken 实测（已在生产验证真实调用链路）
- **同步通讯录**：位于「组织管理」页签页头。采用**种子爬取**方案——在钉钉区块配置 `dingtalk_seed_userids`（逗号分隔的种子 userid），同步时反查种子所在部门并沿部门成员的部门归属逐层爬取全量人员（新版部门接口在部分网关不可用，此方案绕开部门枚举）
- **同步范围：部门 + 人员**。同步自动建立本地部门（编码=钉钉部门 id）并把人员挂入所属部门；上级部门关系在部门接口可用时自动建立
- **部门名说明**：钉钉部门详情接口需应用开通「部门信息读取」权限；未开通时部门名显示为「部门{id}」占位，可在组织管理里手工改名（改名不会被占位覆盖），权限开通后下轮同步自动刷新真实名称
- **发送测试通知**：企业工作通知（msgtype + msgcontent 契约）
- **H5 免登**：`POST /api/auth/dingtalk-login` 授权码换 userid → 按工号映射本地账号 → 签发登录态

### 7.2 泛微 OA

连接配置（API 地址 / AppID / AppSecret）与测试连接就绪；组织同步 / SSO / 审批流联调待企业侧资源到位。

## 8. 运维要点

### 8.1 安全

- `.env` 严禁入库（含 API Key / JWT 密钥）；密钥在后台配置，展示脱敏
- 定期审计「配置变更」与「权限变更」日志

### 8.2 健康检查

- 端点：`GET /api/health`，期望 `{"status":"ok","version":"0.1.0"}`
- Docker：`docker compose ps` 查看五个服务（api / worker / postgres / redis / rustfs）状态

### 8.3 数据备份

- PostgreSQL：`pg_dump iso_knowledge > backup.sql`
- 对象存储：Docker 卷备份 `docker run --rm -v knowledge-base_rustfs_data:/data -v $(pwd):/backup alpine tar czf /backup/rustfs.tar.gz /data`

### 8.4 服务重启

```bash
docker compose restart api worker     # 或
docker compose up -d --force-recreate
# 原生：Ctrl+C 后重新运行 scripts/run-native.ps1
```

## 9. 常见问题

| 现象 | 处理 |
|------|------|
| 上传后一直是「解析中」 | 看 Celery worker 日志；MinerU 配置错误会降级 PyMuPDF |
| 问答查不到新文档 | 确认文档已 published；质检不通过/待审核文档不进检索 |
| 保存配置报 500 | 已修复（审计埋点缺 db 注入）；如复现查 api 日志 |
| 钉钉通知报 msgcontent | 已按 msgtype+msgcontent 契约修复；确认 AgentId 与应用权限 |
| 个人中心打不开 | 已修复（跨端函数误引）；强刷新（Ctrl+F5）加载 v=.23 资源 |
