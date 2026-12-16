/* ============================================================
   通用知识库 — 前端逻辑（原生 JS，无框架）
   API 基础地址：/api（相对路径）
   ============================================================ */
"use strict";

const API_BASE = "/api";
const USER_ID_KEY = "iso_kb_user_id";
const SESSIONS_KEY = "iso_kb_sessions";
const AUTH_TOKEN_KEY = "auth_token";
const AUTH_ROLE_KEY = "user_role";
const AUTH_USERNAME_KEY = "username";
const POLL_INTERVAL_MS = 2500;
const POLL_MAX_ATTEMPTS = 120; // 最长约 5 分钟

/* ---------------- 工具函数 ---------------- */

function $(sel) {
  return document.querySelector(sel);
}

function esc(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function renderMarkdown(text) {
  // LLM 回答按 Markdown 渲染（marked + DOMPurify 消毒）；库未加载时回退纯文本
  const raw = text === null || text === undefined ? "" : String(text);
  if (typeof marked === "undefined" || typeof DOMPurify === "undefined") {
    return esc(raw).replace(/\n/g, "<br>");
  }
  const html = DOMPurify.sanitize(marked.parse(raw, { gfm: true, breaks: true }));
  return renderMath(html);
}

function renderMath(html) {
  // LaTeX 公式渲染（KaTeX auto-render）；公式解析失败时保留原始文本
  if (typeof renderMathInElement === "undefined") return html;
  const el = document.createElement("div");
  el.innerHTML = html;
  try {
    renderMathInElement(el, {
      delimiters: [
        { left: "$$", right: "$$", display: true },
        { left: "\\[", right: "\\]", display: true },
        { left: "\\(", right: "\\)", display: false },
        { left: "$", right: "$", display: false },
      ],
      throwOnError: false,
      errorCallback: function () {
        return true; // 解析失败跳过该公式，保留原文
      },
    });
  } catch (e) {
    // 渲染异常时保留已消毒的 Markdown HTML
  }
  return el.innerHTML;
}

function hydrateImages(container) {
  // 回答中的图片需带鉴权头获取，用 blob URL 填充 <img src>
  container.querySelectorAll("img").forEach((img) => {
    const src = img.getAttribute("src") || "";
    if (src.indexOf("/api/") !== 0) return;
    fetch(src, { headers: getAuthHeaders() })
      .then((resp) => (resp.ok ? resp.blob() : Promise.reject(new Error("HTTP " + resp.status))))
      .then((blob) => {
        img.src = URL.createObjectURL(blob);
      })
      .catch(() => {
        img.classList.add("img-broken");
        img.alt = (img.alt || "图片") + "（加载失败）";
      });
  });
}

function getUserId() {
  let uid = localStorage.getItem(USER_ID_KEY);
  if (!uid) {
    uid = "user_" + Math.random().toString(36).slice(2, 10) + Date.now().toString(36);
    localStorage.setItem(USER_ID_KEY, uid);
  }
  return uid;
}

let toastTimer = null;
function toast(msg, type) {
  const el = $("#toast");
  el.textContent = msg;
  el.className = "toast" + (type ? " " + type : "");
  el.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.hidden = true;
  }, 2600);
}

/* ---------------- 认证 Token 管理 ---------------- */

function getAuthHeaders() {
  return { Authorization: "Bearer " + localStorage.getItem(AUTH_TOKEN_KEY) };
}

function clearAuth() {
  localStorage.removeItem(AUTH_TOKEN_KEY);
  localStorage.removeItem(AUTH_ROLE_KEY);
  localStorage.removeItem(AUTH_USERNAME_KEY);
}

function handleAuthError(resp) {
  if (resp && resp.status === 401) {
    clearAuth();
    location.href = "login.html";
    return true;
  }
  return false;
}

function logout() {
  localStorage.clear();
  location.href = "login.html";
}

function ensureLoggedIn() {
  if (!localStorage.getItem(AUTH_TOKEN_KEY)) {
    location.href = "login.html";
    return false;
  }
  const nameEl = $("#topbar-username");
  if (nameEl) nameEl.textContent = localStorage.getItem(AUTH_USERNAME_KEY) || "";
  const adminBtn = $("#admin-entry-btn");
  if (adminBtn) adminBtn.hidden = localStorage.getItem(AUTH_ROLE_KEY) !== "admin";
  return true;
}

async function apiFetch(path, options) {
  const opts = options || {};
  const headers = Object.assign({}, opts.headers || {}, getAuthHeaders());
  const resp = await fetch(API_BASE + path, Object.assign({}, opts, { headers: headers }));
  if (handleAuthError(resp)) {
    throw new Error("登录已过期，请重新登录");
  }
  if (!resp.ok) {
    let detail = "";
    try {
      const data = await resp.json();
      detail = data.detail || data.message || JSON.stringify(data);
    } catch (e) {
      detail = resp.statusText;
    }
    throw new Error("HTTP " + resp.status + (detail ? "：" + detail : ""));
  }
  return resp.json();
}

/* ---------------- 状态定义 ---------------- */

const STATUS_MAP = {
  published:    { label: "已发布",   cls: "status-published" },
  failed:       { label: "失败",     cls: "status-failed" },
  needs_review: { label: "待复核",   cls: "status-review" },
  parsing:      { label: "解析中",   cls: "status-parsing" },
  uploaded:     { label: "已上传",   cls: "status-parsing" },
  parsed:       { label: "已解析",   cls: "status-parsing" },
  vectorizing:  { label: "向量化中", cls: "status-parsing" },
};

function statusInfo(status) {
  const key = String(status || "").toLowerCase();
  return STATUS_MAP[key] || { label: status || "未知", cls: "status-parsing" };
}

function statusBadgeHtml(status, parseError) {
  const info = statusInfo(status);
  const errTip =
    info.cls === "status-failed" && parseError
      ? ` title="${esc(parseError)}"`
      : "";
  return `<span class="status-badge ${info.cls}"${errTip}>${esc(info.label)}</span>`;
}

const TERMINAL_STATUSES = ["published", "failed", "needs_review"];

/* ---------------- 版本状态 ---------------- */

const VERSION_STATE_INFO = {
  current: { label: "现行", cls: "status-published" },
  historical: { label: "历史版本", cls: "status-review" },
  obsolete: { label: "作废", cls: "status-failed" },
};

function versionBadgeHtml(state) {
  const info = VERSION_STATE_INFO[state] || VERSION_STATE_INFO.current;
  return `<span class="status-badge ${info.cls}" title="版本状态">${info.label}</span>`;
}

function isAdmin() {
  return localStorage.getItem(AUTH_ROLE_KEY) === "admin";
}

/* ---------------- 全局状态 ---------------- */

