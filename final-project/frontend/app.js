const API_BASE = "http://127.0.0.1:5000/api";
const TOKEN_KEY = "tt_token";
const STATUSES = [
  ["todo", "To do"],
  ["in_progress", "In progress"],
  ["done", "Done"],
];

const state = { user: null, projects: [], tasks: [] };

const $ = (id) => document.getElementById(id);

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "className") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children) if (child) node.append(child);
  return node;
}

const MAX_TOASTS = 3;

function toast(message, type = "info") {
  const container = $("toasts");
  if ([...container.children].some((n) => n.textContent.startsWith(message))) return;
  while (container.children.length >= MAX_TOASTS) container.firstElementChild.remove();
  const close = el("button", { type: "button", "aria-label": "Dismiss", text: "\u00d7" });
  const node = el("div", { className: `toast ${type}`, role: "alert" }, el("span", { text: message }), close);
  const remove = () => node.remove();
  close.addEventListener("click", remove);
  $("toasts").append(node);
  setTimeout(remove, type === "error" ? 6000 : 3500);
}

class ApiError extends Error {
  constructor(message, status, handled = false) {
    super(message);
    this.status = status;
    this.handled = handled; // true when the user was already notified
  }
}

async function api(path, { method = "GET", body, auth = true } = {}) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const token = localStorage.getItem(TOKEN_KEY);
  if (auth && token) headers.Authorization = `Bearer ${token}`;

  let response;
  try {
    response = await fetch(API_BASE + path, {
      method,
      headers,
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Cannot reach the server. Is the backend running on port 5000?", 0);
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
  }

  if (!response.ok) {
    if (response.status === 401 && auth) {
      const wasLoggedIn = localStorage.getItem(TOKEN_KEY) !== null;
      logout();
      if (wasLoggedIn) toast(data?.error || "Session expired. Please log in again.", "error");
      throw new ApiError("Session expired", 401, true);
    }
    throw new ApiError(data?.error || `Request failed (${response.status})`, response.status);
  }
  return data;
}

function reportError(err) {
  if (err instanceof ApiError && err.handled) return;
  toast(err.message || "Something went wrong", "error");
}


function showAuth() {
  $("dashboard-view").hidden = true;
  $("auth-view").hidden = false;
}

function showDashboard() {
  $("auth-view").hidden = true;
  $("dashboard-view").hidden = false;
}

function logout() {
  localStorage.removeItem(TOKEN_KEY);
  state.user = null;
  state.projects = [];
  state.tasks = [];
  $("projects").replaceChildren();
  showAuth();
}

async function loadDashboard() {
  showDashboard();
  $("loading").hidden = false;
  $("empty").hidden = true;
  try {
    const [profile, projects, tasks] = await Promise.all([
      api("/auth/profile"),
      api("/projects"),
      api("/tasks"),
    ]);
    state.user = profile.user;
    state.projects = projects.projects;
    state.tasks = tasks.tasks;

    $("user-name").textContent = state.user.username;
    const roleBadge = $("user-role");
    roleBadge.textContent = state.user.role;
    roleBadge.className = `badge ${state.user.role}`;

    renderProjects();
    if (state.user.role === "admin") await refreshAdmin();
    else $("admin-panel").hidden = true;
  } catch (err) {
    reportError(err);
  } finally {
    $("loading").hidden = true;
  }
}

function renderProjects() {
  const grid = $("projects");
  grid.replaceChildren(...state.projects.map(buildCard));
  $("empty").hidden = state.projects.length > 0;
}

function tasksOf(projectId) {
  return state.tasks.filter((t) => t.project_id === projectId);
}

function buildTask(task) {
  const select = el("select", { "aria-label": "Task status" });
  for (const [value, label] of STATUSES) {
    const option = el("option", { value, text: label });
    if (value === task.status) option.selected = true;
    select.append(option);
  }
  select.addEventListener("change", () => updateTask(task.id, { status: select.value }));

  return el(
    "li",
    { className: `task ${task.status}`, "data-task": task.id },
    select,
    el("span", { className: "title", text: task.title }),
    el(
      "span",
      { className: "actions" },
      el("button", { className: "btn ghost small", type: "button", text: "Edit", onclick: () => editTask(task) }),
      el("button", { className: "btn ghost small", type: "button", text: "\u2715", "aria-label": "Delete task", onclick: () => confirmDeleteTask(task) })
    )
  );
}

function buildCard(project) {
  const tasks = tasksOf(project.id);
  const done = tasks.filter((t) => t.status === "done").length;
  const pct = tasks.length ? Math.round((done / tasks.length) * 100) : 0;
  const isAdminViewingOther = state.user.role === "admin" && project.user_id !== state.user.id;

  const taskForm = el(
    "form",
    { className: "task-form", novalidate: "" },
    el("input", { name: "title", type: "text", placeholder: "New task", maxlength: "150", "aria-label": "New task title" }),
    el("button", { className: "btn primary small", type: "submit", text: "Add" })
  );
  taskForm.addEventListener("submit", (event) => {
    event.preventDefault();
    addTask(project.id, taskForm);
  });

  return el(
    "article",
    { className: "card", "data-project": project.id },
    el(
      "div",
      { className: "card-head" },
      el(
        "div",
        {},
        el("h3", { text: project.name }),
        isAdminViewingOther ? el("span", { className: "owner", text: `Owner: ${project.owner}` }) : null
      ),
      el(
        "div",
        { className: "actions" },
        el("button", { className: "btn ghost small", type: "button", text: "Edit", onclick: () => editProject(project) }),
        el("button", { className: "btn ghost small", type: "button", text: "Delete", onclick: () => confirmDeleteProject(project) })
      )
    ),
    project.description ? el("p", { className: "desc", text: project.description }) : null,
    el("div", { className: "progress", role: "progressbar", "aria-valuenow": pct, "aria-valuemin": 0, "aria-valuemax": 100 }, el("span", { style: `width:${pct}%` })),
    el("span", { className: "progress-label", text: `${done} of ${tasks.length} tasks done` }),
    el("ul", { className: "tasks" }, ...tasks.map(buildTask)),
    taskForm
  );
}

function refreshCard(projectId) {
  const project = state.projects.find((p) => p.id === projectId);
  const old = document.querySelector(`[data-project="${projectId}"]`);
  if (project && old) old.replaceWith(buildCard(project));
}

async function refreshAdmin() {
  const [stats, users] = await Promise.all([api("/admin/stats"), api("/admin/users")]);
  const labels = [
    ["Users", stats.total_users],
    ["Admins", stats.admin_count],
    ["Projects", stats.total_projects],
    ["Tasks", stats.total_tasks],
    ["Tasks done", stats.tasks_done],
  ];
  $("admin-stats").replaceChildren(
    ...labels.map(([label, value]) => el("div", { className: "stat" }, el("strong", { text: String(value) }), el("span", { className: "muted", text: label })))
  );
  $("admin-users").replaceChildren(
    ...users.users.map((u) =>
      el("tr", {}, el("td", { text: String(u.id) }), el("td", { text: u.username }), el("td", { text: u.role }), el("td", { text: String(u.project_count) }))
    )
  );
  $("admin-panel").hidden = false;
}

async function refreshAdminQuietly() {
  if (state.user?.role === "admin") {
    try {
      await refreshAdmin();
    } catch (err) {
      reportError(err);
    }
  }
}

function openDialog({ title, message, fields = [], submitLabel = "Save", danger = false, onSubmit }) {
  const dialog = $("dialog");
  const form = $("dialog-form");
  $("dialog-title").textContent = title;
  $("dialog-message").textContent = message || "";
  $("dialog-message").hidden = !message;

  const inputs = fields.map((f) => {
    const input = el(f.type === "textarea" ? "textarea" : "input", { name: f.name, maxlength: String(f.maxlength || 500) });
    if (f.type !== "textarea") input.type = "text";
    input.value = f.value || "";
    return el("label", { text: f.label }, input);
  });
  $("dialog-fields").replaceChildren(...inputs);

  const submit = $("dialog-submit");
  submit.textContent = submitLabel;
  submit.className = `btn ${danger ? "danger" : "primary"}`;
  submit.disabled = false;

  form.onsubmit = async (event) => {
    event.preventDefault();
    const values = Object.fromEntries(new FormData(form).entries());
    submit.disabled = true;
    try {
      await onSubmit(values);
      dialog.close();
    } catch (err) {
      reportError(err);
      if (dialog.open) submit.disabled = false;
    }
  };
  $("dialog-cancel").onclick = () => dialog.close();

  dialog.showModal();
  dialog.querySelector("input, textarea, .btn")?.focus();
}

async function createProject(form) {
  const name = form.elements.name.value.trim();
  if (!name) return toast("Project name is required", "error");
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    const data = await api("/projects", { method: "POST", body: { name, description: form.elements.description.value.trim() } });
    state.projects.push(data.project);
    $("projects").append(buildCard(data.project));
    $("empty").hidden = true;
    form.reset();
    toast("Project created", "success");
    await refreshAdminQuietly();
  } catch (err) {
    reportError(err);
  } finally {
    button.disabled = false;
  }
}

