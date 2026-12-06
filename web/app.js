"use strict";

// LeaveFlow demo UI. No build step, no dependencies. The server is the only
// source of truth for days, balances and permissions; this file formats what it
// returns and reports what it refuses.

const state = {
  me: null, // {id, name, role, manager_id}
  types: [], // GET /leave-types
  balances: [], // GET /employees/{me.id}/balances
  requests: [], // scoped GET /leave-requests
  queue: [], // GET /leave-requests?status=PENDING
  employees: {}, // id -> name, resolved for queue and All requests only
  admin: {
    employees: [],
    types: [],
    holidays: [],
    orgEmployees: [],
    pendingCounts: {},
    editingId: null
  }
};

const SEEDED_IDS = [1, 2, 3, 4, 5, 6];

// Messages for codes a reviewer can hit. Everything else falls back to the
// API message, which is already written for a human.
const SENTENCES = {
  UNAUTHENTICATED: "That employee ID is not recognised. Pick one from the list.",
  FORBIDDEN: "You do not have permission to do that.",
  NOT_FOUND: "That record no longer exists. Refresh to see the current list.",
  VALIDATION_ERROR: "Some fields need fixing. Check the messages below.",
  INVALID_DATE_RANGE: "The end date must be on or after the start date.",
  CROSS_YEAR: "A request must start and end in the same year.",
  NO_WORKING_DAYS: "That range has no working days. Choose dates with weekdays.",
  OVERLAP: "You already have leave covering part of that range.",
  INSUFFICIENT_BALANCE: "You do not have enough days left for that request.",
  ILLEGAL_TRANSITION: "This request has already been decided.",
  CANCEL_WINDOW_CLOSED: "This leave has already started, so it can't be cancelled.",
  DUPLICATE: "That value already exists. Use a different one.",
  IN_USE: "Other records still reference this item, so this change is blocked.",
  ALLOWANCE_BELOW_USED: "The new allowance is below days already used."
};

class ApiError extends Error {
  constructor(status, code, message, details) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details || {};
  }
}

function el(tag, props, ...kids) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = String(value);
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "dataset") Object.assign(node.dataset, value);
    else node.setAttribute(key, value === true ? "" : String(value));
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    node.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return node;
}

const $ = (id) => document.getElementById(id);
const main = () => $("main");

// Sidebar buttons create elements this function does not own, so non-Node
// arguments are appended as text. Server strings therefore always arrive via
// textContent.
function fill(target, ...kids) {
  target.replaceChildren();
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    target.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
  }
  return target;
}

function setBusy(button, busy, label) {
  if (!button) return;
  // Capture the idle label before the first change, then always restore it.
  if (!button.dataset.idleLabel) button.dataset.idleLabel = button.textContent;
  button.disabled = busy;
  button.setAttribute("aria-busy", busy ? "true" : "false");
  button.textContent = busy
    ? label || button.dataset.idleLabel
    : button.dataset.idleLabel;
}

async function api(path, { method = "GET", body } = {}) {
  const headers = {};
  if (state.me) headers["X-Employee-Id"] = String(state.me.id);
  if (body !== undefined) headers["Content-Type"] = "application/json";

  const response = await fetch(path, {
    method,
    headers,
    body: body === undefined ? undefined : JSON.stringify(body)
  });

  if (response.status === 204) return null;

  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const err = (data && data.error) || {};
    throw new ApiError(
      response.status,
      err.code || "HTTP_" + response.status,
      err.message || response.statusText,
      err.details || {}
    );
  }
  return data;
}

function errorSentence(err) {
  if (!(err instanceof ApiError)) {
    return "Something went wrong in the page.";
  }
  if (err.status === 500) {
    return "Something went wrong on the server. Try again.";
  }
  return SENTENCES[err.code] || err.message || "Something went wrong.";
}

function errorBlock(err) {
  // A page bug is not a server error. Keep them visibly distinct so the code
  // line never reads "undefined — ..." when a JS mistake slips through.
  if (!(err instanceof ApiError)) {
    const raw = err && err.message ? err.message : "No further detail.";
    return el(
      "div",
      { class: "error-block", role: "alert" },
      el("p", { class: "error-sentence", text: errorSentence(err) }),
      el("p", { class: "error-code", text: raw })
    );
  }
  const details = err.details && Object.keys(err.details).length
    ? JSON.stringify(err.details)
    : "";
  return el(
    "div",
    { class: "error-block", role: "alert" },
    el("p", { class: "error-sentence", text: errorSentence(err) }),
    el("p", { class: "error-code", text: err.code + " — " + err.message }),
    details ? el("p", { class: "error-details", text: details }) : null
  );
}

function renderError(target, err) {
  fill(target, errorBlock(err));
  toast("error", errorSentence(err));
}