let documents = [];
let selectedDocId = null;
let currentConversationId = null;
let isQuerying = false;
let pollTimer = null;

/* ---------------- 会话列表（localStorage 持久化） ---------------- */

function loadSessions() {
  try {
    return JSON.parse(localStorage.getItem(SESSIONS_KEY)) || [];
  } catch (e) {
    return [];
  }
}

function saveSessions(sessions) {
  localStorage.setItem(SESSIONS_KEY, JSON.stringify(sessions));
}

function upsertSession(conversationId, title) {
  if (!conversationId) return;
  const sessions = loadSessions();
  const existing = sessions.find((s) => s.id === conversationId);
  if (existing) {
    existing.ts = Date.now();
  } else {
    sessions.unshift({ id: conversationId, title: title || "未命名会话", ts: Date.now() });
  }
  saveSessions(sessions);
  renderSessions();
}

function removeSession(conversationId) {
  const sessions = loadSessions().filter((s) => s.id !== conversationId);
  saveSessions(sessions);
  if (currentConversationId === conversationId) {
    startNewConversation();
  } else {
    renderSessions();
  }
}

function renderSessions() {
  const list = $("#session-list");
  const empty = $("#session-empty");
  const sessions = loadSessions().sort((a, b) => b.ts - a.ts);

  empty.hidden = sessions.length > 0;
  list.innerHTML = sessions
    .map(
      (s) => `
      <li class="session-item${s.id === currentConversationId ? " active" : ""}"
          data-conv-id="${s.id}" title="${esc(s.title)}">
        <span class="session-label">${esc(s.title)}</span>
        <button class="session-del" data-del-conv="${s.id}" title="删除会话" aria-label="删除会话">×</button>
      </li>`
    )
    .join("");
}

/* ---------------- 文档列表 ---------------- */

async function loadDocuments() {
  try {
    documents = await apiFetch("/documents");
    if (!Array.isArray(documents)) documents = [];
  } catch (err) {
    documents = [];
    toast("文档列表加载失败：" + err.message, "error");
  }
  renderSidebarDocs();
  renderDocTable();
  $("#doc-count-label").textContent = documents.length + " 份文档";
}

function renderSidebarDocs() {
  const list = $("#sidebar-doc-list");
  const empty = $("#sidebar-empty");
  empty.hidden = documents.length > 0;

  list.innerHTML = documents
    .map((doc) => {
      const info = statusInfo(doc.status);
      return `
      <li class="doc-list-item${doc.id === selectedDocId ? " selected" : ""}" data-doc-id="${doc.id}">
        <span class="doc-icon" data-preview-doc="${doc.id}" title="预览文档">PDF</span>
        <span class="doc-meta">
          <span class="doc-title" title="${esc(doc.title)}">${esc(doc.title)}</span>
          <span class="doc-sub">
            <span>${esc(doc.standard_no)}${doc.version ? " " + esc(doc.version) : ""}</span>
            <span class="status-badge ${info.cls}">${esc(info.label)}</span>
            ${versionBadgeHtml(doc.version_state)}
          </span>
        </span>
        <button class="doc-delete" data-del-doc="${doc.id}" title="删除文档" aria-label="删除文档">×</button>
      </li>`;
    })
    .join("");
}

function renderDocTable() {
  const tbody = $("#doc-table-body");
  const empty = $("#table-empty");
  empty.classList.toggle("show", documents.length === 0);

  tbody.innerHTML = documents
    .map(
      (doc) => `
      <tr data-doc-id="${doc.id}" class="${doc.id === selectedDocId ? "selected" : ""}">
        <td>
          <span class="cell-title" title="${esc(doc.title)}">${esc(doc.title)}</span>
          <span class="cell-file">${esc(doc.file_name || "")}</span>
        </td>
        <td>${esc(doc.standard_no)}</td>
        <td>${esc(doc.version || "—")}</td>
        <td>
          ${statusBadgeHtml(doc.status, doc.parse_error)}
          ${versionBadgeHtml(doc.version_state)}
          ${doc.review_state === "pending" ? `<span class="status-badge status-review" title="审核状态">待审核</span>` : ""}
          ${doc.review_state === "rejected" ? `<span class="status-badge status-failed" title="审核意见：${esc(doc.review_note || "")}">已驳回</span>` : ""}
          ${
            doc.quality_score !== null && doc.quality_score !== undefined
              ? `<span class="status-badge ${doc.quality_passed ? "status-published" : "status-failed"}" title="质检评分">质检 ${doc.quality_score}</span>`
              : ""
          }
          ${doc.superseded_by_id ? `<span class="parse-error-note" title="文档 ID ${esc(doc.superseded_by_id)}">已由新版本替代</span>` : ""}
          ${doc.status === "failed" && doc.parse_error ? `<span class="parse-error-note" title="${esc(doc.parse_error)}">${esc(doc.parse_error)}</span>` : ""}
        </td>
        <td class="col-actions">
          <span class="row-actions">
            <button class="btn btn-outline btn-sm" data-doc-detail="${doc.id}">详情</button>
            <button class="btn btn-outline btn-sm" data-preview-doc="${doc.id}">预览</button>
            <button class="btn btn-outline btn-sm" data-refresh-doc="${doc.id}">刷新</button>
            ${
              isAdmin()
                ? `${
                    doc.version_state === "obsolete"
                      ? `<button class="btn btn-outline btn-sm" data-restore-doc="${doc.id}">恢复</button>`
                      : `<button class="btn btn-outline btn-sm" data-obsolete-doc="${doc.id}">作废</button>`
                  }
                  <button class="btn btn-outline btn-sm" data-check-doc="${doc.id}">质检</button>
                  ${
                    doc.review_state === "pending" || doc.review_state === "rejected"
                      ? `<button class="btn btn-outline btn-sm" data-approve-doc="${doc.id}">通过</button>
                         <button class="btn btn-outline btn-sm" data-reject-doc="${doc.id}">驳回</button>`
                      : ""
                  }`
                : ""
            }
            <button class="btn btn-danger-ghost btn-sm" data-del-doc="${doc.id}">删除</button>
          </span>
        </td>
      </tr>`
    )
    .join("");
}

async function refreshOneDocument(id) {
  try {
    const detail = await apiFetch("/documents/" + id);
    const idx = documents.findIndex((d) => d.id === id);
    if (idx >= 0) documents[idx] = detail;
    else documents.unshift(detail);
    renderSidebarDocs();
    renderDocTable();
    return detail;
  } catch (err) {
    toast("刷新文档失败：" + err.message, "error");
    return null;
  }
}

