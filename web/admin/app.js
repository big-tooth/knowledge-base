/* ============================================================
   通用知识库 — 管理员后台逻辑（原生 JS，无框架）
   API 基础地址：/api（相对路径）
   ============================================================ */
"use strict";

const API_BASE = "/api";

/* ---------------- 认证 Token 管理 ---------------- */

function getAuthHeaders() {
  return { Authorization: "Bearer " + localStorage.getItem("auth_token") };
}

function clearAuth() {
  localStorage.removeItem("auth_token");
  localStorage.removeItem("user_role");
  localStorage.removeItem("username");
}

function handleAuthError(resp) {
  if (resp && resp.status === 401) {
    clearAuth();
    location.href = "../login.html";
    return true;
  }
  return false;
}

function logout() {
  localStorage.clear();
  location.href = "../login.html";
}

function ensureAdmin() {
  if (!localStorage.getItem("auth_token")) {
    location.href = "../login.html";
    return false;
  }
  if (localStorage.getItem("user_role") !== "admin") {
    location.href = "../index.html";
    return false;
  }
  const nameEl = document.getElementById("admin-username");
  if (nameEl) nameEl.textContent = localStorage.getItem("username") || "admin";
  return true;
}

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
      detail = data.detail || data.message || "";
      if (Array.isArray(detail)) {
        detail = detail
          .map((d) => (d && d.msg ? d.msg : JSON.stringify(d)))
          .join("；");
      } else if (detail && typeof detail !== "string") {
        detail = JSON.stringify(detail);
      }
    } catch (e) {
      detail = resp.statusText;
    }
    throw new Error("HTTP " + resp.status + (detail ? "：" + detail : ""));
  }
  if (resp.status === 204) return null;
  try {
    return await resp.json();
  } catch (e) {
    return null;
  }
}

/* ---------------- 状态定义 ---------------- */

const CATEGORY_ORDER = ["LLM", "Embedding", "Parser", "Retrieval"];
const TESTABLE_PROVIDERS = { llm: "LLM", embedding: "Embedding", mineru: "MinerU", rerank: "Rerank", oa: "泛微OA", dingtalk: "钉钉" };
let configItems = [];

/* ---------------- 运营看板 ---------------- */

async function loadDashboard() {
  try {
    renderDashboard(await apiFetch("/admin/dashboard"));
  } catch (err) {
    toast("看板加载失败：" + err.message, "error");
  }
}

function renderDashboard(d) {
  const st = (d.documents || {}).status || {};
  const q = d.questions || {};
  const p = d.pending || {};
  const u = d.users || {};
  const cards = [
    ["文档总数", (d.documents || {}).total ?? 0],
    ["已发布", st.published ?? 0],
    ["近 7 日上传", (d.documents || {}).uploads_7d ?? 0],
    ["问答总数", q.total ?? 0],
    ["近 7 日问答", q.last_7d ?? 0],
    ["24 小时问答", q.last_24h ?? 0],
    ["无答案率", Math.round((q.no_answer_rate ?? 0) * 100) + "%"],
    ["待审核文档", p.review_pending ?? 0],
    ["复核到期", p.review_due ?? 0],
    ["卡片草稿", p.cards_draft ?? 0],
    ["活跃用户(7日)", u.active_7d ?? 0],
    ["Bad Case 待处理", (d.bad_cases || {}).open ?? 0],
    ["用户总数", u.total ?? 0],
  ];
  $("#stat-grid").innerHTML = cards
    .map((c) => '<div class="stat-card"><div class="stat-value">' + esc(String(c[1])) + '</div><div class="stat-label">' + esc(c[0]) + '</div></div>')
    .join("");
  const tops = d.top_questions || [];
  const maxCount = tops.length ? tops[0].count : 1;
  $("#dash-top-questions").innerHTML =
    tops.length
      ? tops
          .map((t) => '<div class="dept-item" style="cursor:default"><span class="dept-name" title="' + esc(t.q) + '">' + esc(t.q) + '</span><span class="dept-count">×' + t.count + '</span><div class="q-count-bar" style="width:' + Math.max(8, Math.round((t.count / maxCount) * 100)) + '%"></div></div>')
          .join("")
      : '<div class="empty-hint">暂无提问记录</div>';
  const recents = d.recent_questions || [];
  $("#dash-recent").innerHTML =
    recents.length
      ? recents.map((s, i) => '<div class="dept-item" style="cursor:default"><span class="dept-name">' + (i + 1) + '. ' + esc(s) + '</span></div>').join("")
      : '<div class="empty-hint">暂无提问记录</div>';
}