// An action failure is not a load failure: it must never replace the rows the
// user is working with. It goes in its own alert slot above the list.
function showActionError(slotId, err) {
  fill($(slotId), errorBlock(err));
  toast("error", errorSentence(err));
}

function clearActionError(slotId) {
  fill($(slotId));
}

let toastTimer = null;
function toast(kind, text) {
  const region = $("toast");
  fill(region, el("div", { class: "toast toast-" + kind, text }));
  clearTimeout(toastTimer);
  if (kind === "success") {
    toastTimer = setTimeout(() => fill(region), 4000);
  }
}

function formatDate(iso) {
  const [y, m, d] = String(iso).split("-").map(Number);
  if (!y || !m || !d) return String(iso);
  return new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric"
  }).format(new Date(Date.UTC(y, m - 1, d)));
}

function todayIso() {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  return now.getUTCFullYear() + "-" + pad(now.getUTCMonth() + 1) + "-" + pad(now.getUTCDate());
}

const STATUS_LABELS = {
  PENDING: "Pending",
  APPROVED: "Approved",
  REJECTED: "Rejected",
  CANCELLED: "Cancelled"
};

function statusPill(status) {
  return el("span", {
    class: "pill pill-" + String(status).toLowerCase(),
    text: STATUS_LABELS[status] || status
  });
}

function typeName(id) {
  const found = state.types.find((t) => t.id === id);
  return found ? found.name : "Type #" + id;
}

function listNote(container, total, shown) {
  fill(container, total > shown ? "Showing first " + shown + " of " + total + "." : []);
}

function requestRow(req, options) {
  const opts = options || {};
  const parts = [];
  if (opts.showEmployee) {
    parts.push(el("p", { class: "row-employee", text: employeeLabel(req.employee_id) }));
  }
  parts.push(
    el("div", { class: "row-head" },
      el("h3", { text: typeName(req.leave_type_id) + " · " + formatDate(req.start_date) + " to " + formatDate(req.end_date) }),
      statusPill(req.status)
    ),
    el("p", { class: "muted", text: daysLabel(req.days) })
  );
  if (req.reason) parts.push(el("p", { class: "muted", text: "Reason: " + req.reason }));
  if (req.decision_reason) parts.push(el("p", { class: "muted", text: "Decision reason: " + req.decision_reason }));

  const actions = opts.actions ? opts.actions(req) : [];
  if (actions.length) {
    parts.push(el("div", { class: "row-actions" }, actions));
  }
  return el("article", { class: "card request-row" }, parts);
}

function employeeLabel(id) {
  const name = state.employees[id];
  return name ? name + " · #" + id : "#" + id;
}

function daysLabel(days) {
  return days === 1 ? "1 day" : days + " days";
}

const confirmDialog = (() => {
  let settle = null;
  const dialog = () => $("confirm-dialog");

  function finish(result) {
    if (!settle) return;
    const done = settle;
    settle = null;
    if (dialog().open) dialog().close();
    done(result);
  }

  function open(options) {
    const d = dialog();
    $("confirm-title").textContent = options.title;
    $("confirm-body").textContent = options.body || "";
    const ok = $("confirm-ok");
    ok.textContent = options.confirmLabel || "Confirm";
    ok.className = "btn " + (options.danger ? "btn-danger-solid" : "btn-primary");
    const reasonField = $("confirm-reason-field");
    reasonField.hidden = !options.withReason;
    $("confirm-reason").value = "";
    d.showModal();
    $("confirm-cancel").focus();
    return new Promise((resolve) => { settle = resolve; });
  }

  return { open, finish };
})();

function initDialog() {
  $("confirm-cancel").addEventListener("click", () => confirmDialog.finish({ ok: false }));
  $("confirm-ok").addEventListener("click", () => {
    const reason = $("confirm-reason").value.trim();
    confirmDialog.finish({ ok: true, reason: reason || "" });
  });
  $("confirm-dialog").addEventListener("close", () => confirmDialog.finish({ ok: false }));
}

// ---- Identity -------------------------------------------------------------

function showSection(name) {
  const sections = ["my-leave", "team", "all-requests", "admin"];
  for (const id of sections) {
    const section = $("section-" + id);
    if (section) section.hidden = id !== name;
  }
  document.querySelectorAll(".nav-item").forEach((item) => {
    const active = item.dataset.section === name;
    item.classList.toggle("is-active", active);
    if (active) item.setAttribute("aria-current", "page");
    else item.removeAttribute("aria-current");
  });
  if (name === "my-leave") loadMyLeave();
  if (name === "team") loadQueue();
  if (name === "all-requests") loadAllRequests();
  if (name === "admin") loadAdmin();
}