async function deleteDocument(id) {
  const doc = documents.find((d) => d.id === id);
  const name = doc ? doc.title : "该文档";
  if (!confirm(`确定删除「${name}」？删除后其向量数据将一并移除。`)) return;
  try {
    await apiFetch("/documents/" + id, { method: "DELETE" });
    toast("已删除：" + name, "success");
    if (selectedDocId === id) selectedDocId = null;
    await loadDocuments();
  } catch (err) {
    toast("删除失败：" + err.message, "error");
  }
}

async function setDocumentVersionState(id, action) {
  const label = action === "obsolete" ? "作废" : "恢复";
  if (!confirm(`确定${label}该文档？`)) return;
  try {
    await apiFetch("/documents/" + id + "/" + action, { method: "POST" });
    toast(`已${label}`, "success");
    await loadDocuments();
  } catch (err) {
    toast(`${label}失败：` + err.message, "error");
  }
}

async function setReviewState(id, action) {
  const isReject = action === "reject";
  const note = isReject ? prompt("驳回意见（可空）：") : null;
  if (isReject && note === null) return;
  try {
    const url = "/documents/" + id + "/" + action + (isReject ? "?note=" + encodeURIComponent(note || "") : "");
    await apiFetch(url, { method: "POST" });
    toast(isReject ? "已驳回" : "已审核通过并发布", "success");
    await loadDocuments();
  } catch (err) {
    toast("审核失败：" + err.message, "error");
  }
}

async function runQualityCheck(id) {
  try {
    const report = await apiFetch("/documents/" + id + "/quality-check", { method: "POST" });
    const issues = (report.issues || []).map((i) => i.message).join("；");
    toast(
      `质检完成：${report.score} 分（${report.passed ? "通过" : "未通过"}）${issues ? "，" + issues : ""}`,
      report.passed ? "success" : "error"
    );
    await loadDocuments();
  } catch (err) {
    toast("质检失败：" + err.message, "error");
  }
}

/* ---------------- 文档在线预览 ---------------- */

let previewObjectUrl = null;

async function openDocPreview(id, page) {
  const doc = documents.find((d) => d.id === id);
  try {
    const resp = await fetch(API_BASE + "/documents/" + id + "/file", {
      headers: getAuthHeaders(),
    });
    if (handleAuthError(resp)) return;
    if (!resp.ok) throw new Error("HTTP " + resp.status);
    const blob = await resp.blob();
    if (previewObjectUrl) URL.revokeObjectURL(previewObjectUrl);
    previewObjectUrl = URL.createObjectURL(blob);
    $("#preview-title").textContent =
      (doc ? doc.title : "文档") + (doc && doc.file_name ? " · " + doc.file_name : "");
    $("#preview-frame").src = previewObjectUrl + (page ? "#page=" + page : "");
    const dl = $("#preview-download");
    if (doc && doc.can_download === false) {
      dl.hidden = true;
    } else {
      dl.hidden = false;
      dl.href = previewObjectUrl;
      dl.setAttribute("download", (doc && doc.file_name) || "document.pdf");
    }
    $("#preview-overlay").hidden = false;
    document.body.style.overflow = "hidden";
    renderWatermark();
  } catch (err) {
    toast("预览失败：" + err.message, "error");
  }
}

function closeDocPreview() {
  $("#preview-overlay").hidden = true;
  $("#preview-frame").src = "about:blank";
  document.body.style.overflow = "";
  if (previewObjectUrl) {
    URL.revokeObjectURL(previewObjectUrl);
    previewObjectUrl = null;
  }
}

function bindPreview() {
  $("#preview-close").addEventListener("click", closeDocPreview);
  $("#preview-overlay").addEventListener("click", (e) => {
    if (e.target.id === "preview-overlay") closeDocPreview();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("#preview-overlay").hidden) closeDocPreview();
  });
}

function selectDocument(id) {
  selectedDocId = id;
  switchTab("upload");
  renderSidebarDocs();
  renderDocTable();
  const row = document.querySelector(`#doc-table-body tr[data-doc-id="${id}"]`);
  if (row) row.scrollIntoView({ behavior: "smooth", block: "center" });
}

/* ---------------- Tab 切换 ---------------- */

function switchTab(name) {
  document.querySelectorAll(".tab").forEach((t) => {
    const active = t.dataset.tab === name;
    t.classList.toggle("active", active);
    t.setAttribute("aria-selected", active ? "true" : "false");
  });
  $("#panel-upload").classList.toggle("active", name === "upload");
  $("#panel-chat").classList.toggle("active", name === "chat");
  $("#panel-cards").classList.toggle("active", name === "cards");
  $("#panel-compare").classList.toggle("active", name === "compare");
  if (name === "cards") loadCards();
  if (name === "compare") fillCompareSelects();
  closeSidebar();
}

/* ---------------- 知识卡片 ---------------- */

const CARD_TYPE_LABELS = {
  definition: "定义",
  metric: "指标",
  requirement: "要求",
  process: "流程",
  method: "方法",
};
const CARD_STATUS_LABELS = { draft: "待审核", published: "已发布", rejected: "已驳回" };

function renderCards(cards) {
  const grid = $("#cards-grid");
  const empty = $("#cards-empty");
  empty.hidden = cards.length > 0;
  grid.innerHTML = cards
    .map((c) => {
      const statusCls =
        c.status === "published" ? "status-published" : c.status === "rejected" ? "status-failed" : "status-review";
      return `
      <div class="card-item">
        <div class="card-head">
          <span class="card-type-badge type-${esc(c.card_type)}">${CARD_TYPE_LABELS[c.card_type] || esc(c.card_type)}</span>
          <span class="status-badge ${statusCls}">${CARD_STATUS_LABELS[c.status] || esc(c.status)}</span>
          ${c.confidence !== null && c.confidence !== undefined && c.confidence < 0.5 ? `<span class="card-low-conf">待人工确认</span>` : ""}
        </div>
        <h4 class="card-title">${esc(c.title)}</h4>
        <div class="card-content markdown-body">${renderMarkdown(c.content)}</div>
        ${c.scope ? `<div class="card-scope"><b>适用范围</b>：${esc(c.scope)}</div>` : ""}
        <div class="card-foot">
          <span class="card-source">${esc(c.document_title || "")}${c.clause_no ? " · 条款 " + esc(c.clause_no) : ""}${c.page_no ? " · 第 " + esc(c.page_no) + " 页" : ""}</span>
          <span class="card-actions">
            <button class="btn btn-outline btn-sm" data-card-preview="${c.document_id}" data-card-page="${c.page_no ?? ""}">原文</button>
            ${isAdmin() && c.status !== "published" ? `<button class="btn btn-outline btn-sm" data-card-publish="${c.id}">发布</button>` : ""}
            ${isAdmin() && c.status !== "rejected" ? `<button class="btn btn-outline btn-sm" data-card-reject="${c.id}">驳回</button>` : ""}
          </span>
        </div>
      </div>`;
    })
    .join("");
}