/* ---------------- Bad Case 台账 ---------------- */

const BAD_CASE_STATUS = { open: "待处理", analyzed: "已分析", resolved: "已解决", dismissed: "已忽略" };
const BAD_CASE_REASON = { no_answer: "未找到", misleading: "答非所问", citation: "引用错误", content: "内容错误", other: "其他" };

async function loadBadCases() {
  const filter = $("#badcase-filter").value;
  try {
    renderBadCases(await apiFetch("/admin/bad-cases?status=" + encodeURIComponent(filter)));
  } catch (err) {
    toast("台账加载失败：" + err.message, "error");
  }
}

function renderBadCases(rows) {
  const tbody = $("#badcase-table-body");
  $("#badcase-empty").hidden = rows.length > 0;
  tbody.innerHTML = rows
    .map((c) => {
      const cls = c.status === "open" ? "status-review" : c.status === "resolved" ? "status-published" : c.status === "dismissed" ? "status-failed" : "";
      return '<tr>' +
        '<td>' + esc((String(c.created_at || "").replace("T", " ").slice(0, 16))) + '</td>' +
        '<td title="' + esc(c.answer || "") + '">' + esc((c.question || "").slice(0, 40)) + '</td>' +
        '<td>' + esc(BAD_CASE_REASON[c.reason] || c.reason || "—") + '</td>' +
        '<td><span class="status-badge ' + cls + '">' + esc(BAD_CASE_STATUS[c.status] || c.status) + '</span></td>' +
        '<td>' + esc((c.note || "—").slice(0, 40)) + '</td>' +
        '<td class="col-actions"><span class="row-actions">' +
          '<button class="btn btn-outline btn-sm" data-bc-note="' + c.id + '">根因备注</button>' +
          '<button class="btn btn-outline btn-sm" data-bc-status="' + c.id + '" data-bc-next="analyzed">分析</button>' +
          '<button class="btn btn-outline btn-sm" data-bc-status="' + c.id + '" data-bc-next="resolved">解决</button>' +
          '<button class="btn btn-danger-ghost btn-sm" data-bc-status="' + c.id + '" data-bc-next="dismissed">忽略</button>' +
        '</span></td></tr>';
    })
    .join("");
}

async function updateBadCase(id, body) {
  try {
    await apiFetch("/admin/bad-cases/" + id, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    toast("已更新", "success");
    await loadBadCases();
  } catch (err) {
    toast("更新失败：" + err.message, "error");
  }
}

function bindBadCases() {
  $("#badcase-refresh-btn").addEventListener("click", loadBadCases);
  $("#badcase-filter").addEventListener("change", loadBadCases);
  $("#badcase-table-body").addEventListener("click", (e) => {
    const noteBtn = e.target.closest("[data-bc-note]");
    if (noteBtn) {
      const note = prompt("根因分析 / 迭代备注：", "");
      if (note !== null) updateBadCase(Number(noteBtn.dataset.bcNote), { note: note });
      return;
    }
    const stBtn = e.target.closest("[data-bc-status]");
    if (stBtn) updateBadCase(Number(stBtn.dataset.bcStatus), { status: stBtn.dataset.bcNext });
  });
}

function bindDashboard() {
  $("#dashboard-refresh-btn").addEventListener("click", () => { loadDashboard(); loadBadCases(); });
  bindBadCases();
  loadBadCases();
}

/* ---------------- Tab 切换 ---------------- */

function switchPanel(name) {
  document.querySelectorAll(".admin-nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.panel === name);
  });
  document.querySelectorAll(".admin-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === "panel-" + name);
  });
  if (name === "dashboard") loadDashboard();
}

function bindNav() {
  document.querySelectorAll(".admin-nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchPanel(btn.dataset.panel));
  });
}

/* ---------------- 系统配置 ---------------- */

function renderConfigRow(item) {
  const secret = !!item.is_secret;
  const input = secret
    ? `<input type="password" data-config-input="${esc(item.key)}" data-secret="1"
         value="" placeholder="输入新值以修改" autocomplete="new-password">`
    : `<input type="text" data-config-input="${esc(item.key)}" data-secret="0"
         value="${esc(item.value)}" placeholder="—">`;
  const hint = secret ? `<div class="secret-hint">当前值 ****</div>` : "";
  return `
    <div class="config-row" data-config-key="${esc(item.key)}">
      <div class="config-meta">
        <div class="config-label">${esc(item.key)}</div>
        ${item.description ? `<div class="config-desc">${esc(item.description)}</div>` : ""}
      </div>
      <div class="config-control">${input}${hint}</div>
    </div>`;
}