async function setIdentity(id) {
  state.me = { id }; // temporary, so api() sends the header for the lookup
  try {
    const me = await api(`/employees/${id}`);
    state.me = me;
    clearActionError("my-requests-error");
    clearActionError("team-queue-error");
    $("me-summary").textContent = me.name + " · " + me.role;
    await loadTypes();
    await loadQueue();
    updateNav();
    showSection("my-leave");
  } catch (err) {
    state.me = null;
    $("me-summary").textContent = "No one selected.";
    toast("error", errorSentence(err));
    $("identity-select").focus();
  }
}

function updateNav() {
  if (!state.me) return;
  const role = state.me.role;
  // state.queue holds only requests this identity may decide, so a non-empty
  // queue is exactly the data-driven signal that Team is worth showing.
  setNavVisible("team", role === "manager" || state.queue.length > 0);
  setNavVisible("all-requests", role === "hr");
  setNavVisible("admin", role === "hr");
}

function setNavVisible(section, visible) {
  const item = document.querySelector('.nav-item[data-section="' + section + '"]');
  if (item) item.hidden = !visible;
}

async function loadTypes() {
  state.types = await api("/leave-types");
}

async function loadBalances() {
  if (!state.me) return;
  const panel = $("balances");
  panel.setAttribute("aria-busy", "true");
  try {
    state.balances = await api(`/employees/${state.me.id}/balances`);
    renderBalances();
  } catch (err) {
    state.balances = [];
    renderError(panel, err);
  } finally {
    panel.setAttribute("aria-busy", "false");
  }
}

function renderBalances() {
  const grid = el("div", { class: "balance-grid" });
  if (!state.balances.length) {
    grid.append(el("p", { class: "muted", text: "No leave types yet." }));
  }
  for (const balance of state.balances) {
    grid.append(
      el("article", { class: "card" },
        el("h3", { text: balance.leave_type_name }),
        el("dl", { class: "balance-stats" },
          el("div", {}, el("dt", { text: "Allowance" }), el("dd", { text: balance.yearly_allowance })),
          el("div", {}, el("dt", { text: "Used" }), el("dd", { text: balance.used })),
          el("div", {}, el("dt", { text: "Remaining" }), el("dd", { text: balance.remaining }))
        )
      )
    );
  }
  fill($("balances"), grid);
}

// ---- U2: my requests, create, cancel --------------------------------------

async function loadMyLeave() {
  if (!state.me) return;
  const panel = $("my-requests");
  panel.setAttribute("aria-busy", "true");
  try {
    const page = await api("/leave-requests?page_size=100");
    state.requests = page.items;
    // Balances do not depend on the request list, so load them first and keep
    // each render isolated; one failure must not blank the other panel.
    await loadBalances();
    try { renderTypeOptions(); } catch (err) { renderError(panel, err); }
    try { renderMyRequests(page); } catch (err) { renderError(panel, err); }
  } catch (err) {
    renderError(panel, err);
  } finally {
    panel.setAttribute("aria-busy", "false");
  }
}

function renderTypeOptions() {
  const select = $("create-type");
  fill(select);
  const active = state.types.filter((type) => type.is_active);
  for (const type of active) {
    select.append(el("option", { value: type.id, text: type.name }));
  }
  if (!active.length) {
    select.append(el("option", { value: "", text: "No active leave types" }));
  }
  // Keep submit disabled until there is a real type to send.
  const submit = $("create-submit");
  submit.disabled = active.length === 0;
}

function renderMyRequests(page) {
  const container = $("my-requests");
  const mine = state.requests.slice().sort((a, b) => (a.created_at < b.created_at ? 1 : -1));
  if (!mine.length) {
    fill(container, el("div", { class: "card" }, el("p", { class: "muted", text: "No requests yet - create one above." })));
    listNote($("my-requests-note"), 0, 0);
    return;
  }
  const rows = mine.map((req) => requestRow(req, { actions: () => myActions(req) }));
  const note = el("div");
  listNote(note, page.total, page.items.length);
  fill(container, rows, note);
}

function myActions(req) {
  // Rule: always render Cancel for your own PENDING row. The server decides
  // whether it succeeds; a started date only adds an explanatory hint.
  if (!state.me || req.employee_id !== state.me.id || req.status !== "PENDING") {
    return [];
  }
  const started = req.start_date < todayIso();
  return [
    started ? el("p", { class: "muted row-hint", text: "Leave has started" }) : null,
    el("button", {
      type: "button",
      class: "btn btn-ghost btn-compact",
      text: "Cancel request",
      onclick: (event) => cancelRequest(req, event.currentTarget)
    })
  ].filter(Boolean);
}