async function loadCards() {
  const status = $("#cards-status-filter").value;
  const type = $("#cards-type-filter").value;
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  if (type) params.set("card_type", type);
  try {
    const cards = await apiFetch("/cards?" + params.toString());
    renderCards(Array.isArray(cards) ? cards : []);
  } catch (err) {
    renderCards([]);
    toast("知识卡片加载失败：" + err.message, "error");
  }
}

async function setCardStatus(id, action) {
  try {
    await apiFetch("/cards/" + id + "/" + action, { method: "POST" });
    toast(action === "publish" ? "卡片已发布" : "卡片已驳回", "success");
    await loadCards();
  } catch (err) {
    toast("操作失败：" + err.message, "error");
  }
}


/* ---------------- 应用配置（水印/防复制/文档域） ---------------- */

let APP_SETTINGS = null;
let ME = null;

async function loadAppSettings() {
  try {
    APP_SETTINGS = await apiFetch("/settings");
    ME = await apiFetch("/auth/me");
  } catch (e) { APP_SETTINGS = APP_SETTINGS || {}; }
  populateDomainSelects();
  applyCopyProtect();
}

function populateDomainSelects() {
  const domainSel = $("#f-domain");
  const catSel = $("#f-category");
  if (!domainSel) return;
  const domains = (APP_SETTINGS && APP_SETTINGS.domains) || [];
  domainSel.innerHTML = domains
    .map((d) => '<option value="' + esc(d.key) + '">' + esc(d.name || d.key) + '</option>')
    .join("") || '<option value="iso">ISO标准</option>';
  const fillCats = () => {
    const dom = domains.find((d) => d.key === domainSel.value);
    const cats = (dom && dom.categories) || [];
    catSel.innerHTML = '<option value="">未分类</option>' + cats
      .map((c) => '<option value="' + esc(c) + '">' + esc(c) + '</option>')
      .join("");
  };
  fillCats();
  domainSel.addEventListener("change", fillCats);
}

function applyCopyProtect() {
  const wm = (APP_SETTINGS && APP_SETTINGS.watermark) || {};
  const panel = $(".preview-panel");
  if (panel) panel.classList.toggle("copy-protect", !!wm.copy_protect);
}

function renderWatermark() {
  const wm = (APP_SETTINGS && APP_SETTINGS.watermark) || {};
  const panel = $(".preview-panel");
  if (!panel) return;
  const old = panel.querySelector(".watermark-layer");
  if (old) old.remove();
  if (!wm.enabled) return;
  const now = new Date().toLocaleString();
  const text = (wm.template || "{username}")
    .replace(/\{username\}/g, (ME && ME.username) || "")
    .replace(/\{employee_no\}/g, (ME && ME.employee_no) || "")
    .replace(/\{department\}/g, (ME && ME.department) || "")
    .replace(/\{now\}/g, now);
  const layer = document.createElement("div");
  layer.className = "watermark-layer";
  layer.setAttribute("aria-hidden", "true");
  const tile = '<span class="watermark-tile" style="opacity:' + (Number(wm.opacity) || 0.12) + ';transform:rotate(' + (Number(wm.angle) || -22) + 'deg)">' + esc(text) + '</span>';
  layer.innerHTML = new Array(24).fill(tile).join("");
  panel.appendChild(layer);
}


/* ---------------- 文档详情弹层 ---------------- */

function fmtWhen(v) {
  return v ? String(v).replace("T", " ").slice(0, 16) : "—";
}

function stdKey(s) {
  return String(s || "").toLowerCase().replace(/[\s\/-]/g, "");
}

function openDocModal(doc) {
  if (!doc) return;
  const STATUS_TEXT = {
    uploaded: "已上传", parsing: "解析中", vectorizing: "向量化中", published: "已发布",
    failed: "解析失败", needs_review: "待修正", current: "现行", historical: "历史版本", obsolete: "已作废",
  };
  const domains = (APP_SETTINGS && APP_SETTINGS.domains) || [];
  const dom = domains.find((d) => d.key === (doc.doc_domain || "iso"));
  const reviewLabel =
    doc.review_state === "pending" ? "待审核" : doc.review_state === "rejected" ? "已驳回" : "—";
  const rows = [
    ["标准名称", doc.title],
    ["标准号", doc.standard_no],
    ["版本", doc.version],
    ["发布日期", doc.publish_date],
    ["解析状态", STATUS_TEXT[doc.status] || doc.status],
    ["版本状态", STATUS_TEXT[doc.version_state] || doc.version_state],
    ["审核状态", reviewLabel + (doc.review_note ? "（" + doc.review_note + "）" : "")],
    ["下次复核", doc.next_review_at || "—"],
    ["文档域", (dom && dom.name) || doc.doc_domain || "iso"],
    ["二级分类", doc.category || "—"],
    ["权限标签", (doc.permission_tags || []).join(", ") || "—"],
    ["质检", doc.quality_score !== null && doc.quality_score !== undefined ? doc.quality_score + (doc.quality_passed ? "（通过）" : "（不通过）") : "—"],
    ["上传时间", fmtWhen(doc.created_at)],
    ["解析错误", doc.parse_error || "—"],
  ];
  const family = documents.filter((d) => stdKey(d.standard_no) === stdKey(doc.standard_no));
  $("#doc-modal-title").textContent = (doc.standard_no || doc.title || "") + " 详情";
  $("#doc-modal-body").innerHTML =
    '<div class="meta-grid">' + rows.map((r) => '<div class="meta-cell"><div class="meta-label">' + esc(r[0]) + '</div><div class="meta-value">' + esc(String(r[1] ?? "—")) + '</div></div>').join("") + '</div>' +
    (family.length > 1 ?
      '<h4 style="margin:16px 0 8px;font-size:13px">版本族（' + family.length + '）</h4><div class="dept-list" style="max-height:180px">' +
      family.map((d) => '<div class="dept-item"><span class="dept-name">' + esc((d.version || "") + " · " + (STATUS_TEXT[d.version_state] || d.version_state || "")) + '</span><button class="btn btn-outline btn-sm" data-family-preview="' + d.id + '">预览</button></div>').join("") +
      '</div>' : "");
  $("#doc-modal-preview").dataset.previewDoc = doc.id;
  $("#doc-modal").hidden = false;
}

/* ---------------- 个人中心 ---------------- */