function renderConfig() {
  const wrap = $("#config-groups");
  const empty = $("#config-empty");
  if (!configItems.length) {
    wrap.innerHTML = "";
    empty.hidden = false;
    return;
  }
  empty.hidden = true;

  const groups = new Map();
  configItems.forEach((item) => {
    const cat = item.category || "其他";
    if (!groups.has(cat)) groups.set(cat, []);
    groups.get(cat).push(item);
  });

  const cats = Array.from(groups.keys()).sort((a, b) => {
    const ia = CATEGORY_ORDER.indexOf(a);
    const ib = CATEGORY_ORDER.indexOf(b);
    return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
  });

  wrap.innerHTML = cats
    .map(
      (cat) => {
        const provider = (cat || "").toLowerCase();
        const testable = !!TESTABLE_PROVIDERS[provider];
        return `
      <div class="config-group" data-config-group="${esc(cat)}">
        <div class="config-group-head">
          <h3>${esc(cat)}</h3>
          <span class="config-group-count">${groups.get(cat).length} 项</span>
          <div class="config-group-actions">
            ${
              testable
                ? `<button class="btn btn-outline btn-sm" type="button" data-test-provider="${esc(provider)}">测试连接</button>`
                : ""
            }
            <button class="btn btn-primary btn-sm" type="button" data-save-group="${esc(cat)}">保存</button>
          </div>
        </div>
        ${testable ? `<div class="test-result" id="test-result-${esc(provider)}" hidden></div>` : ""}
        ${groups.get(cat).map(renderConfigRow).join("")}
      </div>`;
      }
    )
    .join("");
}

async function loadConfig() {
  const empty = $("#config-empty");
  empty.hidden = false;
  empty.textContent = "加载中…";
  try {
    const data = await apiFetch("/admin/config");
    configItems = Array.isArray(data) ? data : [];
    renderConfig();
  } catch (err) {
    configItems = [];
    renderConfig();
    $("#config-empty").textContent = "配置加载失败：" + err.message;
    toast("配置加载失败：" + err.message, "error");
  }
}

async function saveConfigGroup(cat) {
  const items = collectGroupValues(cat);
  if (!Object.keys(items).length) {
    toast("该区块没有可保存的配置项", "error");
    return;
  }
  const btn = Array.from(document.querySelectorAll("[data-save-group]")).find(
    (b) => b.dataset.saveGroup === cat
  );
  const count = Object.keys(items).length;
  btn.disabled = true;
  try {
    await apiFetch("/admin/config", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ items: items }),
    });
    toast("已保存 " + cat + " 区块（" + count + " 项）", "success");
    await loadConfig();
  } catch (err) {
    toast("保存失败：" + err.message, "error");
  } finally {
    btn.disabled = false;
  }
}

function bindConfig() {
  $("#config-groups").addEventListener("click", (e) => {
    const saveBtn = e.target.closest("[data-save-group]");
    if (saveBtn) saveConfigGroup(saveBtn.dataset.saveGroup);
    const testBtn = e.target.closest("[data-test-provider]");
    if (testBtn) runConnectionTest(testBtn.dataset.testProvider);
  });
}

/* ---------------- 模型连接测试 ---------------- */

function collectGroupValues(provider) {
  const group = Array.from(document.querySelectorAll(".config-group")).find(
    (el) => (el.dataset.configGroup || "").toLowerCase() === provider
  );
  if (!group) return {};
  const values = {};
  group.querySelectorAll("[data-config-input]").forEach((input) => {
    const key = input.dataset.configInput;
    if (input.dataset.secret === "1") {
      // 密钥留空表示沿用已保存值
      if (input.value) values[key] = input.value;
    } else {
      values[key] = input.value;
    }
  });
  return values;
}