async function submitCreate(event) {
  event.preventDefault();
  const button = $("create-submit");
  const errorBox = $("create-error");
  fill(errorBox);

  // The select may still be empty if the type list has not loaded yet. Never
  // send leave_type_id 0, which the API would report as NOT_FOUND (404).
  const typeValue = $("create-type").value;
  const typeId = Number(typeValue);
  if (!typeValue || !typeId) {
    fill(errorBox, el("p", { class: "error-sentence", text: "Choose a leave type." }));
    $("create-type").focus();
    return;
  }

  const body = {
    leave_type_id: typeId,
    start_date: $("create-start").value,
    end_date: $("create-end").value
  };
  const reason = $("create-reason").value.trim();
  if (reason) body.reason = reason;

  setBusy(button, true, "Requesting…");
  try {
    const created = await api("/leave-requests", { method: "POST", body });
    toast("success", "Request created - " + daysLabel(created.days) + ".");
    $("create-form").reset();
    await loadMyLeave();
  } catch (err) {
    fill(errorBox, errorBlock(err));
    toast("error", errorSentence(err));
    focusFirstInvalid(err);
  } finally {
    setBusy(button, false);
  }
}

function focusFirstInvalid(err) {
  const errors = (err.details && err.details.errors) || [];
  if (!errors.length) return;
  let field = null;
  for (const loc of errors[0].loc || []) {
    field = { leave_type_id: "create-type", start_date: "create-start", end_date: "create-end", reason: "create-reason" }[loc];
    if (field) break;
  }
  if (field) $(field).focus();
}

async function cancelRequest(req, button) {
  const answer = await confirmDialog.open({
    title: "Cancel this request?",
    body: typeName(req.leave_type_id) + ", " + formatDate(req.start_date) + " to " + formatDate(req.end_date) + ". This cannot be undone.",
    confirmLabel: "Cancel request",
    danger: true
  });
  if (!answer.ok) return;

  setBusy(button, true, "Cancelling…");
  try {
    await api(`/leave-requests/${req.id}/cancel`, { method: "POST" });
    clearActionError("my-requests-error");
    toast("success", "Request cancelled.");
    await loadMyLeave();
  } catch (err) {
    // Keep the rows; show the reason above the list, then resync in place.
    showActionError("my-requests-error", err);
    await loadMyLeave();
  } finally {
    setBusy(button, false);
  }
}

// ---- U3: team queue and all requests --------------------------------------

async function loadQueue() {
  if (!state.me) return;
  try {
    const pending = (await api("/leave-requests?status=PENDING&page_size=100")).items;
    state.queue = await decidableFor(pending);
    await hydrateEmployees(state.queue);
    updateNav();
    renderQueue();
  } catch (err) {
    state.queue = [];
    renderError($("team-queue"), err);
  }
}

// The API authorises a decision by relationship (owner.manager_id === me.id),
// never by role. A manager's list is already scoped to their reports, so only
// the manager's own row is dropped. HR's list is scoped to everything, so HR
// must keep only rows whose owner they manage. This hides buttons that the
// server would refuse; it never decides whether a decision succeeds.
async function decidableFor(rows) {
  const me = state.me;
  if (me.role !== "hr") {
    return rows.filter((req) => req.employee_id !== me.id);
  }
  const employees = (await api("/employees?page_size=100")).items;
  for (const emp of employees) state.employees[emp.id] = emp.name;
  const reports = new Set(
    employees.filter((emp) => emp.manager_id === me.id).map((emp) => emp.id)
  );
  return rows.filter((req) => reports.has(req.employee_id));
}

// A manager may read a direct report (and HR may read anyone), which is exactly
// the set of people whose rows can appear here. Cache by id; the row falls back
// to "#id" if the lookup is refused.
async function hydrateEmployees(rows) {
  const ids = Array.from(new Set(rows.map((req) => req.employee_id)));
  await Promise.all(ids.map(async (id) => {
    if (state.employees[id]) return;
    try {
      const emp = await api(`/employees/${id}`);
      state.employees[id] = emp.name;
    } catch (err) {
      state.employees[id] = null;
    }
  }));
}

function renderQueue() {
  if (!state.me) return;
  const own = state.queue.filter((req) => req.employee_id !== state.me.id);
  const container = $("team-queue");
  if (!own.length) {
    fill(container, el("div", { class: "card" }, el("p", { class: "muted", text: "No pending requests" })));
    return;
  }
  fill(container, own.map((req) => requestRow(req, { showEmployee: true, actions: () => teamActions(req) })));
}

function teamActions(req) {
  return [
    el("button", {
      type: "button",
      class: "btn btn-primary btn-compact",
      text: "Approve",
      onclick: (event) => approveRequest(req, event.currentTarget)
    }),
    el("button", {
      type: "button",
      class: "btn btn-danger btn-compact",
      text: "Reject",
      onclick: (event) => rejectRequest(req, event.currentTarget)
    })
  ];
}

async function approveRequest(req, button) {
  setBusy(button, true, "Approving…");
  try {
    await api(`/leave-requests/${req.id}/approve`, { method: "POST" });
    clearActionError("team-queue-error");
    toast("success", "Request approved.");
    await loadQueue();
  } catch (err) {
    showActionError("team-queue-error", err);
    await loadQueue();
  } finally {
    setBusy(button, false);
  }
}