async function openMeModal() {
  const info = ME || {};
  const rows = [
    ["用户名", info.username],
    ["显示名称", info.display_name],
    ["角色", info.role === "admin" ? "管理员" : "普通用户"],
    ["工号", info.employee_no],
    ["部门", info.department || "—"],
    ["岗位", info.position],
    ["权限标签", (info.permission_tags || []).join(", ") || "—"],
    ["文档域授权", (info.domain_access || []).join(", ") || "全部域"],
  ];
  $("#me-info").innerHTML = rows
    .map((r) => '<div class="meta-cell"><div class="meta-label">' + esc(r[0]) + '</div><div class="meta-value">' + esc(String(r[1] ?? "—")) + '</div></div>')
    .join("");
  let convs = [];
  try {
    convs = ((await apiFetch("/conversations")) || []).slice(0, 10);
  } catch (e) {
    convs = [];
  }
  $("#me-conversations").innerHTML =
    convs.length
      ? convs
          .map((c) => '<div class="dept-item" data-me-conv="' + c.id + '"><span class="dept-name">' + esc(c.title || "未命名对话") + '</span><span class="dept-count">' + esc(fmtWhen(c.updated_at)) + '</span></div>')
          .join("")
      : '<div class="empty-hint">暂无问答记录</div>';
  $("#me-modal").hidden = false;
}

async function changeMyPassword() {
  const oldPwd = $("#me-old").value;
  const newPwd = $("#me-new").value;
  if (newPwd !== $("#me-new2").value) { toast("两次输入的新密码不一致", "error"); return; }
  try {
    await apiFetch("/auth/change-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ old_password: oldPwd, new_password: newPwd }),
    });
    toast("密码已修改", "success");
    $("#me-old").value = $("#me-new").value = $("#me-new2").value = "";
  } catch (err) {
    toast("修改失败：" + err.message, "error");
  }
}

/* ---------------- 条款对比 ---------------- */

const CMP_STATUS = { added: "新增", deleted: "删除", modified: "修改" };

function fillCompareSelects() {
  const opts = documents
    .map((d) => '<option value="' + d.id + '">' + esc((d.standard_no || "") + " " + (d.version || "") + " · " + (d.title || "")) + '</option>')
    .join("");
  $("#cmp-doc-a").innerHTML = opts;
  $("#cmp-doc-b").innerHTML = opts;
  if (documents.length > 1) $("#cmp-doc-b").selectedIndex = 1;
}

async function runCompare() {
  const a = Number($("#cmp-doc-a").value);
  const b = Number($("#cmp-doc-b").value);
  if (!a || !b || a === b) { toast("请选择两个不同文档", "error"); return; }
  $("#cmp-run-btn").disabled = true;
  toast("对比分析中…", "success");
  try {
    const body = { document_a: a, document_b: b };
    const prefix = $("#cmp-prefix").value.trim();
    if (prefix) body.clause_prefix = prefix;
    const result = await apiFetch("/compare", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    renderCompare(result);
  } catch (err) {
    toast("对比失败：" + err.message, "error");
  } finally {
    $("#cmp-run-btn").disabled = false;
  }
}

function renderCompare(result) {
  const stats = result.stats || {};
  const summary = $("#cmp-summary");
  summary.hidden = false;
  summary.innerHTML = '<b>' + esc(result.document_a.standard_no) + ' → ' + esc(result.document_b.standard_no) + '</b>　' +
    '新增 <b>' + (stats.added || 0) + '</b> · 删除 <b>' + (stats.deleted || 0) + '</b> · 修改 <b>' + (stats.modified || 0) + '</b> · 未变 ' + (stats.unchanged || 0) +
    '<div class="compare-note">' + esc(result.summary || '') + '</div>';
  const rows = result.rows || [];
  $("#cmp-empty").hidden = rows.length > 0;
  $("#cmp-result-card").hidden = rows.length === 0;
  $("#cmp-table-body").innerHTML = rows
    .map((r) => {
      const cls = r.status === "added" ? "status-published" : r.status === "deleted" ? "status-failed" : "status-review";
      return '<tr>' +
        '<td><b>' + esc(r.clause_no) + '</b></td>' +
        '<td><span class="status-badge ' + cls + '">' + (CMP_STATUS[r.status] || esc(r.status)) + '</span></td>' +
        '<td class="cmp-content">' + esc(r.content_a || "—") + '</td>' +
        '<td class="cmp-content">' + esc(r.content_b || "—") + '</td>' +
        '<td>' + (r.similarity ?? "—") + '</td></tr>';
    })
    .join("");
}

function bindCitations() {
  // 引用卡片「原文」跳转（聊天消息动态渲染，用文档级委托）
  document.addEventListener("click", (e) => {
    const jump = e.target.closest("[data-cite-preview]");
    if (jump) {
      openDocPreview(Number(jump.dataset.citePreview), jump.dataset.citePage || null);
    }
  });
}

function bindCards() {
  $("#cards-grid").addEventListener("click", (e) => {
    const preview = e.target.closest("[data-card-preview]");
    if (preview) {
      openDocPreview(Number(preview.dataset.cardPreview), preview.dataset.cardPage || null);
      return;
    }
    const publish = e.target.closest("[data-card-publish]");
    if (publish) {
      setCardStatus(Number(publish.dataset.cardPublish), "publish");
      return;
    }
    const reject = e.target.closest("[data-card-reject]");
    if (reject) setCardStatus(Number(reject.dataset.cardReject), "reject");
  });
  $("#cards-refresh-btn").addEventListener("click", loadCards);
  $("#cards-status-filter").addEventListener("change", loadCards);
  $("#cards-type-filter").addEventListener("change", loadCards);
  if (!isAdmin()) $("#cards-status-filter").hidden = true;
}

/* ---------------- 文档上传 ---------------- */

function setUploadStatus(badgeText, badgeCls, progressPct, statusText, indeterminate) {
  const wrap = $("#upload-status");
  wrap.hidden = false;
  const badge = $("#upload-status-badge");
  badge.textContent = badgeText;
  badge.className = "status-badge " + badgeCls;
  $("#upload-status-text").textContent = statusText || "";
  const bar = $("#upload-progress-bar");
  bar.classList.toggle("indeterminate", !!indeterminate);
  if (!indeterminate) bar.style.width = (progressPct || 0) + "%";
}

function showUploadError(msg) {
  const el = $("#upload-error");
  el.hidden = !msg;
  el.textContent = msg || "";
}

function startStatusPolling(docId) {
  clearInterval(pollTimer);
  let attempts = 0;
  pollTimer = setInterval(async () => {
    attempts += 1;
    if (attempts > POLL_MAX_ATTEMPTS) {
      clearInterval(pollTimer);
      setUploadStatus("超时", "status-review", 100, "状态查询超时，请在文档管理中手动刷新", false);
      return;
    }
    const detail = await refreshOneDocument(docId);
    if (!detail) return; // 网络抖动，继续轮询
    const status = String(detail.status || "").toLowerCase();
    if (TERMINAL_STATUSES.includes(status)) {
      clearInterval(pollTimer);
      if (status === "published") {
        setUploadStatus("已发布", "status-published", 100, "解析与向量化完成，可在智能问答中引用该文档", false);
        toast("文档已发布：" + detail.title, "success");
      } else if (status === "needs_review") {
        setUploadStatus("待复核", "status-review", 100, "解析完成但需人工复核", false);
      } else {
        setUploadStatus("失败", "status-failed", 100, detail.parse_error || "解析失败，请检查文件后重试", false);
        showUploadError(detail.parse_error || "解析失败");
      }
    } else {
      const info = statusInfo(status);
      setUploadStatus(info.label, info.cls, 60, "后台处理中：" + info.label + "…", true);
    }
  }, POLL_INTERVAL_MS);
}

function uploadDocument(formData) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", API_BASE + "/documents/upload");
    xhr.setRequestHeader("Authorization", getAuthHeaders().Authorization);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable) {
        const pct = Math.round((e.loaded / e.total) * 100);
        setUploadStatus("上传中", "status-parsing", pct, `上传进度 ${pct}%`, false);
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText));
        } catch (e) {
          reject(new Error("响应解析失败"));
        }
      } else {
        if (xhr.status === 401) {
          handleAuthError({ status: 401 });
          reject(new Error("登录已过期，请重新登录"));
          return;
        }
        let detail = "";
        try {
          const data = JSON.parse(xhr.responseText);
          detail = data.detail || data.message || "";
        } catch (e) { /* ignore */ }
        reject(new Error("HTTP " + xhr.status + (detail ? "：" + detail : "")));
      }
    };
    xhr.onerror = () => reject(new Error("网络错误，上传失败"));
    xhr.send(formData);
  });
}