async function runConnectionTest(provider) {
  const btn = Array.from(document.querySelectorAll("[data-test-provider]")).find(
    (b) => b.dataset.testProvider === provider
  );
  const resultEl = document.getElementById("test-result-" + provider);
  const values = collectGroupValues(provider);
  if (btn) btn.disabled = true;
  if (resultEl) {
    resultEl.hidden = false;
    resultEl.className = "test-result testing";
    resultEl.textContent = "测试中…";
  }
  try {
    const data = await apiFetch("/admin/config/test-connection", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider: provider, values: values }),
    });
    const ok = !!(data && data.success);
    const msg = (data && data.message) || (ok ? "连接成功" : "连接失败");
    if (resultEl) {
      resultEl.className = "test-result " + (ok ? "ok" : "fail");
      resultEl.textContent = (ok ? "✓ " : "✗ ") + msg;
    }
    toast(msg, ok ? "success" : "error");
  } catch (err) {
    if (resultEl) {
      resultEl.className = "test-result fail";
      resultEl.textContent = "✗ 测试失败：" + err.message;
    }
    toast("连接测试失败：" + err.message, "error");
  } finally {
    if (btn) btn.disabled = false;
  }
}

/* ---------------- 用户管理 ---------------- */

function formatTime(value) {
  if (!value) return "—";
  return String(value).replace("T", " ").slice(0, 16);
}

let USERS = [];

function renderUsers(users) {
  const tbody = $("#user-table-body");
  const empty = $("#user-empty");
  users = users.filter((u) => {
    if (SELECTED_DEPT === null) return true;
    if (SELECTED_DEPT === "none") return !u.department_id;
    return u.department_id === SELECTED_DEPT;
  });
  empty.hidden = users.length > 0;
  tbody.innerHTML = users
    .map((u) => {
      const isAdmin = u.role === "admin";
      const active = !!u.is_active;
      return `
      <tr>
        <td><span class="cell-title">${esc(u.username)}</span></td>
        <td>${esc(u.display_name || "—")}</td>
        <td>${esc(u.employee_no || "—")}</td>
        <td>${esc(deptName(u.department_id) || u.department || "—")}</td>
        <td>${esc(u.position || "—")}</td>
        <td><span class="role-badge ${isAdmin ? "admin" : "user"}">${isAdmin ? "管理员" : "普通用户"}</span></td>
        <td><span class="status-badge ${active ? "status-published" : "status-failed"}">${active ? "启用" : "停用"}</span></td>
        <td>${esc(formatTime(u.created_at))}</td>
        <td>${esc(formatTime(u.last_login))}</td>
        <td class="col-actions"><span class="row-actions">
          <button class="btn btn-outline btn-sm" data-user-edit="${u.id}">编辑</button>
          <button class="btn btn-outline btn-sm" data-user-reset="${u.id}">重置密码</button>
          <button class="btn btn-outline btn-sm" data-user-toggle="${u.id}">${u.is_active ? "停用" : "启用"}</button>
        </span></td>
      </tr>`;
    })
    .join("");
}

async function loadUsers() {
  const tbody = $("#user-table-body");
  $("#user-empty").hidden = true;
  tbody.innerHTML = `<tr><td colspan="6" class="table-loading">加载中…</td></tr>`;
  try {
    const data = await apiFetch("/admin/users");
    USERS = Array.isArray(data) ? data : [];
    renderUsers(USERS);
  } catch (err) {
    tbody.innerHTML = "";
    $("#user-empty").hidden = false;
    $("#user-empty").textContent = "用户列表加载失败：" + err.message;
    toast("用户列表加载失败：" + err.message, "error");
  }
}

function bindUsers() {
  $("#user-refresh-btn").addEventListener("click", loadUsers);
}


/* ---------------- 部门管理 ---------------- */

let DEPARTMENTS = [];
let DEPT_EDIT_ID = null;
let USER_EDIT_ID = null;

function deptName(id) {
  const d = DEPARTMENTS.find((x) => x.id === id);
  return d ? d.name : "";
}

function fillDeptSelect(sel, selected) {
  if (!sel) return;
  sel.innerHTML = '<option value="">未分配</option>' + DEPARTMENTS
    .map((d) => '<option value="' + d.id + '"' + (String(selected || "") === String(d.id) ? " selected" : "") + '>' + esc(d.name) + '</option>')
    .join("");
}

async function loadDepartments() {
  try {
    DEPARTMENTS = (await apiFetch("/admin/departments")) || [];
  } catch (e) { DEPARTMENTS = []; }
  renderDeptList();
}

let SELECTED_DEPT = null;
let DEPT_COLLAPSED = null; // null=首次渲染时初始化（默认折叠深度≥1）