async function rejectRequest(req, button) {
  const answer = await confirmDialog.open({
    title: "Reject this request?",
    body: typeName(req.leave_type_id) + ", " + formatDate(req.start_date) + " to " + formatDate(req.end_date) + ".",
    confirmLabel: "Reject",
    danger: true,
    withReason: true
  });
  if (!answer.ok) return;

  setBusy(button, true, "Rejecting…");
  try {
    // A blank reason omits the key entirely rather than sending an empty string.
    await api(`/leave-requests/${req.id}/reject`, {
      method: "POST",
      body: answer.reason ? { reason: answer.reason } : {}
    });
    clearActionError("team-queue-error");
    toast("success", "Request rejected.");
    await loadQueue();
  } catch (err) {
    showActionError("team-queue-error", err);
    await loadQueue();
  } finally {
    setBusy(button, false);
  }
}

async function loadAllRequests() {
  if (!state.me) return;
  const container = $("all-requests");
  container.setAttribute("aria-busy", "true");
  try {
    const page = await api("/leave-requests?page_size=100");
    await hydrateEmployees(page.items);
    if (!page.items.length) {
      fill(container, el("div", { class: "card" }, el("p", { class: "muted", text: "No requests yet - create one above." })));
    } else {
      const note = el("div");
      listNote(note, page.total, page.items.length);
      fill(container, page.items.map((req) => requestRow(req, { showEmployee: true, actions: () => [] })), note);
    }
  } catch (err) {
    renderError(container, err);
  } finally {
    container.setAttribute("aria-busy", "false");
  }
}

// ---- U4: HR admin ---------------------------------------------------------

const HOLIDAY_YEARS = [2026, 2027, 2028, 2029];

async function loadAdmin() {
  if (!state.me) return;
  // The UI refuses to run these requests for a non-HR identity; the API would
  // refuse with 403 anyway. This is a display gate, not an authority check.
  if (state.me.role !== "hr") return;
  const employees = $("admin-employees");
  employees.setAttribute("aria-busy", "true");
  state.admin.editingId = null;
  try {
    state.admin.employees = (await api("/employees?page_size=100")).items;
    state.admin.types = await api("/leave-types");
    renderAdminEmployees();
    renderAdminTypes();
    renderManagerOptions();
    initHolidayYears();
    await loadHolidays(Number($("holiday-year").value));
    await loadOrganisation();
  } catch (err) {
    renderError(employees, err);
  } finally {
    employees.setAttribute("aria-busy", "false");
  }
}

// ---- Organisation tree ----------------------------------------------------

async function loadOrganisation() {
  const tree = $("org-tree");
  tree.setAttribute("aria-busy", "true");
  try {
    const [employeePage, pendingPage] = await Promise.all([
      api("/employees?page_size=100"),
      api("/leave-requests?status=PENDING&page_size=100")
    ]);
    state.admin.orgEmployees = employeePage.items;
    state.admin.pendingCounts = {};
    for (const req of pendingPage.items) {
      state.admin.pendingCounts[req.employee_id] =
        (state.admin.pendingCounts[req.employee_id] || 0) + 1;
    }
    clearActionError("org-error");
    renderOrgTree();
  } catch (err) {
    fill(tree);
    $("org-summary").textContent = "";
    showActionError("org-error", err);
  } finally {
    tree.setAttribute("aria-busy", "false");
  }
}

function renderOrgTree() {
  const employees = state.admin.orgEmployees;
  const counts = state.admin.pendingCounts;
  let pendingTotal = 0;
  for (const emp of employees) pendingTotal += counts[emp.id] || 0;
  $("org-summary").textContent =
    employees.length + (employees.length === 1 ? " employee" : " employees") +
    " · " + pendingTotal + " pending";

  if (!employees.length) {
    fill($("org-tree"), el("p", { class: "muted", text: "No employees." }));
    return;
  }

  const byId = new Map(employees.map((emp) => [emp.id, emp]));
  const children = new Map();
  const roots = [];
  for (const emp of employees) {
    const manager = emp.manager_id == null ? null : byId.get(emp.manager_id);
    if (manager && manager.id !== emp.id) {
      if (!children.has(manager.id)) children.set(manager.id, []);
      children.get(manager.id).push(emp);
    } else {
      roots.push(emp);
    }
  }
  const byName = (a, b) => a.name.localeCompare(b.name);
  roots.sort(byName);
  for (const list of children.values()) list.sort(byName);

  // A manager cycle would leave its members unreachable from any root. Render
  // each unvisited employee once so nobody disappears from the card.
  const visited = new Set();
  const tree = buildOrgList(roots, children, counts, visited);
  const orphans = employees.filter((emp) => !visited.has(emp.id));
  if (orphans.length) {
    tree.append(buildOrgList(orphans.sort(byName), children, counts, visited));
  }
  fill($("org-tree"), tree);
}