function bindUploadForm() {
  const form = $("#upload-form");
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    showUploadError("");

    const title = $("#f-title").value.trim();
    const standardNo = $("#f-standard-no").value.trim();
    const version = $("#f-version").value.trim();
    const publishDate = $("#f-publish-date").value;
    const fileInput = $("#f-file");
    const file = fileInput.files[0];

    if (!title) { toast("请填写标准名称", "error"); $("#f-title").focus(); return; }
    if (!standardNo) { toast("请填写标准号", "error"); $("#f-standard-no").focus(); return; }
    if (!file) { toast("请选择 PDF 文件", "error"); fileInput.focus(); return; }
    if (!/\.pdf$/i.test(file.name) && file.type !== "application/pdf") {
      toast("仅支持 PDF 格式文件", "error");
      return;
    }

    const fd = new FormData();
    fd.append("file", file);
    fd.append("title", title);
    fd.append("standard_no", standardNo);
    fd.append("version", version);
    fd.append("publish_date", publishDate);
    const domainSel = $("#f-domain");
    const catSel = $("#f-category");
    fd.append("doc_domain", domainSel ? domainSel.value : "iso");
    fd.append("category", catSel ? catSel.value : "");

    const btn = $("#upload-btn");
    btn.disabled = true;
    setUploadStatus("上传中", "status-parsing", 0, "正在上传文件…", false);

    try {
      const result = await uploadDocument(fd);
      const docId = result.id;
      setUploadStatus("已接收", "status-parsing", 100, "上传成功，等待后台解析…", true);
      toast("上传成功，正在解析", "success");
      form.reset();
      await loadDocuments();
      if (docId) startStatusPolling(docId);
    } catch (err) {
      setUploadStatus("失败", "status-failed", 100, "上传失败", false);
      showUploadError(err.message);
      toast("上传失败：" + err.message, "error");
    } finally {
      btn.disabled = false;
    }
  });
}

/* ---------------- 智能问答 ---------------- */

function scrollChatToBottom() {
  const box = $("#chat-messages");
  box.scrollTop = box.scrollHeight;
}

function hideWelcome() {
  const w = $("#chat-welcome");
  if (w) w.hidden = true;
}

function appendMessage(role, html, opts) {
  hideWelcome();
  const box = $("#chat-messages");
  const wrap = document.createElement("div");
  wrap.className = "msg " + role;
  const roleLabel = role === "user" ? "我" : "助手";
  wrap.innerHTML = `
    <span class="msg-role">${roleLabel}</span>
    <div class="msg-bubble">${html}</div>`;
  if (opts && opts.after) wrap.querySelector(".msg-bubble").insertAdjacentHTML("beforeend", opts.after);
  box.appendChild(wrap);
  scrollChatToBottom();
  return wrap;
}

function citationsHtml(citations) {
  if (!Array.isArray(citations) || citations.length === 0) return "";
  const cards = citations
    .map((c) => {
      const stdLine = [c.standard_no, c.version].filter(Boolean).join(" ");
      const clauseBits = [];
      if (c.clause_no) clauseBits.push(esc(c.clause_no));
      if (c.section) clauseBits.push(esc(c.section));
      const page = c.page_no !== null && c.page_no !== undefined ? `第 ${esc(c.page_no)} 页` : "";
      const score =
        typeof c.score === "number" ? `相关度 ${c.score.toFixed(2)}` : "";
      return `
        <div class="citation-card">
          <div class="citation-head">
            <span class="citation-doc">${esc(c.document_title || "未知文档")}</span>
            <span class="citation-standard">${esc(stdLine)}</span>
            ${clauseBits.length ? `<span class="citation-clause">${clauseBits.join(" · ")}</span>` : ""}
            ${page ? `<span class="citation-page">${page}</span>` : ""}
            <button class="btn btn-outline btn-sm cite-jump" data-cite-preview="${c.document_id}" data-cite-page="${c.page_no ?? ""}">原文</button>
          </div>
          <div class="citation-content">${esc(c.content || "")}</div>
          ${score ? `<div class="citation-score">${score}</div>` : ""}
        </div>`;
    })
    .join("");

  return `
    <div class="citations">
      <div class="citations-title">引用来源（${citations.length}）</div>
      ${cards}
    </div>`;
}

function renderQueryResult(msgEl, resp) {
  const bubble = msgEl.querySelector(".msg-bubble");
  bubble.innerHTML = `<div class="markdown-body">${renderMarkdown(
    resp.answer || "（无回答内容）"
  )}</div>`;

  let extra = "";
  if (resp.is_low_confidence) {
    extra += `<div class="low-confidence-note">仅供参考，请以原文为准</div>`;
  }
  if (typeof resp.confidence === "number") {
    extra += `<div class="confidence-line">置信度 ${(resp.confidence * 100).toFixed(0)}%</div>`;
  }
  extra += citationsHtml(resp.citations);
  if (Array.isArray(resp.unverified_citations) && resp.unverified_citations.length) {
    extra += `<div class="unverified-note">⚠ 以下来源标注未能在检索到的条款中核验，请谨慎参考：${resp.unverified_citations
      .map(esc)
      .join("；")}</div>`;
  }
  extra += `<div class="badcase-line"><button class="btn btn-ghost btn-sm" data-badcase="1" type="button">⚠ 报告回答有误</button></div>`;
  bubble.insertAdjacentHTML("beforeend", extra);
  hydrateImages(bubble);
  scrollChatToBottom();
}