function renderDeptList() {
  const box = $("#dept-list");
  const empty = $("#dept-empty");
  if (!box) return;
  empty.hidden = DEPARTMENTS.length > 0;
  // 树序：DFS 展开，子部门紧跟父部门
  const byParent = new Map();
  for (const d of DEPARTMENTS) {
    const key = d.parent_id || 0;
    if (!byParent.has(key)) byParent.set(key, []);
    byParent.get(key).push(d);
  }
  for (const list of byParent.values()) {
    list.sort((a, b) => (a.sort_order - b.sort_order) || (a.id - b.id));
  }
  const ordered = [];
  const depthMap = new Map();
  const walk = (parentKey, depth) => {
    for (const d of byParent.get(parentKey) || []) {
      ordered.push(d);
      depthMap.set(d.id, depth);
      walk(d.id, depth + 1);
    }
  };
  walk(0, 0);
  for (const d of DEPARTMENTS) {
    if (!depthMap.has(d.id)) {
      ordered.push(d);
      depthMap.set(d.id, 0);
    }
  }
  const depth = (d) => depthMap.get(d.id) || 0;
  const hasChildren = (id) => byParent.has(id);
  if (DEPT_COLLAPSED === null) {
    DEPT_COLLAPSED = new Set();
    for (const d of ordered) {
      if (hasChildren(d.id) && (depthMap.get(d.id) || 0) >= 1) DEPT_COLLAPSED.add(d.id);
    }
  }
  const visible = ordered.filter((d) => {
    let cur = d;
    while (cur && cur.parent_id) {
      if (DEPT_COLLAPSED.has(cur.parent_id)) return false;
      cur = DEPARTMENTS.find((x) => x.id === cur.parent_id);
    }
    return true;
  });
  const total = USERS.length;
  const noneCount = USERS.filter((u) => !u.department_id).length;
  const rows = [];
  rows.push(
    '<div class="dept-item' + (SELECTED_DEPT === null ? " selected" : "") + '" data-dept-all="1">' +
      '<span class="dept-name">全部成员</span><span class="dept-count">' + total + '</span></div>'
  );
  rows.push(
    '<div class="dept-item' + (SELECTED_DEPT === "none" ? " selected" : "") + '" data-dept-none="1">' +
      '<span class="dept-name">未分配部门</span><span class="dept-count">' + noneCount + '</span></div>'
  );
  for (const d of visible) {
    const sel = SELECTED_DEPT === d.id ? " selected" : "";
    const lvl = depth(d);
    const placeholder = /^部门\d+$/.test(d.name || "");
    const caret = hasChildren(d.id)
      ? '<span class="tree-caret" data-dept-toggle="' + d.id + '" title="折叠/展开">' + (DEPT_COLLAPSED.has(d.id) ? "▸" : "▾") + '</span>'
      : '<span class="tree-caret tree-caret-leaf"></span>';
    rows.push(
      '<div class="dept-item' + sel + '" data-dept-id="' + d.id + '" style="padding-left:' + (10 + lvl * 18) + 'px">' +
        caret +
        '<span class="dept-name">' + esc(d.name) + (placeholder ? '<span class="dept-pending">待命名</span>' : '') + '</span>' +
        '<span class="dept-count">' + (d.user_count ?? 0) + '</span>' +
        '<span class="row-actions">' +
          '<button class="btn btn-outline btn-sm" data-dept-edit="' + d.id + '">编辑</button>' +
          '<button class="btn btn-danger-ghost btn-sm" data-dept-del="' + d.id + '">删除</button>' +
        '</span></div>'
    );
  }
  box.innerHTML = rows.join("");
  $("#members-title").textContent =
    SELECTED_DEPT === null
      ? "全部成员"
      : SELECTED_DEPT === "none"
        ? "未分配部门成员"
        : ((DEPARTMENTS.find((x) => x.id === SELECTED_DEPT) || {}).name || "") + " 成员";
}

function openDeptModal(dept) {
  DEPT_EDIT_ID = dept ? dept.id : null;
  $("#dept-modal-title").textContent = dept ? "编辑部门" : "新建部门";
  $("#dm-name").value = dept ? dept.name : "";
  $("#dm-code").value = (dept && dept.code) || "";
  $("#dm-sort").value = (dept && dept.sort_order) || 0;
  $("#dm-desc").value = (dept && dept.description) || "";
  const parentSel = $("#dm-parent");
  parentSel.innerHTML = '<option value="">无（顶级）</option>' + DEPARTMENTS
    .filter((d) => !dept || d.id !== dept.id)
    .map((d) => '<option value="' + d.id + '"' + (dept && String(dept.parent_id) === String(d.id) ? " selected" : "") + '>' + esc(d.name) + '</option>')
    .join("");
  $("#dept-modal").hidden = false;
}