function editProject(project) {
  openDialog({
    title: "Edit project",
    fields: [
      { name: "name", label: "Name", value: project.name, maxlength: 100 },
      { name: "description", label: "Description", value: project.description, type: "textarea", maxlength: 500 },
    ],
    onSubmit: async (values) => {
      if (!values.name.trim()) throw new ApiError("Project name is required", 400);
      const data = await api(`/projects/${project.id}`, { method: "PUT", body: { name: values.name, description: values.description } });
      Object.assign(project, data.project);
      refreshCard(project.id);
      toast("Project updated", "success");
    },
  });
}

function confirmDeleteProject(project) {
  openDialog({
    title: "Delete project?",
    message: `"${project.name}" and all of its tasks will be permanently deleted.`,
    submitLabel: "Delete",
    danger: true,
    onSubmit: async () => {
      await api(`/projects/${project.id}`, { method: "DELETE" });
      state.projects = state.projects.filter((p) => p.id !== project.id);
      state.tasks = state.tasks.filter((t) => t.project_id !== project.id);
      document.querySelector(`[data-project="${project.id}"]`)?.remove();
      $("empty").hidden = state.projects.length > 0;
      toast("Project deleted", "success");
      await refreshAdminQuietly();
    },
  });
}

async function addTask(projectId, form) {
  const title = form.elements.title.value.trim();
  if (!title) return toast("Task title is required", "error");
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    const data = await api("/tasks", { method: "POST", body: { title, project_id: projectId } });
    state.tasks.push(data.task);
    refreshCard(projectId);
    toast("Task added", "success");
    await refreshAdminQuietly();
  } catch (err) {
    reportError(err);
    button.disabled = false;
  }
}