function appendLoadingMessage() {
  hideWelcome();
  const box = $("#chat-messages");
  const wrap = document.createElement("div");
  wrap.className = "msg assistant";
  wrap.id = "loading-msg";
  wrap.innerHTML = `
    <span class="msg-role">助手</span>
    <div class="msg-bubble">
      <span class="typing-dots"><span></span><span></span><span></span></span>
    </div>`;
  box.appendChild(wrap);
  scrollChatToBottom();
  return wrap;
}

async function sendQuestion(question) {
  if (isQuerying) return;
  if (!question) return;
  isQuerying = true;
  $("#send-btn").disabled = true;

  appendMessage("user", esc(question));
  const loadingEl = appendLoadingMessage();

  try {
    const body = {
      question: question,
      conversation_id: currentConversationId,
      user_id: getUserId(),
      top_k: 5,
      ...collectSearchFilters(),
    };
    const resp = await apiFetch("/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });

    loadingEl.remove();
    const msgEl = appendMessage("assistant", "");
    renderQueryResult(msgEl, resp);

    if (resp.conversation_id) {
      const isNew = resp.conversation_id !== currentConversationId;
      currentConversationId = resp.conversation_id;
      upsertSession(currentConversationId, isNew ? question.slice(0, 30) : undefined);
      renderSessions();
    }
  } catch (err) {
    loadingEl.remove();
    appendMessage("assistant", `<span style="color:var(--status-failed)">请求失败：${esc(err.message)}</span>`);
    toast("问答请求失败：" + err.message, "error");
  } finally {
    isQuerying = false;
    $("#send-btn").disabled = false;
    $("#chat-input").focus();
  }
}

/* ---------------- 高级检索条件 ---------------- */

function collectSearchFilters() {
  const val = (id) => {
    const el = $(id);
    return el ? el.value.trim() : "";
  };
  const filters = {};
  const standard = val("#filter-standard");
  const clause = val("#filter-clause");
  const range = val("#filter-chapter-range");
  const from = val("#filter-publish-from");
  const to = val("#filter-publish-to");
  const currentOnly = $("#filter-current-only");
  if (standard) filters.standard_filter = standard;
  if (clause) filters.clause_no = clause;
  if (range) filters.chapter_range = range;
  if (from) filters.publish_from = from;
  if (to) filters.publish_to = to;
  filters.current_only = !!(currentOnly && currentOnly.checked);
  return filters;
}

function bindSearchFilters() {
  const toggle = $("#filter-toggle-btn");
  const panel = $("#search-filters");
  if (!toggle || !panel) return;
  toggle.addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    toggle.classList.toggle("active", !panel.hidden);
  });
  $("#filter-reset-btn").addEventListener("click", () => {
    panel.querySelectorAll("input").forEach((el) => {
      if (el.type === "checkbox") el.checked = false;
      else el.value = "";
    });
    toast("检索条件已重置", "success");
  });
}

async function loadConversationMessages(conversationId) {
  const box = $("#chat-messages");
  box.innerHTML = "";
  try {
    const data = await apiFetch("/conversations/" + conversationId + "/messages");
    const messages = Array.isArray(data) ? data : data.messages || [];
    if (messages.length === 0) {
      box.innerHTML = "";
      resetWelcome();
      return;
    }
    messages.forEach((m) => {
      const role = m.role === "user" ? "user" : "assistant";
      const msgEl = appendMessage(role, "");
      const bubble = msgEl.querySelector(".msg-bubble");
      if (role === "assistant") {
        bubble.innerHTML = `<div class="markdown-body">${renderMarkdown(m.content || "")}</div>`;
      } else {
        bubble.textContent = m.content || "";
      }
      if (role === "assistant" && Array.isArray(m.citations) && m.citations.length) {
        bubble.insertAdjacentHTML("beforeend", citationsHtml(m.citations));
      }
      hydrateImages(bubble);
    });
    scrollChatToBottom();
  } catch (err) {
    box.innerHTML = "";
    resetWelcome();
    toast("会话历史加载失败：" + err.message, "error");
  }
}

function resetWelcome() {
  const box = $("#chat-messages");
  if (!box.querySelector("#chat-welcome")) {
    box.innerHTML = "";
    const w = document.createElement("div");
    w.className = "chat-welcome";
    w.id = "chat-welcome";
    w.innerHTML = `
      <div class="welcome-mark">ISO</div>
      <h3>标准智能问答</h3>
      <p>基于已入库的 ISO 标准条款回答问题，所有答案附带原文引用，可溯源核验。</p>
      <div class="welcome-examples">
        <button class="example-chip" data-q="ISO 9001 对文件化信息有哪些要求？">ISO 9001 对文件化信息有哪些要求？</button>
        <button class="example-chip" data-q="内审和管理评审的周期分别是多久？">内审和管理评审的周期分别是多久？</button>
      </div>`;
  } else {
    $("#chat-welcome").hidden = false;
  }
}

function startNewConversation() {
  currentConversationId = null;
  $("#chat-messages").innerHTML = "";
  resetWelcome();
  renderSessions();
  $("#chat-input").focus();
}

function switchConversation(id) {
  currentConversationId = id;
  renderSessions();
  loadConversationMessages(id);
}

function bindChat() {
  const form = $("#chat-form");
  const input = $("#chat-input");

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    const q = input.value.trim();
    if (!q) return;
    input.value = "";
    input.style.height = "auto";
    sendQuestion(q);
  });

  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      form.requestSubmit();
    }
  });

  input.addEventListener("input", () => {
    input.style.height = "auto";
    input.style.height = Math.min(input.scrollHeight, 140) + "px";
  });

  $("#new-conversation-btn").addEventListener("click", startNewConversation);

  // 示例问题 / 会话列表的事件委托
  document.addEventListener("click", (e) => {
    const chip = e.target.closest(".example-chip");
    if (chip && chip.dataset.q) {
      sendQuestion(chip.dataset.q);
      return;
    }
    const delConv = e.target.closest("[data-del-conv]");
    if (delConv) {
      e.stopPropagation();
      removeSession(Number(delConv.dataset.delConv));
      return;
    }
    const sessItem = e.target.closest(".session-item");
    if (sessItem && sessItem.dataset.convId) {
      switchConversation(Number(sessItem.dataset.convId));
    }
  });
}

/* ---------------- 侧边栏（文档）事件 ---------------- */