async function saveDept() {
  const body = {
    name: $("#dm-name").value.trim(),
    code: $("#dm-code").value.trim(),
    parent_id: $("#dm-parent").value ? Number($("#dm-parent").value) : null,
    sort_order: Number($("#dm-sort").value || 0),
    description: $("#dm-desc").value.trim(),
  };
  if (!body.name) { toast("请填写部门名称", "error"); return; }
  try {
    if (DEPT_EDIT_ID) {
      await apiFetch("/admin/departments/" + DEPT_EDIT_ID, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    } else {
      await apiFetch("/admin/departments", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    }
    $("#dept-modal").hidden = true;
    toast("部门已保存", "success");
    await loadDepartments();
  } catch (err) {
    toast("保存失败：" + err.message, "error");
  }
}

async function deleteDept(id) {
  const d = DEPARTMENTS.find((x) => x.id === id);
  if (!confirm(`确定删除部门「${d ? d.name : id}」？`)) return;
  try {
    await apiFetch("/admin/departments/" + id, { method: "DELETE" });
    toast("部门已删除", "success");
    await loadDepartments();
  } catch (err) {
    toast("删除失败：" + err.message, "error");
  }
}

/* ---------------- 用户管理 v2 ---------------- */

function openUserModal(user) {
  USER_EDIT_ID = user ? user.id : null;
  $("#user-modal-title").textContent = user ? "编辑用户" : "新建用户";
  $("#um-username").value = user ? user.username : "";
  $("#um-username").disabled = !!user;
  $("#um-password").value = "";
  $("#um-password").placeholder = user ? "留空不修改" : "至少 6 位";
  $("#um-display-name").value = (user && user.display_name) || "";
  $("#um-role").value = (user && user.role) || "user";
  $("#um-employee-no").value = (user && user.employee_no) || "";
  $("#um-position").value = (user && user.position) || "";
  $("#um-domains").value = ((user && user.domain_access) || []).join(",");
  const prefill = user ? user.department_id : typeof SELECTED_DEPT === "number" ? SELECTED_DEPT : null;
  fillDeptSelect($("#um-department"), prefill);
  $("#user-modal").hidden = false;
}

async function saveUser() {
  const domains = $("#um-domains").value.split(",").map((s) => s.trim()).filter(Boolean);
  const common = {
    display_name: $("#um-display-name").value.trim() || null,
    role: $("#um-role").value,
    employee_no: $("#um-employee-no").value.trim() || null,
    department_id: $("#um-department").value ? Number($("#um-department").value) : null,
    position: $("#um-position").value.trim() || null,
    domain_access: domains,
  };
  try {
    if (USER_EDIT_ID) {
      const body = { ...common };
      const pwd = $("#um-password").value;
      await apiFetch("/admin/users/" + USER_EDIT_ID, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (pwd) await apiFetch("/admin/users/" + USER_EDIT_ID + "/reset-password", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: pwd }) });
    } else {
      await apiFetch("/admin/users", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...common, username: $("#um-username").value.trim(), password: $("#um-password").value }),
      });
    }
    $("#user-modal").hidden = true;
    toast("用户已保存", "success");
    await loadUsers();
  } catch (err) {
    toast("保存失败：" + err.message, "error");
  }
}

async function resetUserPassword(id) {
  const pwd = prompt("输入新密码（至少 6 位）：");
  if (pwd === null) return;
  try {
    await apiFetch("/admin/users/" + id + "/reset-password", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: pwd }) });
    toast("密码已重置", "success");
  } catch (err) {
    toast("重置失败：" + err.message, "error");
  }
}

async function toggleUserActive(id) {
  try {
    const updated = await apiFetch("/admin/users/" + id + "/toggle-active", { method: "POST" });
    toast(updated.is_active ? "用户已启用" : "用户已停用", "success");
    await loadUsers();
  } catch (err) {
    toast("操作失败：" + err.message, "error");
  }
}