async function updateTask(taskId, changes) {
  const task = state.tasks.find((t) => t.id === taskId);
  try {
    const data = await api(`/tasks/${taskId}`, { method: "PUT", body: changes });
    Object.assign(task, data.task);
    await refreshAdminQuietly();
  } catch (err) {
    reportError(err);
  }
  refreshCard(task.project_id); 
}

function editTask(task) {
  openDialog({
    title: "Edit task",
    fields: [{ name: "title", label: "Title", value: task.title, maxlength: 150 }],
    onSubmit: async (values) => {
      if (!values.title.trim()) throw new ApiError("Task title is required", 400);
      const data = await api(`/tasks/${task.id}`, { method: "PUT", body: { title: values.title } });
      Object.assign(task, data.task);
      refreshCard(task.project_id);
      toast("Task updated", "success");
    },
  });
}

function confirmDeleteTask(task) {
  openDialog({
    title: "Delete task?",
    message: `"${task.title}" will be permanently deleted.`,
    submitLabel: "Delete",
    danger: true,
    onSubmit: async () => {
      await api(`/tasks/${task.id}`, { method: "DELETE" });
      state.tasks = state.tasks.filter((t) => t.id !== task.id);
      refreshCard(task.project_id);
      toast("Task deleted", "success");
      await refreshAdminQuietly();
    },
  });
}

function selectTab(which) {
  const login = which === "login";
  $("login-form").hidden = !login;
  $("register-form").hidden = login;
  $("tab-login").classList.toggle("active", login);
  $("tab-register").classList.toggle("active", !login);
  $("tab-login").setAttribute("aria-selected", String(login));
  $("tab-register").setAttribute("aria-selected", String(!login));
}

function validateCredentials(form, { strict }) {
  const username = form.username.value.trim();
  const password = form.password.value;
  form.username.classList.toggle("invalid", !username);
  form.password.classList.toggle("invalid", !password);
  if (!username || !password) return "Please enter a username and password.";
  if (strict) {
    if (!/^[A-Za-z0-9_.-]{3,30}$/.test(username)) return "Username must be 3-30 characters: letters, numbers, . _ -";
    if (password.length < 8) return "Password must be at least 8 characters.";
  }
  return null;
}

async function doLogin(username, password) {
  const data = await api("/auth/login", { method: "POST", body: { username, password }, auth: false });
  localStorage.setItem(TOKEN_KEY, data.token);
  await loadDashboard();
}

$("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const problem = validateCredentials(form, { strict: false });
  if (problem) return toast(problem, "error");
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    await doLogin(form.username.value.trim(), form.password.value);
    form.reset();
  } catch (err) {
    reportError(err);
  } finally {
    button.disabled = false;
  }
});

$("register-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.target;
  const problem = validateCredentials(form, { strict: true });
  if (problem) return toast(problem, "error");
  const button = form.querySelector("button");
  button.disabled = true;
  try {
    const username = form.username.value.trim();
    const password = form.password.value;
    await api("/auth/register", { method: "POST", body: { username, password }, auth: false });
    toast("Account created. Logging you in...", "success");
    await doLogin(username, password);
    form.reset();
  } catch (err) {
    reportError(err);
  } finally {
    button.disabled = false;
  }
});

$("tab-login").addEventListener("click", () => selectTab("login"));
$("tab-register").addEventListener("click", () => selectTab("register"));
$("logout-btn").addEventListener("click", () => {
  logout();
  toast("You have been logged out.", "info");
});
$("project-form").addEventListener("submit", (event) => {
  event.preventDefault();
  createProject(event.target);
});


if (localStorage.getItem(TOKEN_KEY)) loadDashboard();
else showAuth();