function buildOrgList(roots, children, counts, visited) {
  const list = el("ul", { class: "org-list" });
  for (const emp of roots) {
    if (visited.has(emp.id)) continue;
    visited.add(emp.id);
    const pending = counts[emp.id] || 0;
    const item = el("li", { class: "org-item" },
      el("div", { class: "org-node" },
        el("span", { class: "org-name", text: emp.name }),
        el("span", { class: "org-role", text: emp.role }),
        el("span", { class: "pill org-badge" + (pending ? " org-badge-active" : ""), text: pending + " pending" }),
        emp.is_active ? null : el("span", { class: "pill pill-cancelled", text: "Inactive" })
      )
    );
    const kids = (children.get(emp.id) || []).filter((kid) => !visited.has(kid.id));
    if (kids.length) item.append(buildOrgList(kids, children, counts, visited));
    list.append(item);
  }
  return list;
}

function initHolidayYears() {
  const select = $("holiday-year");
  if (select.options.length) return;
  for (const year of HOLIDAY_YEARS) {
    select.append(el("option", { value: year, text: year }));
  }
  select.value = String(new Date().getUTCFullYear());
  if (!select.value) select.value = String(HOLIDAY_YEARS[0]);
  select.addEventListener("change", () => loadHolidays(Number(select.value)));
}

function renderManagerOptions() {
  const select = $("employee-manager");
  const current = select.value;
  fill(select, el("option", { value: "", text: "None" }));
  for (const emp of state.admin.employees) {
    if (emp.role === "employee") continue;
    select.append(el("option", { value: emp.id, text: emp.name + " (#" + emp.id + ")" }));
  }
  select.value = current;
}

function renderAdminEmployees() {
  const rows = state.admin.employees.map((emp) =>
    el("div", { class: "admin-row" },
      el("div", {},
        el("p", { text: emp.name + " · " + emp.email }),
        el("p", { class: "muted", text: "Role: " + emp.role + (emp.manager_id ? " · Manager #" + emp.manager_id : " · No manager") })
      ),
      el("div", { class: "row-actions" },
        el("button", {
          type: "button",
          class: "btn btn-secondary btn-compact",
          text: "Edit",
          dataset: { editButton: emp.id },
          onclick: () => openEmployeeEditor(emp.id)
        }),
        el("button", {
          type: "button",
          class: "btn btn-danger btn-compact",
          text: "Delete",
          onclick: (event) => deleteEmployee(emp, event.currentTarget)
        })
      ),
      emp.id === state.admin.editingId ? employeeEditor(emp) : null
    )
  );
  fill($("admin-employees"), rows.length ? rows : el("p", { class: "muted", text: "No employees." }));
}

function openEmployeeEditor(id) {
  state.admin.editingId = id;
  renderAdminEmployees();
  const editor = document.querySelector('[data-edit-for="' + id + '"] select');
  if (editor) editor.focus();
}

// Manager choices mirror the API rule: an active manager or hr employee, and
// never the employee themself.
function employeeEditor(emp) {
  const roleId = "edit-role-" + emp.id;
  const managerId = "edit-manager-" + emp.id;

  const role = el("select", { class: "input", id: roleId });
  for (const value of ["employee", "manager", "hr"]) {
    role.append(el("option", { value, text: value }));
  }
  role.value = emp.role;

  const manager = el("select", { class: "input", id: managerId });
  manager.append(el("option", { value: "", text: "None" }));
  for (const other of state.admin.employees) {
    if (other.id === emp.id || other.role === "employee" || !other.is_active) continue;
    manager.append(el("option", { value: other.id, text: other.name + " (#" + other.id + ")" }));
  }
  manager.value = emp.manager_id == null ? "" : String(emp.manager_id);

  const errorSlot = el("div");

  const save = el("button", {
    type: "button",
    class: "btn btn-primary btn-compact",
    text: "Save",
    onclick: () => saveEmployee(emp, role, manager, save, errorSlot)
  });
  const cancel = el("button", {
    type: "button",
    class: "btn btn-secondary btn-compact",
    text: "Cancel",
    onclick: () => {
      state.admin.editingId = null;
      renderAdminEmployees();
    }
  });

  return el("div", {
    class: "admin-editor",
    dataset: { editFor: emp.id },
    onkeydown: (event) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      state.admin.editingId = null;
      renderAdminEmployees();
      const editButton = document.querySelector('[data-edit-button="' + emp.id + '"]');
      if (editButton) editButton.focus();
    }
  },
    el("div", { class: "editor-fields" },
      el("div", { class: "field" },
        el("label", { for: roleId, text: "Role" }),
        role
      ),
      el("div", { class: "field" },
        el("label", { for: managerId, text: "Manager" }),
        manager
      )
    ),
    errorSlot,
    el("div", { class: "row-actions" }, cancel, save)
  );
}