function bindUserManagement() {
  $("#user-create-btn").addEventListener("click", () => openUserModal(null));
  $("#user-modal-close").addEventListener("click", () => ($("#user-modal").hidden = true));
  $("#user-modal-save").addEventListener("click", saveUser);
  $("#dept-create-btn").addEventListener("click", () => openDeptModal(null));
  $("#dept-modal-close").addEventListener("click", () => ($("#dept-modal").hidden = true));
  $("#dept-modal-save").addEventListener("click", saveDept);
  $("#user-table-body").addEventListener("click", (e) => {
    const edit = e.target.closest("[data-user-edit]");
    if (edit) { openUserModal(USERS.find((u) => u.id === Number(edit.dataset.userEdit))); return; }
    const reset = e.target.closest("[data-user-reset]");
    if (reset) { resetUserPassword(Number(reset.dataset.userReset)); return; }
    const toggle = e.target.closest("[data-user-toggle]");
    if (toggle) toggleUserActive(Number(toggle.dataset.userToggle));
  });
  $("#dept-list").addEventListener("click", (e) => {
    const toggle = e.target.closest("[data-dept-toggle]");
    if (toggle) {
      const id = Number(toggle.dataset.deptToggle);
      if (DEPT_COLLAPSED.has(id)) DEPT_COLLAPSED.delete(id);
      else DEPT_COLLAPSED.add(id);
      renderDeptList();
      return;
    }
    const edit = e.target.closest("[data-dept-edit]");
    if (edit) { openDeptModal(DEPARTMENTS.find((d) => d.id === Number(edit.dataset.deptEdit))); return; }
    const del = e.target.closest("[data-dept-del]");
    if (del) { deleteDept(Number(del.dataset.deptDel)); return; }
    const all = e.target.closest("[data-dept-all]");
    if (all) { SELECTED_DEPT = null; renderDeptList(); renderUsers(USERS); return; }
    const none = e.target.closest("[data-dept-none]");
    if (none) { SELECTED_DEPT = "none"; renderDeptList(); renderUsers(USERS); return; }
    const row = e.target.closest("[data-dept-id]");
    if (row) { SELECTED_DEPT = Number(row.dataset.deptId); renderDeptList(); renderUsers(USERS); }
  });
  loadDepartments();
  loadUsers();
}

/* ---------------- 审计日志 ---------------- */

const AUDIT_ACTION_LABELS = {
  login: "登录",
  upload: "上传",
  preview: "预览",
  download: "下载",
  delete: "删除",
  query: "问答",
  export: "导出",
  obsolete: "作废",
  restore: "恢复",
  quality_check: "质检",
  generate_cards: "生成卡片",
  permission_change: "权限变更",
  config_change: "配置变更",
};

function renderAudits(logs) {
  const tbody = $("#audit-table-body");
  const empty = $("#audit-empty");
  empty.hidden = logs.length > 0;
  tbody.innerHTML = logs
    .map((l) => {
      const resource = [l.resource_type, l.resource_id].filter(Boolean).join(" #");
      const detail = l.detail ? JSON.stringify(l.detail) : "";
      return `
      <tr>
        <td>${esc(formatTime(l.created_at))}</td>
        <td><span class="cell-title">${esc(l.username)}</span></td>
        <td><span class="status-badge status-published">${AUDIT_ACTION_LABELS[l.action] || esc(l.action)}</span></td>
        <td>${esc(resource || "—")}</td>
        <td class="audit-detail" title="${esc(detail)}">${esc(detail || "—")}</td>
        <td>${esc(l.ip || "—")}</td>
      </tr>`;
    })
    .join("");
}

async function loadAudits() {
  const action = $("#audit-action-filter").value;
  const params = action ? "?action=" + encodeURIComponent(action) : "";
  try {
    const logs = await apiFetch("/admin/audit-logs" + params);
    renderAudits(Array.isArray(logs) ? logs : []);
  } catch (err) {
    renderAudits([]);
    toast("审计日志加载失败：" + err.message, "error");
  }
}


/* ---------------- OA 集成（钉钉 / 泛微） ---------------- */

function showIntegrationResult(id, ok, message) {
  const el = document.getElementById(id);
  if (!el) return;
  el.hidden = false;
  el.className = "test-result " + (ok ? "ok" : "fail");
  el.textContent = (ok ? "✓ " : "✗ ") + message;
}

async function loadIntegration() {
  try {
    const data = await apiFetch("/admin/integration");
    const dt = data.dingtalk || {};
    const oa = data.oa || {};
    $("#dt-enabled").value = String(dt.enabled ?? false);
    $("#dt-app-key").value = dt.app_key || "";
    $("#dt-app-secret").value = "";
    $("#dt-app-secret").placeholder = dt.app_secret ? "已配置（留空保持不变）" : "输入新值以修改";
    $("#dt-agent-id").value = dt.agent_id || "";
    $("#dt-seed-userids").value = dt.seed_userids || "";
    $("#oa-enabled").value = String(oa.enabled ?? false);
    $("#oa-api-base").value = oa.api_base || "";
    $("#oa-app-id").value = oa.app_id || "";
    $("#oa-app-secret").value = "";
    $("#oa-app-secret").placeholder = oa.app_secret ? "已配置（留空保持不变）" : "输入新值以修改";
  } catch (err) {
    toast("集成配置加载失败：" + err.message, "error");
  }
}