function bindSidebarDocs() {
  $("#sidebar-doc-list").addEventListener("click", (e) => {
    const preview = e.target.closest("[data-preview-doc]");
    if (preview) {
      e.stopPropagation();
      openDocPreview(Number(preview.dataset.previewDoc));
      return;
    }
    const del = e.target.closest("[data-del-doc]");
    if (del) {
      e.stopPropagation();
      deleteDocument(Number(del.dataset.delDoc));
      return;
    }
    const item = e.target.closest(".doc-list-item");
    if (item && item.dataset.docId) {
      selectDocument(Number(item.dataset.docId));
    }
  });

  $("#sidebar-refresh-btn").addEventListener("click", loadDocuments);
}

/* ---------------- 文档表格事件 ---------------- */

function bindDocTable() {
  $("#doc-table-body").addEventListener("click", (e) => {
    const approve = e.target.closest("[data-approve-doc]");
    if (approve) {
      setReviewState(Number(approve.dataset.approveDoc), "approve");
      return;
    }
    const reject = e.target.closest("[data-reject-doc]");
    if (reject) {
      setReviewState(Number(reject.dataset.rejectDoc), "reject");
      return;
    }
    const check = e.target.closest("[data-check-doc]");
    if (check) {
      runQualityCheck(Number(check.dataset.checkDoc));
      return;
    }
    const obsolete = e.target.closest("[data-obsolete-doc]");
    if (obsolete) {
      setDocumentVersionState(Number(obsolete.dataset.obsoleteDoc), "obsolete");
      return;
    }
    const restore = e.target.closest("[data-restore-doc]");
    if (restore) {
      setDocumentVersionState(Number(restore.dataset.restoreDoc), "restore");
      return;
    }
    const detail = e.target.closest("[data-doc-detail]");
    if (detail) {
      openDocModal(documents.find((d) => d.id === Number(detail.dataset.docDetail)));
      return;
    }
    const preview = e.target.closest("[data-preview-doc]");
    if (preview) {
      openDocPreview(Number(preview.dataset.previewDoc));
      return;
    }
    const refresh = e.target.closest("[data-refresh-doc]");
    if (refresh) {
      refreshOneDocument(Number(refresh.dataset.refreshDoc));
      return;
    }
    const del = e.target.closest("[data-del-doc]");
    if (del) {
      deleteDocument(Number(del.dataset.delDoc));
      return;
    }
    const row = e.target.closest("tr[data-doc-id]");
    if (row) {
      selectedDocId = Number(row.dataset.docId);
      renderSidebarDocs();
      renderDocTable();
    }
  });

  $("#table-refresh-btn").addEventListener("click", loadDocuments);
}

/* ---------------- Tab / 移动端侧边栏 ---------------- */

function openSidebar() {
  $("#sidebar").classList.add("open");
  $("#sidebar-backdrop").classList.add("show");
}

function closeSidebar() {
  $("#sidebar").classList.remove("open");
  $("#sidebar-backdrop").classList.remove("show");
}

function bindTabs() {
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => switchTab(tab.dataset.tab));
  });
  $("#menu-toggle").addEventListener("click", openSidebar);
  $("#sidebar-backdrop").addEventListener("click", closeSidebar);
}

/* ---------------- 健康检查 ---------------- */

async function checkHealth() {
  const dot = $("#health-dot");
  const text = $("#health-text");
  try {
    await apiFetch("/health");
    dot.className = "health-dot ok";
    text.textContent = "服务正常";
  } catch (e) {
    dot.className = "health-dot err";
    text.textContent = "服务不可用";
  }
}

/* ---------------- 初始化 ---------------- */

function init() {
  if (!ensureLoggedIn()) return;
  bindTabs();
  bindUploadForm();
  bindChat();
bindSidebarDocs();
bindDocTable();
bindPreview();
bindCards();
bindSearchFilters();
  bindCitations();
  loadAppSettings();
  const chatBox = $("#chat-messages");
  if (chatBox) {
    chatBox.addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-badcase]");
      if (!btn || btn.disabled) return;
      const msgEl = btn.closest(".msg");
      const answer = ((msgEl.querySelector(".markdown-body") || {}).innerText || "").slice(0, 4000);
      const prev = msgEl.previousElementSibling;
      const question = prev && prev.classList.contains("user") ? ((prev.querySelector(".msg-bubble") || {}).innerText || "").slice(0, 2000) : "";
      const choice = prompt("错误类型（输入序号后回车）：\n1 未找到答案 2 答非所问 3 引用错误 4 内容错误 5 其他", "5");
      if (choice === null) return;
      const map = { "1": "no_answer", "2": "misleading", "3": "citation", "4": "content", "5": "other" };
      const note = prompt("补充说明（可空）：", "");
      if (note === null) return;
      try {
        await apiFetch("/bad-cases", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question: question || "（未识别）", answer: answer, reason: map[choice] || "other", note: note, conversation_id: currentConversationId }),
        });
        toast("已记录反馈，感谢！", "success");
        btn.disabled = true;
        btn.textContent = "已反馈";
      } catch (err) {
        toast("提交失败：" + err.message, "error");
      }
    });
  }
  const meBtn = $("#me-btn");
  if (meBtn) {
    meBtn.addEventListener("click", openMeModal);
    meBtn.hidden = false;
  }
  const meClose = $("#me-modal-close");
  if (meClose) meClose.addEventListener("click", () => ($("#me-modal").hidden = true));
  const meSave = $("#me-save-pwd");
  if (meSave) meSave.addEventListener("click", changeMyPassword);
  const meConv = $("#me-conversations");
  if (meConv) meConv.addEventListener("click", (e) => { const row = e.target.closest("[data-me-conv]"); if (row) { $("#me-modal").hidden = true; switchConversation(Number(row.dataset.meConv)); } });
  const docClose = $("#doc-modal-close");
  if (docClose) docClose.addEventListener("click", () => ($("#doc-modal").hidden = true));
  const docPrev = $("#doc-modal-preview");
  if (docPrev) docPrev.addEventListener("click", () => { $("#doc-modal").hidden = true; openDocPreview(Number(docPrev.dataset.previewDoc)); });
  const docBody = $("#doc-modal-body");
  if (docBody) docBody.addEventListener("click", (e) => { const row = e.target.closest("[data-family-preview]"); if (row) { $("#doc-modal").hidden = true; openDocPreview(Number(row.dataset.familyPreview)); } });
  const cmpBtn = $("#cmp-run-btn");
  if (cmpBtn) cmpBtn.addEventListener("click", runCompare);
  const logoutBtn = $("#logout-btn");
  if (logoutBtn) logoutBtn.addEventListener("click", logout);
  renderSessions();
  loadDocuments();
  checkHealth();
  setInterval(checkHealth, 30000);
}

document.addEventListener("DOMContentLoaded", init);