async function saveEmployee(emp, role, manager, button, errorSlot) {
  fill(errorSlot);

  // A self-demote can remove the last HR account and cannot be undone here.
  if (state.me && emp.id === state.me.id && role.value !== state.me.role) {
    const answer = await confirmDialog.open({
      title: "Change your own role?",
      body: "You will become " + role.value + ". If that removes HR access, you cannot undo it here.",
      confirmLabel: "Change role",
      danger: true
    });
    if (!answer.ok) return;
  }

  const body = {
    role: role.value,
    manager_id: manager.value ? Number(manager.value) : null
  };

  setBusy(button, true, "Saving…");
  let updated = null;
  try {
    updated = await api(`/employees/${emp.id}`, { method: "PATCH", body });
  } catch (err) {
    // 409 IN_USE and 422 details stay in this row; the list is left intact.
    fill(errorSlot, errorBlock(err));
    toast("error", errorSentence(err));
  } finally {
    setBusy(button, false);
  }
  if (!updated) return;

  toast("success", "Employee updated: " + updated.name + ".");
  state.admin.editingId = null;
  await refreshAfterEmployeeChange(updated.id);
}

async function refreshAfterEmployeeChange(editedId) {
  const isSelf = state.me && editedId === state.me.id;
  // Re-read identity first: a self-demote removes HR access, so the HR-only
  // employee list below would 403 before the nav and summary were updated.
  if (isSelf) await setIdentity(editedId);

  if (!state.me || state.me.role !== "hr") return;

  try {
    state.admin.employees = (await api("/employees?page_size=100")).items;
    renderAdminEmployees();
    renderManagerOptions();
  } catch (err) {
    renderError($("admin-employees"), err);
    return;
  }
  await loadOrganisation();
}

function renderAdminTypes() {
  const rows = state.admin.types.map((type) => {
    const allowance = el("input", {
      class: "input input-compact",
      type: "number",
      min: "1",
      value: type.yearly_allowance,
      "aria-label": "Yearly allowance for " + type.name
    });
    return el("div", { class: "admin-row" },
      el("div", {},
        el("p", { text: type.name }),
        el("p", { class: "muted", text: type.is_active ? "Active" : "Inactive" })
      ),
      el("div", { class: "row-actions" },
        allowance,
        el("button", {
          type: "button",
          class: "btn btn-secondary btn-compact",
          text: "Save allowance",
          onclick: (event) => saveAllowance(type, allowance, event.currentTarget)
        }),
        el("button", {
          type: "button",
          class: "btn btn-danger btn-compact",
          text: "Delete",
          onclick: (event) => deleteLeaveType(type, event.currentTarget)
        })
      )
    );
  });
  fill($("admin-types"), rows.length ? rows : el("p", { class: "muted", text: "No leave types." }));
}

async function loadHolidays(year) {
  const container = $("admin-holidays");
  container.setAttribute("aria-busy", "true");
  try {
    state.admin.holidays = await api(`/holidays?year=${year}`);
    renderAdminHolidays();
  } catch (err) {
    renderError(container, err);
  } finally {
    container.setAttribute("aria-busy", "false");
  }
}

function renderAdminHolidays() {
  const rows = state.admin.holidays.map((holiday) =>
    el("div", { class: "admin-row" },
      el("p", { text: holiday.name + " · " + formatDate(holiday.holiday_date) }),
      el("button", {
        type: "button",
        class: "btn btn-danger btn-compact",
        text: "Delete",
        onclick: (event) => deleteHoliday(holiday, event.currentTarget)
      })
    )
  );
  fill($("admin-holidays"), rows.length ? rows : el("p", { class: "muted", text: "No holidays for this year." }));
}

async function createEmployee(event) {
  event.preventDefault();
  const button = $("employee-submit");
  const errorBox = $("employee-error");
  fill(errorBox);

  const body = {
    name: $("employee-name").value,
    email: $("employee-email").value,
    role: $("employee-role").value
  };
  const manager = $("employee-manager").value;
  if (manager) body.manager_id = Number(manager);

  setBusy(button, true, "Adding…");
  try {
    const created = await api("/employees", { method: "POST", body });
    toast("success", "Employee added: " + created.name + ".");
    $("employee-form").reset();
    state.admin.employees = (await api("/employees?page_size=100")).items;
    renderAdminEmployees();
    renderManagerOptions();
  } catch (err) {
    fill(errorBox, errorBlock(err));
    toast("error", errorSentence(err));
  } finally {
    setBusy(button, false);
  }
}

async function deleteEmployee(employee, button) {
  const answer = await confirmDialog.open({
    title: "Delete this employee?",
    body: employee.name + " (#" + employee.id + "). This cannot be undone.",
    confirmLabel: "Delete",
    danger: true
  });
  if (!answer.ok) return;
  setBusy(button, true, "Deleting…");
  try {
    await api(`/employees/${employee.id}`, { method: "DELETE" });
    toast("success", "Employee deleted.");
    state.admin.employees = (await api("/employees?page_size=100")).items;
    renderAdminEmployees();
    renderManagerOptions();
  } catch (err) {
    renderError($("employee-error"), err);
  } finally {
    setBusy(button, false);
  }
}