async function saveIntegration(group) {
  const isDingtalk = group === "dingtalk";
  const values = isDingtalk
    ? {
        enabled: $("#dt-enabled").value.trim(),
        app_key: $("#dt-app-key").value.trim(),
        app_secret: $("#dt-app-secret").value,
        agent_id: $("#dt-agent-id").value.trim(),
        seed_userids: $("#dt-seed-userids").value.trim(),
      }
    : {
        enabled: $("#oa-enabled").value.trim(),
        api_base: $("#oa-api-base").value.trim(),
        app_id: $("#oa-app-id").value.trim(),
        app_secret: $("#oa-app-secret").value,
      };
  try {
    await apiFetch("/admin/integration", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ group: group, values: values }),
    });
    toast((isDingtalk ? "钉钉" : "泛微 OA") + "配置已保存", "success");
    await loadIntegration();
  } catch (err) {
    toast("保存失败：" + err.message, "error");
  }
}

async function testDingtalk() {
  showIntegrationResult("dingtalk-result", true, "测试中…");
  try {
    const result = await apiFetch("/admin/integration/dingtalk/test", { method: "POST" });
    showIntegrationResult("dingtalk-result", result.success, result.message);
  } catch (err) {
    showIntegrationResult("dingtalk-result", false, err.message);
  }
}

async function testOA() {
  showIntegrationResult("oa-result", true, "测试中…");
  try {
    const result = await apiFetch("/admin/config/test-connection", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ provider: "oa" }),
    });
    showIntegrationResult("oa-result", result.success, result.message);
  } catch (err) {
    showIntegrationResult("oa-result", false, err.message);
  }
}

async function syncDingtalkUsers() {
  if (!confirm("从钉钉通讯录同步人员？将按工号建立/更新本地账号。")) return;
  try {
    const result = await apiFetch("/admin/integration/dingtalk/sync-users", { method: "POST" });
    const dp = result.depts || {};
    toast(`同步完成：部门 新建 ${dp.created ?? 0}/更新 ${dp.updated ?? 0} · 人员 新建 ${result.created}/更新 ${result.updated}/共 ${result.total}`, "success");
    await Promise.all([loadDepartments(), loadUsers()]);
  } catch (err) {
    toast("同步失败：" + err.message, "error");
  }
}

async function sendDingtalkNotice() {
  const userid = $("#dt-notice-user").value.trim();
  const title = $("#dt-notice-title").value.trim() || "知识库通知";
  const text = $("#dt-notice-text").value.trim();
  if (!userid || !text) { toast("请填写 userid 与内容", "error"); return; }
  try {
    await apiFetch("/admin/integration/dingtalk/notice", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ userids: [userid], title: title, text: text }),
    });
    toast("工作通知已发送", "success");
  } catch (err) {
    toast("发送失败：" + err.message, "error");
  }
}

function bindIntegration() {
  $("#dingtalk-save-btn").addEventListener("click", () => saveIntegration("dingtalk"));
  $("#dingtalk-test-btn").addEventListener("click", testDingtalk);
  $("#dingtalk-sync-btn").addEventListener("click", syncDingtalkUsers);
  $("#dingtalk-notice-btn").addEventListener("click", sendDingtalkNotice);
  $("#oa-save-btn").addEventListener("click", () => saveIntegration("oa"));
  $("#oa-test-btn").addEventListener("click", testOA);
  loadIntegration();
}

function bindAudits() {
  $("#audit-refresh-btn").addEventListener("click", loadAudits);
  $("#audit-action-filter").addEventListener("change", loadAudits);
}

/* ---------------- 初始化 ---------------- */

document.addEventListener("DOMContentLoaded", () => {
  if (!ensureAdmin()) return;
  bindNav();
  bindConfig();
  bindUsers();
  $("#admin-logout-btn").addEventListener("click", logout);
  loadConfig();
  loadUsers();
  bindAudits();
  loadAudits();
  bindIntegration();
  bindUserManagement();
  bindDashboard();
});