async function createLeaveType(event) {
  event.preventDefault();
  const button = $("type-submit");
  const errorBox = $("type-error");
  fill(errorBox);

  setBusy(button, true, "Adding…");
  try {
    const created = await api("/leave-types", {
      method: "POST",
      body: { name: $("type-name").value, yearly_allowance: Number($("type-allowance").value) }
    });
    toast("success", "Leave type added: " + created.name + ".");
    $("type-form").reset();
    state.admin.types = await api("/leave-types");
    state.types = state.admin.types;
    renderAdminTypes();
    renderTypeOptions();
  } catch (err) {
    fill(errorBox, errorBlock(err));
    toast("error", errorSentence(err));
  } finally {
    setBusy(button, false);
  }
}

async function saveAllowance(type, input, button) {
  fill($("type-error"));
  setBusy(button, true, "Saving…");
  try {
    await api(`/leave-types/${type.id}`, {
      method: "PATCH",
      body: { yearly_allowance: Number(input.value) }
    });
    toast("success", "Allowance updated.");
    state.admin.types = await api("/leave-types");
    state.types = state.admin.types;
    renderAdminTypes();
    renderTypeOptions();
  } catch (err) {
    renderError($("type-error"), err);
  } finally {
    setBusy(button, false);
  }
}

async function deleteLeaveType(type, button) {
  const answer = await confirmDialog.open({
    title: "Delete this leave type?",
    body: type.name + ". This cannot be undone.",
    confirmLabel: "Delete",
    danger: true
  });
  if (!answer.ok) return;
  setBusy(button, true, "Deleting…");
  try {
    await api(`/leave-types/${type.id}`, { method: "DELETE" });
    toast("success", "Leave type deleted.");
    state.admin.types = await api("/leave-types");
    state.types = state.admin.types;
    renderAdminTypes();
    renderTypeOptions();
  } catch (err) {
    renderError($("type-error"), err);
  } finally {
    setBusy(button, false);
  }
}

async function createHoliday(event) {
  event.preventDefault();
  const button = $("holiday-submit");
  const errorBox = $("holiday-error");
  fill(errorBox);

  setBusy(button, true, "Adding…");
  try {
    const created = await api("/holidays", {
      method: "POST",
      body: { name: $("holiday-name").value, holiday_date: $("holiday-date").value }
    });
    toast("success", "Holiday added: " + created.name + ".");
    $("holiday-form").reset();
    await loadHolidays(Number($("holiday-year").value));
  } catch (err) {
    fill(errorBox, errorBlock(err));
    toast("error", errorSentence(err));
  } finally {
    setBusy(button, false);
  }
}

async function deleteHoliday(holiday, button) {
  const answer = await confirmDialog.open({
    title: "Delete this holiday?",
    body: holiday.name + " on " + formatDate(holiday.holiday_date) + ".",
    confirmLabel: "Delete",
    danger: true
  });
  if (!answer.ok) return;
  setBusy(button, true, "Deleting…");
  try {
    await api(`/holidays/${holiday.id}`, { method: "DELETE" });
    toast("success", "Holiday deleted.");
    await loadHolidays(Number($("holiday-year").value));
  } catch (err) {
    renderError($("holiday-error"), err);
  } finally {
    setBusy(button, false);
  }
}

// ---- Boot -----------------------------------------------------------------

function handleIdentityInput(event) {
  const input = event.target;
  const digits = input.value.replace(/[^0-9]/g, "").slice(0, 18);
  if (digits !== input.value) input.value = digits;
}

function useCustomIdentity() {
  const raw = $("identity-custom").value;
  const value = Number(raw);
  if (!raw || !Number.isSafeInteger(value) || value <= 0) {
    toast("error", "Enter a positive employee ID using digits only.");
    $("identity-custom").focus();
    return;
  }
  setIdentity(value);
}

function init() {
  initDialog();
  $("identity-custom").addEventListener("input", handleIdentityInput);
  $("identity-use").addEventListener("click", useCustomIdentity);
  $("identity-select").addEventListener("change", (event) => setIdentity(Number(event.target.value)));
  document.querySelectorAll(".nav-item").forEach((item) => {
    item.addEventListener("click", () => showSection(item.dataset.section));
  });
  $("create-form").addEventListener("submit", submitCreate);
  $("employee-form").addEventListener("submit", createEmployee);
  $("type-form").addEventListener("submit", createLeaveType);
  $("holiday-form").addEventListener("submit", createHoliday);
  setIdentity(Number($("identity-select").value));
}

init();
