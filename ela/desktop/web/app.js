/* ela desktop frontend: state, SSE, rendering and composer interactions. */
(function () {
  "use strict";

  var UI = window.ElaUI;
  var MD = window.ElaMarkdown;
  var OV = window.ElaOverlays;
  var esc = UI.escapeHtml;
  var icon = UI.icon;
  var $ = function (id) { return document.getElementById(id); };
  var token = new URLSearchParams(window.location.search).get("token") || "";

  var state = {
    version: "",
    cwd: "",
    workspace: "",
    model: "",
    base_url: "",
    has_key: false,
    logged_in: false,
    preset: "std",
    presets: [],
    permission: { label: "Ask Mode", mode: "ask", locked: false },
    permission_modes: [],
    effort: "medium",
    ultracode: false,
    efforts: ["low", "medium", "high"],
    context_percent: 0,
    context_tokens: 0,
    context_window: 128000,
    show_reasoning: true,
    verbose: false,
    busy: false,
    status: "",
    session: null,
    blocks: [],
    providers: [],
    projects: [],
    sessions_dir: "",
    user: "你",
    home: "",
    preferences: null,
    logins: [],
  };
  var blocks = [];
  var collapsedProjects = new Set();
  var expandedTools = new Set();
  var reasoningCollapsed = new Set();
  var turnCollapsed = new Set();
  var statsRange = "all";
  var usageTab = "overview";
  var statsCache = {};
  var statsLoading = false;
  var approvalQueue = [];
  var askQueue = [];
  var suggestOpen = false;
  var suggestItems = [];
  var suggestIndex = 0;
  var lastHome = null;
  var appendPending = new Set();
  var appendHandle = null;
  var renderHandle = null;
  var prefs = { theme: "system", palette: "deepseek" };
  try {
    prefs.theme = window.localStorage.getItem("ela.theme") || "system";
    prefs.palette = window.localStorage.getItem("ela.palette") || "deepseek";
  } catch (err) {
    /* storage unavailable */
  }
  var profile = { name: "", avatar: "" };
  var prefsHydrating = false;
  var prefsMigrated = false;
  var prefsSaveTimer = null;
  try {
    var storedProfile = JSON.parse(window.localStorage.getItem("ela.profile") || "null");
    if (storedProfile && typeof storedProfile === "object") {
      profile.name = typeof storedProfile.name === "string" ? storedProfile.name : "";
      profile.avatar = typeof storedProfile.avatar === "string" ? storedProfile.avatar : "";
    }
  } catch (err) {
    /* ignore */
  }

  var sideNav, projectsEl, transcriptEl, scrollArea, inputEl, suggestEl, mainEl;
  var rsWorkspaceEl, rsFileListEl, rsPreviewEl, rsFilesCountEl;
  var rsTermOutputEl, rsTermInputEl, rsTermFormEl, rsTermCwdEl;
  var rsOpen = false;
  var rsTab = "files";
  var rsFiles = [];
  var rsSelected = "";
  var rsPreviewStamp = null;
  var rsFileContent = null;
  var artifactsTimer = null;
  var termBusy = false;
  var termHistory = [];
  var termHistoryIndex = 0;
  try {
    rsOpen = window.localStorage.getItem("ela.rightSidebar") === "1";
    var storedRightTab = window.localStorage.getItem("ela.rightTab");
    if (storedRightTab === "files" || storedRightTab === "terminal") rsTab = storedRightTab;
  } catch (err) {
    /* storage unavailable */
  }
  var COMMANDS = [
    ["/help", "显示命令列表"],
    ["/login", "选择端点并填写 API key"],
    ["/model", "拉取并切换模型"],
    ["/effort", "思考深度与 ultracode"],
    ["/permissions", "权限模式"],
    ["/goal", "单次目标：规划 → 执行 → 结果"],
    ["/new", "清空上下文并新建会话"],
    ["/compact", "总结历史，释放上下文"],
    ["/session", "会话与上下文信息"],
    ["/resume", "恢复历史会话"],
    ["/export", "导出为 Markdown"],
    ["/verbose", "展开 / 收起工具完整输出"],
    ["/cot", "展开 / 折叠思维链"],
    ["/status", "配置与状态"],
    ["/exit", "退出"],
  ];

  /* ------------------------------------------------------------ helpers */
  function presetMeta(id) {
    return (state.presets || []).find(function (p) { return p.id === id; }) || { id: id, name: id, description: "" };
  }
  function permissionMeta() {
    var mode = state.permission && state.permission.mode;
    return (state.permission_modes || []).find(function (m) { return m.id === mode; }) || { name: (state.permission && state.permission.label) || "—" };
  }
  function isHome() {
    return blocks.length === 0 && !state.busy;
  }
  function flattenSessions() {
    var list = [];
    (state.projects || []).forEach(function (project) {
      (project.sessions || []).forEach(function (session) {
        list.push(Object.assign({ projectName: project.name }, session));
      });
    });
    return list;
  }
  function sessionTitle() {
    var session = state.session;
    if (!session) return "新会话";
    var found = flattenSessions().find(function (item) { return item.id === session.id; });
    if (found && found.title) return found.title;
    var first = blocks.find(function (block) { return block.type === "user"; });
    if (first && first.text) {
      var text = String(first.text).replace(/\s+/g, " ").trim();
      return text.length > 48 ? text.slice(0, 47) + "…" : text;
    }
    return session.id || "新会话";
  }
  function isNearBottom() {
    return scrollArea.scrollHeight - scrollArea.scrollTop - scrollArea.clientHeight < 120;
  }
  function scrollToBottom() {
    scrollArea.scrollTop = scrollArea.scrollHeight;
  }
  function getProfile() {
    var displayName = String(profile.name || "").trim() || state.user || "你";
    return { name: profile.name || "", displayName: displayName, avatar: profile.avatar || "" };
  }
  function updateProfileUI() {
    var p = getProfile();
    var avatarEl = $("avatar");
    if (avatarEl) {
      avatarEl.textContent = p.avatar || String(p.displayName).charAt(0).toUpperCase() || "E";
      avatarEl.classList.toggle("emoji", Boolean(p.avatar));
    }
    var nameEl = $("account-name");
    if (nameEl) nameEl.textContent = p.displayName;
    var greeting = $("hero-greeting");
    if (greeting) greeting.textContent = "What's up next, " + p.displayName + "?";
  }
  function setProfile(patch) {
    if (patch && typeof patch.name === "string") profile.name = patch.name.slice(0, 48);
    if (patch && typeof patch.avatar === "string") profile.avatar = patch.avatar.slice(0, 8);
    try {
      window.localStorage.setItem("ela.profile", JSON.stringify(profile));
    } catch (err) {
      /* ignore */
    }
    updateProfileUI();
    schedulePreferencesSave();
    return getProfile();
  }
  function savePreferencesNow() {
    if (prefsHydrating) return;
    if (prefsSaveTimer) {
      window.clearTimeout(prefsSaveTimer);
      prefsSaveTimer = null;
    }
    post("/api/preferences", {
      theme: prefs.theme,
      palette: prefs.palette,
      name: profile.name || "",
      avatar: profile.avatar || "",
    });
  }
  function schedulePreferencesSave() {
    if (prefsHydrating) return;
    if (prefsSaveTimer) window.clearTimeout(prefsSaveTimer);
    prefsSaveTimer = window.setTimeout(function () {
      prefsSaveTimer = null;
      savePreferencesNow();
    }, 250);
  }
  function adoptPreferences(p) {
    if (!p || typeof p !== "object") return;
    var hasStored = Boolean(p.theme || p.palette);
    if (!hasStored) {
      // First run with an older config: seed config.json from current local prefs.
      if (!prefsMigrated) {
        prefsMigrated = true;
        window.setTimeout(function () { savePreferencesNow(); }, 0);
      }
      return;
    }
    prefsHydrating = true;
    var changed = false;
    if (p.theme && ["system", "light", "dark"].indexOf(p.theme) >= 0 && p.theme !== prefs.theme) {
      prefs.theme = p.theme;
      try { window.localStorage.setItem("ela.theme", prefs.theme); } catch (err) { /* ignore */ }
      changed = true;
    }
    if (p.palette && p.palette !== prefs.palette) {
      prefs.palette = p.palette;
      try { window.localStorage.setItem("ela.palette", prefs.palette); } catch (err) { /* ignore */ }
      changed = true;
    }
    if (typeof p.name === "string" && p.name !== profile.name) {
      profile.name = p.name.slice(0, 48);
      try { window.localStorage.setItem("ela.profile", JSON.stringify(profile)); } catch (err) { /* ignore */ }
      changed = true;
    }
    if (typeof p.avatar === "string" && p.avatar !== profile.avatar) {
      profile.avatar = p.avatar.slice(0, 8);
      try { window.localStorage.setItem("ela.profile", JSON.stringify(profile)); } catch (err) { /* ignore */ }
      changed = true;
    }
    if (changed) {
      applyTheme();
      updateProfileUI();
    }
    prefsHydrating = false;
  }

  /* ---------------------------------------------------------------- API */
  function api(path, options) {
    options = options || {};
    var opts = { method: options.method || "GET", headers: { "X-ELA-Token": token } };
    if (options.body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(options.body);
    }
    return fetch(path, opts).then(function (res) {
      return res.json().catch(function () { return { ok: false, error: "invalid response" }; }).then(function (data) {
        if (!res.ok && data && data.ok === undefined) data.ok = false;
        return data;
      });
    }).catch(function (err) {
      return { ok: false, error: String((err && err.message) || err) };
    });
  }
  function post(path, body) {
    return api(path, { method: "POST", body: body || {} });
  }

  /* -------------------------------------------------------------- theme */
  var mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
  function effectiveTheme() {
    if (prefs.theme === "system") return mediaQuery.matches ? "dark" : "light";
    return prefs.theme;
  }
  function applyTheme() {
    var root = document.documentElement;
    root.setAttribute("data-theme", effectiveTheme());
    root.setAttribute("data-palette", prefs.palette);
  }
  function setThemePref(value) {
    prefs.theme = value === "light" || value === "dark" ? value : "system";
    try { window.localStorage.setItem("ela.theme", prefs.theme); } catch (err) { /* ignore */ }
    applyTheme();
    savePreferencesNow();
  }
  function setPalette(value) {
    var valid = ["deepseek", "claude", "parchment", "forest", "dusk", "rose"];
    prefs.palette = valid.indexOf(value) >= 0 ? value : "deepseek";
    try { window.localStorage.setItem("ela.palette", prefs.palette); } catch (err) { /* ignore */ }
    applyTheme();
    savePreferencesNow();
  }
  if (mediaQuery.addEventListener) {
    mediaQuery.addEventListener("change", function () {
      if (prefs.theme === "system") applyTheme();
    });
  }

  /* ------------------------------------------------------------ sidebar */
  var NAV_ITEMS = [
    { id: "new", icon: "plus", label: "新会话" },
    { id: "search", icon: "search", label: "搜索", kbd: "Ctrl K" },
    { id: "model", icon: "box", label: "模型" },
    { id: "settings", icon: "settings", label: "设置" },
    { id: "more", icon: "dots", label: "更多" },
  ];
  function renderSideNav() {
    sideNav.innerHTML = NAV_ITEMS.map(function (item) {
      return (
        '<button class="nav-row" data-nav="' + item.id + '" title="' + esc(item.label) + '">' +
        icon(item.icon) +
        '<span class="nav-label">' + esc(item.label) + "</span>" +
        (item.kbd ? '<span class="kbd">' + item.kbd + "</span>" : "") +
        "</button>"
      );
    }).join("");
  }
  function renderSidebar() {
    var projects = state.projects || [];
    var activeId = state.session && state.session.id;
    var homeActive = !state.session && isHome();
    var html = "";
    projects.forEach(function (project) {
      var key = String(project.cwd || "").toLowerCase();
      var collapsed = collapsedProjects.has(key);
      html +=
        '<div class="project-group ' + (collapsed ? "collapsed" : "") + '">' +
        '<button class="project-row" data-toggle-project="' + esc(key) + '" title="' + esc(project.cwd) + '">' +
        '<span class="project-name">' + esc(project.name) + "</span>" +
        '<span class="project-count">' + (project.sessions ? project.sessions.length : "") + "</span>" +
        '<span class="chev">' + icon("chevron-down") + "</span></button>" +
        '<div class="project-sessions">';
      if (project.active) {
        html +=
          '<button class="session-row new-row ' + (homeActive ? "selected" : "") + '" data-new-session="1">' +
          '<span class="plus-ico">' + icon("plus") + '</span><span class="stitle">新会话</span></button>';
      }
      (project.sessions || []).slice(0, 15).forEach(function (session) {
        var selected = session.id === activeId;
        var running = selected && state.busy;
        html +=
          '<div class="session-row ' + (selected ? "selected" : "") + '" data-session-id="' + esc(session.id) + '" role="button" tabindex="0" title="' + esc(session.title + "\n" + session.cwd) + '">' +
          '<span class="stitle">' + esc(session.title) + "</span>" +
          (running
            ? '<span class="running-dot"></span>'
            : '<span class="stime">' + esc(UI.relativeTime(session.updated || session.created)) + "</span>") +
          '<span class="row-actions">' +
          '<button type="button" class="row-btn" data-archive-session="' + esc(session.id) + '" title="归档">' + icon("archive") + "</button>" +
          '<button type="button" class="row-btn danger" data-delete-session="' + esc(session.id) + '" title="删除">' + icon("trash") + "</button>" +
          "</span></div>";
      });
      if (!project.sessions || !project.sessions.length) {
        if (!project.active) html += '<div class="empty-project">暂无会话</div>';
      }
      html += "</div></div>";
    });
    if (!projects.length) {
      html = '<div class="empty-project" style="padding:10px 12px">还没有 CLI 会话记录</div>';
    }
    projectsEl.innerHTML = html;
  }

  /* ----------------------------------------------------------- top bar */
  function updateHeader() {
    $("session-title-text").textContent = sessionTitle();
    var preset = presetMeta(state.preset);
    $("top-mode-label").textContent = preset.name || state.preset;
    $("chip-preset-label").textContent = preset.name || state.preset;
    $("chip-workspace-label").textContent = state.workspace || UI.baseName(state.cwd) || "工作区";
    updateRightSidebarHeader();
  }

  /* ------------------------------------------------------ composer state */
  function updateComposerState() {
    var locked = Boolean(state.permission && state.permission.locked);
    var perm = permissionMeta();
    $("permission-label").textContent = locked ? "完全访问 · 已锁定" : perm.name || "权限";
    var permBtn = $("chip-permission");
    permBtn.classList.toggle("locked", locked);
    permBtn.title = locked ? "当前预设锁定为完全访问" : perm.description || "权限模式";
    var permIco = permBtn.querySelector(".perm-ico");
    if (permIco) permIco.innerHTML = icon(locked ? "lock" : "edit");

    $("model-label").textContent = state.model || "—";
    var effort = String(state.effort || "medium");
    $("effort-label").textContent = effort.charAt(0).toUpperCase() + effort.slice(1);
    var effortBtn = $("chip-effort");
    effortBtn.classList.remove("disabled");
    effortBtn.title = state.preset === "std" ? "思考深度与 ultracode" : "思考深度";

    var pct = Math.max(0, Math.min(100, Number(state.context_percent || 0)));
    $("ctx-label").textContent = pct + "%";
    $("ctx-arc").style.strokeDashoffset = String(47.1 * (1 - pct / 100));
    $("ctx-ring").title = "上下文占用 " + pct + "% · 点击查看明细";

    var home = isHome();
    inputEl.placeholder = home ? "描述任务或提出问题" : "输入 / 以使用命令";
    var sendBtn = $("send-btn");
    if (state.busy) {
      sendBtn.className = "send-btn stop";
      sendBtn.innerHTML = icon("stop");
      sendBtn.title = "停止";
      $("composer-hint").textContent = "生成中";
    } else {
      var hasText = inputEl.value.trim().length > 0;
      sendBtn.className = "send-btn" + (hasText ? "" : " ghost");
      sendBtn.innerHTML = icon("send");
      sendBtn.title = "发送";
      $("composer-hint").textContent = "";
    }
    $("account-sub").textContent = (state.logged_in ? "已登录" : "未登录") + (state.model ? " · " + state.model : "");
    $("avatar").classList.toggle("online", Boolean(state.logged_in));
    updateProfileUI();
    mainEl.classList.toggle("is-home", home);
  }

  /* ------------------------------------------------------------ home stats */
  function loadStats(range, force) {
    range = range || statsRange;
    if (!force && statsCache[range]) {
      renderStats(statsCache[range]);
      return Promise.resolve();
    }
    if (statsLoading) return Promise.resolve();
    statsLoading = true;
    return api("/api/stats?range=" + encodeURIComponent(range)).then(function (data) {
      statsLoading = false;
      if (!data || data.error) {
        $("fun-line").textContent = "读取 CLI 会话记录失败";
        return;
      }
      statsCache[range] = data;
      renderStats(data);
    });
  }
  function renderStats(data) {
    $("stat-sessions").textContent = data.sessions == null ? "—" : data.sessions;
    $("stat-messages").textContent = UI.formatCount(data.messages || 0);
    $("stat-tokens").textContent = data.tokens_display || UI.formatCount(data.tokens || 0);
    $("stat-days").textContent = data.active_days == null ? "—" : data.active_days;
    $("stat-peak").textContent = data.peak_hour || "—";
    $("stat-model").textContent = data.top_model || "—";
    $("fun-line").textContent = data.fun || "";
    var heat = data.heat || [];
    $("heat-grid").innerHTML = heat.map(function (cell) {
      var count = Number(cell.count || 0);
      var level = count === 0 ? 0 : count <= 2 ? 1 : count <= 5 ? 2 : count <= 10 ? 3 : 4;
      return '<div class="heat-cell" data-level="' + level + '" title="' + esc(cell.date + " · " + count + " 条消息") + '"></div>';
    }).join("");
    var models = data.models || [];
    var modelsEl = $("usage-models");
    if (!models.length) {
      modelsEl.innerHTML = '<div class="usage-empty">暂无模型使用记录。</div>';
    } else {
      var max = Math.max.apply(null, models.map(function (m) { return Number(m.tokens || 0); }).concat([1]));
      modelsEl.innerHTML = models.map(function (m) {
        var width = Math.max(4, Math.round((Number(m.tokens || 0) * 100) / max));
        return (
          '<div class="model-row"><span class="m-name" title="' + esc(m.model) + '">' + esc(m.model) + "</span>" +
          '<span class="model-bar"><i style="width:' + width + '%"></i></span>' +
          '<span class="m-meta">' + m.sessions + " 次 · " + UI.formatTokens(m.tokens || 0) + " tok · " + m.share + "%</span></div>"
        );
      }).join("");
    }
  }
  function invalidateStats() {
    statsCache = {};
    if (isHome()) loadStats(statsRange, true);
  }

  /* ----------------------------------------------------------- transcript */
  function toolMeta(block) {
    if (block.status === "running") return "运行中";
    var parts = [];
    if (block.elapsed != null) parts.push(UI.formatDuration(block.elapsed));
    if (block.ok === false) parts.push("失败");
    return parts.join(" · ");
  }
  function renderToolCard(block) {
    var running = block.status === "running";
    var failed = !running && block.ok === false;
    var expanded = expandedTools.has(block.id);
    var iconName = running ? "loader" : failed ? "error" : "check";
    var name = block.type === "terminal" ? "pwsh" : block.name || "tool";
    var summary = block.type === "terminal" ? block.command || "" : block.summary || "";
    var result = block.type === "terminal" ? block.output || "" : block.result || "";
    return (
      '<div class="tool-card ' + (block.type === "terminal" ? "terminal-card " : "") + (running ? "running" : "done") + (failed ? " failed" : "") + (expanded ? "" : " collapsed") + '" data-tool-id="' + block.id + '">' +
      '<button type="button" class="tool-head" data-toggle-tool="' + block.id + '">' +
      '<span class="tool-ico">' + icon(iconName) + "</span>" +
      '<span class="tool-name">' + esc(name) + "</span>" +
      '<span class="tool-summary">' + esc(summary) + "</span>" +
      '<span class="tool-meta">' + esc(toolMeta(block)) + "</span>" +
      '<span class="chev">' + icon("chevron-down") + "</span></button>" +
      '<div class="tool-body"><pre>' + esc(result || (running ? "" : "(no output)")) + "</pre></div></div>"
    );
  }
  function renderReasoning(block) {
    var collapsed = reasoningCollapsed.has(block.id);
    return (
      '<div class="reasoning ' + (collapsed ? "collapsed" : "") + '" data-block-id="' + block.id + '">' +
      '<button type="button" class="reasoning-head" data-toggle-reasoning="' + block.id + '">' +
      '<span class="chev">' + icon("chevron-down") + "</span>" +
      '<span class="r-label">思考过程</span>' +
      '<span class="r-meta">' + (block.text || "").length + " 字</span></button>" +
      '<div class="reasoning-body">' + esc(block.text || "") + "</div></div>"
    );
  }
  function renderGoal(block) {
    var tasks = block.tasks || [];
    var doneCount = tasks.filter(function (t) { return t.status === "done"; }).length;
    var html =
      '<div class="goal-card"><div class="goal-title">' + icon("spark") + "<span>" + esc(block.title || "Goal") + "</span></div>";
    if (!tasks.length) {
      html += '<div class="notice info" style="padding:2px 0"><span>正在生成任务清单…</span></div>';
    }
    tasks.forEach(function (task) {
      var mark = task.status === "running" ? "loader" : task.status === "done" ? "check" : task.status === "failed" ? "x" : "circle";
      html +=
        '<div class="goal-task ' + esc(task.status || "pending") + '">' +
        '<span class="g-mark">' + icon(mark) + "</span>" +
        '<span class="g-title">' + esc(task.title || "") +
        (task.summary ? '<span class="g-summary">' + esc(task.summary) + "</span>" : "") +
        "</span>" +
        (task.elapsed != null ? '<span class="g-elapsed">' + esc(UI.formatDuration(task.elapsed)) + "</span>" : "") +
        "</div>";
    });
    html += '<div class="goal-foot">' +
      (block.done ? (block.ok ? "目标完成" : "目标未完成") + " · " + doneCount + "/" + tasks.length + " 个任务" : "执行中 · " + doneCount + "/" + tasks.length + " 个任务") +
      "</div></div>";
    return html;
  }
  function renderBlock(block) {
    switch (block.type) {
      case "reasoning":
        return renderReasoning(block);
      case "assistant":
        return '<div class="assistant-block" data-block-id="' + block.id + '"><div class="md">' + MD.renderMarkdown(block.text || "") + "</div></div>";
      case "tool":
      case "terminal":
        return renderToolCard(block);
      case "goal":
        return renderGoal(block);
      case "notice":
        return (
          '<div class="notice ' + esc(block.level || "info") + '">' +
          '<span class="n-ico">' + icon(block.level === "error" ? "error" : block.level === "warn" ? "alert" : "info") + "</span>" +
          "<span>" + esc(block.text || "") + "</span></div>"
        );
      case "user":
        return "";
      default:
        return '<div class="notice info"><span class="n-ico">' + icon("info") + '</span><span>' + esc(block.text || JSON.stringify(block)) + "</span></div>";
    }
  }
  function renderTurnStatus(block) {
    var parts = [];
    if (block.ok) parts.push("已完成，用时 " + UI.formatDuration(block.elapsed));
    else parts.push("已中断");
    if (block.steps > 1) parts.push(block.steps + " 步");
    if (block.usage && (block.usage.prompt || block.usage.completion)) {
      parts.push(UI.formatTokens((block.usage.prompt || 0) + (block.usage.completion || 0)) + " tok");
    }
    var collapsed = turnCollapsed.has(block.id);
    return (
      '<div class="turn-group ' + (collapsed ? "collapsed" : "") + '" data-turn-group="' + block.id + '">' +
      '<button type="button" class="turn-status ' + (block.ok ? "" : "failed") + '" data-toggle-turn="' + block.id + '">' +
      "<span>" + esc(parts.join(" · ")) + '</span><span class="ts-chev">' + icon("chevron-down") + "</span></button>" +
      '<div class="turn-body">'
    );
  }
  function liveRowHtml() {
    if (!state.busy) return "";
    var label = "";
    var status = String(state.status || "");
    var known = { thinking: "正在思考…", "auto-review": "安全审查中…", compacting: "正在压缩上下文…", goal: "正在规划目标…" };
    if (known[status]) label = known[status];
    else if (status.startsWith("pwsh ")) label = "正在执行命令…";
    else if (status === "pwsh") label = "正在执行命令…";
    else if (/^(read|write|edit|search|task|askuser)\b/.test(status)) label = "正在调用工具…";
    else if (status) label = "正在处理…";
    if (!label) {
      var last = blocks[blocks.length - 1];
      if (!last || last.type === "user" || (last.type === "tool" && last.status !== "running")) label = "正在处理…";
    }
    if (!label) return "";
    return (
      '<div class="live-row"><span class="live-dots"><i></i><i></i><i></i></span>' +
      '<span class="live-label">' + esc(label) + "</span></div>"
    );
  }
  function renderTranscript(forceBottom) {
    var near = isNearBottom();
    var html = "";
    var i = 0;
    while (i < blocks.length) {
      var block = blocks[i];
      if (block.type === "user") {
        html += '<div class="user-row"><div class="user-bubble">' + esc(block.text || "") + "</div></div>";
        i++;
        continue;
      }
      if (block.type === "turn_status") {
        html += renderTurnStatus(block);
        i++;
        while (i < blocks.length && blocks[i].type !== "user" && blocks[i].type !== "turn_status") {
          html += renderBlock(blocks[i]);
          i++;
        }
        html += "</div></div>";
        continue;
      }
      html += '<div class="turn-group"><div class="turn-body">';
      while (i < blocks.length && blocks[i].type !== "user" && blocks[i].type !== "turn_status") {
        html += renderBlock(blocks[i]);
        i++;
      }
      html += "</div></div>";
    }
    html += liveRowHtml();
    transcriptEl.innerHTML = html;
    if (forceBottom || near) scrollToBottom();
  }
  function scheduleTranscriptRender() {
    if (renderHandle) return;
    renderHandle = window.requestAnimationFrame(function () {
      renderHandle = null;
      renderTranscript();
    });
  }
  function scheduleBlockRefresh(id) {
    appendPending.add(id);
    if (appendHandle) return;
    appendHandle = window.requestAnimationFrame(function () {
      appendHandle = null;
      var ids = Array.from(appendPending);
      appendPending.clear();
      var near = isNearBottom();
      ids.forEach(function (blockId) {
        var block = blocks.find(function (item) { return item.id === blockId; });
        if (!block) return;
        var el = transcriptEl.querySelector('[data-block-id="' + blockId + '"]');
        if (!el) {
          renderTranscript();
          return;
        }
        if (block.type === "assistant") {
          var md = el.querySelector(".md");
          if (md) md.innerHTML = MD.renderMarkdown(block.text || "");
        } else if (block.type === "reasoning") {
          var body = el.querySelector(".reasoning-body");
          if (body) body.textContent = block.text || "";
          var meta = el.querySelector(".r-meta");
          if (meta) meta.textContent = (block.text || "").length + " 字";
        }
      });
      if (near) scrollToBottom();
    });
  }

  function afterBlocksChanged() {
    var nowHome = isHome();
    renderTranscript();
    updateComposerState();
    if (lastHome !== null && lastHome !== nowHome) {
      renderSidebar();
      if (nowHome) loadStats(statsRange, true);
    } else if (!lastHome && isHome()) {
      loadStats(statsRange, true);
    }
    lastHome = nowHome;
  }

  function renderAll() {
    updateHeader();
    renderSidebar();
    updateComposerState();
    renderTranscript(true);
    lastHome = isHome();
    if (lastHome) loadStats(statsRange, true);
  }

  function applySnapshot(snapshot) {
    if (!snapshot || typeof snapshot !== "object") return;
    Object.assign(state, snapshot);
    blocks = Array.isArray(snapshot.blocks) ? snapshot.blocks.slice() : [];
    state.blocks = undefined;
    adoptPreferences(snapshot.preferences);
    renderAll();
  }
  function applyPatch(patch) {
    if (!patch) return;
    if (patch.permission) {
      state.permission = Object.assign({}, state.permission || {}, patch.permission);
    }
    var rest = Object.assign({}, patch);
    delete rest.permission;
    delete rest.blocks;
    Object.assign(state, rest);
    updateHeader();
    updateComposerState();
    if ("session" in patch) renderSidebar();
    if (patch.busy !== undefined) {
      scheduleTranscriptRender();
      scheduleArtifactsRefresh();
    }
  }

  /* --------------------------------------------------------------- actions */
  async function newSession() {
    var res = await post("/api/new", {});
    if (!res || res.ok === false) {
      UI.toast((res && res.error) || "无法新建会话", "error");
      return;
    }
    if (res.state) applySnapshot(res.state);
  }
  async function openSession(id) {
    if (state.busy) {
      UI.toast("正在运行，请先停止当前任务", "info");
      return;
    }
    var res = await post("/api/open", { id: id });
    if (!res || res.ok === false) UI.toast((res && res.error) || "打开会话失败", "error");
  }
  async function archiveSession(id) {
    if (state.busy) {
      UI.toast("正在运行，请先停止当前任务", "info");
      return;
    }
    var res = await post("/api/archive", { id: id });
    if (!res || res.ok === false) {
      UI.toast((res && res.error) || "归档失败", "error");
      return;
    }
    UI.toast("已归档，可在 设置 → 归档记录 中恢复", "success", 2000);
  }
  async function confirmDeleteSession(id) {
    if (state.busy) {
      UI.toast("正在运行，请先停止当前任务", "info");
      return;
    }
    var session = flattenSessions().find(function (item) { return item.id === id; });
    var title = (session && session.title) || id;
    var ok = await OV.openConfirm(app, {
      title: "删除会话",
      message: "确定永久删除「" + title + "」？此操作不可恢复。",
      confirmText: "删除",
      danger: true,
    });
    if (!ok) return;
    var res = await post("/api/delete", { id: id });
    if (!res || res.ok === false) {
      UI.toast((res && res.error) || "删除失败", "error");
      return;
    }
    UI.toast("会话已删除", "success", 1600);
  }
  async function selectPreset(presetId) {
    var meta = presetMeta(presetId);
    var res = await post("/api/preset", { preset: presetId });
    if (!res || res.ok === false) UI.toast((res && res.error) || "切换预设失败", "error");
    else UI.toast("已切换到 " + (meta.name || presetId), "success", 1600);
  }
  async function selectPermission(mode) {
    var res = await post("/api/permission", { mode: mode });
    if (!res || res.ok === false) UI.toast((res && res.error) || "切换权限失败", "error");
  }
  async function setEffort(effort, ultracode) {
    var payload = {};
    if (effort !== null && effort !== undefined) payload.effort = effort;
    if (ultracode !== null && ultracode !== undefined) payload.ultracode = Boolean(ultracode);
    var res = await post("/api/effort", payload);
    if (!res || res.ok === false) UI.toast((res && res.error) || "设置失败", "error");
    return res;
  }
  async function pickModel(model, persist) {
    if (persist === undefined) persist = true;
    var res = await post("/api/model", { model: model, persist: Boolean(persist) });
    if (!res || res.ok === false) {
      UI.toast((res && res.error) || "切换模型失败", "error");
      return;
    }
    UI.toast("模型 → " + model + (persist ? "（已保存）" : "（本次会话）"), "success", 1800);
  }
  async function openWorkspace(path) {
    var res = await post("/api/workspace", { path: path });
    if (!res || res.ok === false) {
      UI.toast((res && res.error) || "切换工作区失败", "error");
      return;
    }
    UI.toast("工作区 → " + UI.baseName(path), "success", 1600);
    if (res.state) applySnapshot(res.state);
  }
  async function refreshSessions(showToast) {
    var res = await api("/api/sessions");
    if (res && res.projects) {
      state.projects = res.projects;
      if (res.cwd) {
        state.cwd = res.cwd;
        state.workspace = UI.baseName(res.cwd);
      }
      renderSidebar();
      updateHeader();
      updateComposerState();
      statsCache = {};
    }
    if (showToast) UI.toast("会话记录已刷新", "success", 1400);
  }

  /* --------------------------------------------------------- right sidebar */
  function formatBytes(value) {
    var n = Number(value || 0);
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(n < 10240 ? 1 : 0).replace(/\.0$/, "") + " KB";
    return (n / (1024 * 1024)).toFixed(1).replace(/\.0$/, "") + " MB";
  }
  function updateRightSidebarHeader() {
    var label = state.workspace || UI.baseName(state.cwd) || "";
    if (rsWorkspaceEl) {
      rsWorkspaceEl.textContent = label;
      rsWorkspaceEl.title = state.cwd || "";
    }
    if (rsTermCwdEl) {
      rsTermCwdEl.textContent = label;
      rsTermCwdEl.title = state.cwd || "";
    }
    if (rsTermOutputEl && !rsTermOutputEl.querySelector(".rs-term-entry")) renderTerminalEmpty();
  }
  function applyRightSidebar(fetchNow) {
    $("app").classList.toggle("right-sidebar-open", rsOpen);
    var btn = $("btn-sidebar");
    if (btn) {
      btn.classList.toggle("active", rsOpen);
      btn.setAttribute("aria-pressed", rsOpen ? "true" : "false");
      btn.title = rsOpen ? "收起右侧栏" : "展开右侧栏";
    }
    try { window.localStorage.setItem("ela.rightSidebar", rsOpen ? "1" : "0"); } catch (err) { /* ignore */ }
    if (rsOpen && fetchNow !== false) {
      if (rsTab === "files") loadArtifacts();
      else updateRightSidebarHeader();
    }
  }
  function toggleRightSidebar() {
    rsOpen = !rsOpen;
    applyRightSidebar();
    if (rsOpen && rsTab === "terminal") rsTermInputEl.focus();
  }
  function setRightTab(tab, skipFetch) {
    rsTab = tab === "terminal" ? "terminal" : "files";
    document.querySelectorAll("[data-rs-tab]").forEach(function (btn) {
      var active = btn.getAttribute("data-rs-tab") === rsTab;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-selected", active ? "true" : "false");
    });
    $("rs-files-pane").classList.toggle("hidden", rsTab !== "files");
    $("rs-terminal-pane").classList.toggle("hidden", rsTab !== "terminal");
    try { window.localStorage.setItem("ela.rightTab", rsTab); } catch (err) { /* ignore */ }
    if (skipFetch) return;
    if (rsTab === "files") loadArtifacts();
    else {
      updateRightSidebarHeader();
      rsTermInputEl.focus();
    }
  }
  function scheduleArtifactsRefresh() {
    if (!rsOpen) return;
    if (artifactsTimer) return;
    artifactsTimer = window.setTimeout(function () {
      artifactsTimer = null;
      if (rsOpen && rsTab === "files") loadArtifacts();
    }, 300);
  }
  function loadArtifacts() {
    return api("/api/files").then(function (data) {
      if (!data || data.ok === false || !Array.isArray(data.files)) {
        rsFileListEl.innerHTML = '<div class="rs-empty">' + esc((data && data.error) || "读取文件列表失败") + "</div>";
        return;
      }
      rsFiles = data.files;
      if (rsSelected && !rsFiles.some(function (file) { return file.path === rsSelected; })) {
        rsSelected = "";
        rsPreviewStamp = null;
        rsFileContent = null;
      }
      renderArtifacts();
      var selectedEntry = rsFiles.find(function (file) { return file.path === rsSelected; });
      if (rsSelected && selectedEntry && !selectedEntry.exists) {
        rsFileContent = null;
        rsPreviewStamp = null;
        renderPreviewError(rsSelected, "文件已不存在");
      } else if (rsSelected && selectedEntry && selectedEntry.updated !== rsPreviewStamp) {
        rsPreviewStamp = selectedEntry.updated;
        refreshArtifactPreview(rsSelected);
      }
      if (!rsFiles.length) {
        rsSelected = "";
        rsPreviewStamp = null;
        rsFileContent = null;
        renderPreviewPlaceholder("当前会话还没有模型产出的文件");
      } else if (!rsSelected) {
        if (rsFiles[0].exists) openArtifact(rsFiles[0].path);
        else renderPreviewPlaceholder("点击上方文件查看内容");
      }
    });
  }
  function renderArtifacts() {
    rsFilesCountEl.textContent = rsFiles.length ? rsFiles.length + " 个" : "";
    if (!rsFiles.length) {
      rsFileListEl.innerHTML = '<div class="rs-empty">当前会话还没有模型产出的文件。<br>模型通过 write / edit 创建或修改的文件会显示在这里。</div>';
      return;
    }
    rsFileListEl.innerHTML = rsFiles.map(function (file) {
      var active = file.path === rsSelected;
      var badge = file.action === "edit" ? "编辑" : "写入";
      var meta = [];
      if (file.exists) {
        if (file.lines) meta.push(file.lines + " 行");
        if (file.updated) meta.push(UI.relativeTime(new Date(file.updated * 1000).toISOString()));
      } else {
        meta.push("文件已不存在");
      }
      return (
        '<button type="button" class="rs-file-row ' + (active ? "active " : "") + (file.exists ? "" : "missing") + '" data-rs-file="' + esc(file.path) + '" title="' + esc(file.path) + '">' +
        '<span class="rs-file-ico">' + icon("file") + "</span>" +
        '<span class="rs-file-text"><span class="rs-file-path">' + esc(file.path) + "</span>" +
        '<span class="rs-file-meta">' + esc(meta.join(" · ")) + "</span></span>" +
        '<span class="rs-file-badge ' + esc(file.action) + '">' + badge + "</span></button>"
      );
    }).join("");
  }
  function renderPreviewPlaceholder(text) {
    rsPreviewEl.innerHTML =
      '<div class="rs-preview-empty"><span class="rs-preview-empty-ico">' +
      icon("file") + "</span><span>" + esc(text) + "</span></div>";
  }
  function previewHead(path, extra) {
    return (
      '<div class="rs-preview-head"><span class="rs-preview-path" title="' + esc(path) + '">' + esc(path) + "</span>" +
      (extra || "") + "</div>"
    );
  }
  function renderPreviewLoading(path) {
    rsPreviewEl.innerHTML = previewHead(path) + '<div class="rs-preview-loading">读取中…</div>';
  }
  function renderPreviewError(path, message) {
    rsPreviewEl.innerHTML = previewHead(path) + '<div class="rs-preview-loading">' + esc(message) + "</div>";
  }
  function renderPreviewFile(data) {
    rsFileContent = data;
    var meta = [];
    if (data.lines) meta.push(data.lines + " 行");
    if (data.size != null) meta.push(formatBytes(data.size));
    rsPreviewEl.innerHTML =
      previewHead(
        data.path,
        '<span class="rs-preview-meta">' + esc(meta.join(" · ")) + "</span>" +
          '<button type="button" class="icon-btn sm" data-copy-artifact title="复制文件内容">' + icon("copy") + "</button>"
      ) +
      (data.truncated ? '<div class="rs-preview-note">文件较大，仅预览前部分内容</div>' : "") +
      '<pre class="rs-preview-code"><code>' + esc(data.content || "") + "</code></pre>";
  }
  function refreshArtifactPreview(path) {
    api("/api/file?path=" + encodeURIComponent(path)).then(function (data) {
      if (rsSelected !== path) return;
      if (!data || data.ok === false) {
        rsFileContent = null;
        renderPreviewError(path, (data && data.error) || "读取失败");
        return;
      }
      renderPreviewFile(data);
    });
  }
  function openArtifact(path) {
    rsSelected = String(path || "");
    var current = rsFiles.find(function (file) { return file.path === rsSelected; });
    rsPreviewStamp = current ? current.updated : null;
    renderArtifacts();
    renderPreviewLoading(rsSelected);
    refreshArtifactPreview(rsSelected);
  }
  function termScroll() {
    rsTermOutputEl.scrollTop = rsTermOutputEl.scrollHeight;
  }
  function renderTerminalEmpty() {
    rsTermOutputEl.innerHTML =
      '<div class="rs-term-empty">在工作区 <code>' + esc(state.cwd || "—") + "</code> 中运行 PowerShell 命令。<br>Enter 执行，↑ / ↓ 翻阅历史。</div>";
  }
  function setTerminalBusy(busy) {
    termBusy = Boolean(busy);
    $("rs-term-run").classList.toggle("hidden", termBusy);
    $("rs-term-stop").classList.toggle("hidden", !termBusy);
    rsTermInputEl.disabled = termBusy;
  }
  async function runTerminalCommand(command) {
    var text = String(command || "").trim();
    if (!text || termBusy) return;
    rsTermInputEl.value = "";
    if (termHistory[termHistory.length - 1] !== text) termHistory.push(text);
    termHistoryIndex = termHistory.length;
    var empty = rsTermOutputEl.querySelector(".rs-term-empty");
    if (empty) rsTermOutputEl.innerHTML = "";
    var entry = document.createElement("div");
    entry.className = "rs-term-entry running";
    entry.innerHTML =
      '<div class="rs-term-cmd"><span class="rs-term-ps">&gt;</span><span class="rs-term-cmd-text"></span><span class="rs-term-elapsed"></span></div>' +
      '<pre class="rs-term-out">运行中…</pre>';
    entry.querySelector(".rs-term-cmd-text").textContent = text;
    rsTermOutputEl.appendChild(entry);
    termScroll();
    setTerminalBusy(true);
    var res = await post("/api/terminal", { command: text });
    entry.classList.remove("running");
    var outEl = entry.querySelector(".rs-term-out");
    var elapsedEl = entry.querySelector(".rs-term-elapsed");
    if (!res || res.ok === false) {
      entry.classList.add("failed");
      outEl.textContent = (res && res.error) || "执行失败";
    } else {
      if (res.exit_ok === false) entry.classList.add("failed");
      var output = String(res.output || "");
      if (res.exit_ok && /\nexit 0\s*$/.test(output)) output = output.replace(/\nexit 0\s*$/, "");
      outEl.textContent = output || "(无输出)";
      if (res.elapsed != null) elapsedEl.textContent = UI.formatDuration(res.elapsed);
    }
    setTerminalBusy(false);
    termScroll();
    rsTermInputEl.focus();
  }

  /* ------------------------------------------------------------- modals */
  function maybeShowBlocking() {
    if (UI.modalOpen()) return;
    if (approvalQueue.length) {
      var request = approvalQueue.shift();
      OV.openApproval(app, request, async function (allow) {
        var res = await post("/api/approval", { id: request.id, allow: Boolean(allow) });
        UI.closeModal();
        if (!res || res.ok === false) UI.toast("授权请求已过期", "info");
      });
      return;
    }
    if (askQueue.length) {
      var question = askQueue.shift();
      OV.openAskUser(app, question, async function (answer) {
        var res = await post("/api/askuser", { id: question.id, answer: answer });
        UI.closeModal();
        if (!res || res.ok === false) UI.toast("问题已过期", "info");
      });
    }
  }

  /* ------------------------------------------------------------ composer */
  function resizeInput() {
    inputEl.style.height = "auto";
    var value = inputEl.value;
    if (!value) {
      inputEl.style.height = "";
      updateComposerState();
      return;
    }
    inputEl.style.height = Math.min(inputEl.scrollHeight, 200) + "px";
    updateComposerState();
  }
  function hideSuggest() {
    suggestOpen = false;
    suggestEl.classList.add("hidden");
    suggestEl.innerHTML = "";
  }
  function renderSuggest() {
    suggestEl.innerHTML = suggestItems.map(function (item, index) {
      return (
        '<button type="button" class="suggest-row ' + (index === suggestIndex ? "active" : "") + '" data-suggest-index="' + index + '">' +
        "<code>" + esc(item[0]) + "</code><span>" + esc(item[1]) + "</span></button>"
      );
    }).join("");
  }
  function showSuggest() {
    var value = inputEl.value;
    if (!value.startsWith("/") || value.indexOf(" ") >= 0 || value.indexOf("\n") >= 0) {
      hideSuggest();
      return;
    }
    var query = value.toLowerCase();
    suggestItems = COMMANDS.filter(function (item) { return item[0].startsWith(query); });
    if (!suggestItems.length) {
      hideSuggest();
      return;
    }
    if (!suggestOpen) suggestIndex = 0;
    if (suggestIndex >= suggestItems.length) suggestIndex = 0;
    suggestOpen = true;
    suggestEl.classList.remove("hidden");
    renderSuggest();
  }
  function applySuggest(index) {
    var item = suggestItems[index];
    if (!item) return;
    inputEl.value = item[0] + " ";
    hideSuggest();
    resizeInput();
    inputEl.focus();
  }
  async function submitInput() {
    var text = inputEl.value.trim();
    if (!text) return;
    if (state.busy) {
      UI.toast("正在运行，请先停止当前任务", "info");
      return;
    }
    inputEl.value = "";
    hideSuggest();
    resizeInput();
    var res = await post("/api/send", { text: text });
    if (!res || res.ok === false) {
      if (!inputEl.value.trim()) {
        inputEl.value = text;
        resizeInput();
      }
      UI.toast((res && res.error) || "发送失败", "error");
      return;
    }
    if (res.action === "login") OV.openLogin(app);
    else if (res.action === "model_picker") OV.openModelPickerModal(app);
    else if (res.action === "effort_picker") OV.openEffortPicker(app, $("chip-effort"));
  }
  async function stopTurn() {
    await post("/api/cancel", {});
  }

  function menuRow(iconName, label, hint, onClick) {
    var btn = document.createElement("button");
    btn.className = "pop-option";
    btn.innerHTML =
      '<span class="pop-check">' + icon(iconName) + '</span><span class="pop-body"><span class="pop-name">' +
      esc(label) + "</span>" +
      (hint ? '<span class="pop-hint">' + esc(hint) + "</span>" : "") + "</span>";
    btn.addEventListener("click", onClick);
    return btn;
  }
  function openSessionMenu(anchor) {
    UI.openPopover(anchor, function (el, close) {
      var head = document.createElement("div");
      head.className = "popover-title";
      head.textContent = "当前会话";
      el.appendChild(head);
      var session = state.session;
      if (session) {
        el.appendChild(menuRow("copy", "复制会话 ID", session.id, function () {
          close();
          UI.copyText(session.id, "已复制会话 ID");
        }));
        el.appendChild(menuRow("file", "会话信息", "/session", function () {
          close();
          post("/api/send", { text: "/session" });
        }));
        el.appendChild(menuRow("download", "导出 Markdown", "/export", function () {
          close();
          post("/api/send", { text: "/export" });
        }));
        el.appendChild(menuRow("box", "压缩上下文", "/compact", function () {
          close();
          post("/api/send", { text: "/compact" });
        }));
        el.appendChild(menuRow("archive", "归档当前会话", "移到 设置 → 归档记录", function () {
          close();
          archiveSession(session.id);
        }));
        el.appendChild(menuRow("trash", "删除当前会话", "永久删除，不可恢复", function () {
          close();
          confirmDeleteSession(session.id);
        }));
        var sep = document.createElement("div");
        sep.className = "pop-sep";
        el.appendChild(sep);
      }
      el.appendChild(menuRow("plus", "新建会话", "清空上下文", function () {
        close();
        newSession();
      }));
      el.appendChild(menuRow("search", "搜索 CLI 会话", "Ctrl K", function () {
        close();
        OV.openSearch(app);
      }));
    }, { placement: "below", align: "left" });
  }

  /* --------------------------------------------------------------- events */
  function bindEvents() {
    $("brand-btn").addEventListener("click", function () {
      if ($("app").classList.contains("sidebar-collapsed")) {
        $("app").classList.remove("sidebar-collapsed");
      }
    });
    function toggleSidebar() {
      $("app").classList.toggle("sidebar-collapsed");
    }
    $("sidebar-toggle").addEventListener("click", toggleSidebar);
    $("btn-sidebar").addEventListener("click", toggleRightSidebar);

    document.querySelectorAll("[data-rs-tab]").forEach(function (btn) {
      btn.addEventListener("click", function () { setRightTab(btn.getAttribute("data-rs-tab")); });
    });
    $("rs-files-refresh").addEventListener("click", function () { loadArtifacts(); });
    rsFileListEl.addEventListener("click", function (event) {
      var row = event.target.closest("[data-rs-file]");
      if (row) openArtifact(row.getAttribute("data-rs-file"));
    });
    rsPreviewEl.addEventListener("click", function (event) {
      if (!event.target.closest("[data-copy-artifact]")) return;
      UI.copyText((rsFileContent && rsFileContent.content) || "", "已复制文件内容");
    });
    rsTermFormEl.addEventListener("submit", function (event) {
      event.preventDefault();
      runTerminalCommand(rsTermInputEl.value);
    });
    rsTermInputEl.addEventListener("keydown", function (event) {
      if (event.isComposing || event.keyCode === 229) return;
      if (event.key === "ArrowUp") {
        if (!termHistory.length) return;
        event.preventDefault();
        termHistoryIndex = Math.max(0, termHistoryIndex - 1);
        rsTermInputEl.value = termHistory[termHistoryIndex] || "";
        return;
      }
      if (event.key === "ArrowDown") {
        if (!termHistory.length) return;
        event.preventDefault();
        termHistoryIndex = Math.min(termHistory.length, termHistoryIndex + 1);
        rsTermInputEl.value = termHistoryIndex >= termHistory.length ? "" : termHistory[termHistoryIndex];
      }
    });
    $("rs-term-clear").addEventListener("click", function () {
      renderTerminalEmpty();
      rsTermInputEl.focus();
    });
    $("rs-term-stop").addEventListener("click", function () {
      post("/api/terminal/cancel", {});
    });

    sideNav.addEventListener("click", function (event) {
      var row = event.target.closest("[data-nav]");
      if (!row) return;
      var id = row.getAttribute("data-nav");
      if (id === "new") newSession();
      else if (id === "search") OV.openSearch(app);
      else if (id === "model") OV.openModelPicker(app, row);
      else if (id === "settings") OV.openSettings(app, { tab: "appearance" });
      else if (id === "more") OV.openMoreMenu(app, row);
    });

    projectsEl.addEventListener("click", function (event) {
      var archiveBtn = event.target.closest("[data-archive-session]");
      if (archiveBtn) {
        event.stopPropagation();
        archiveSession(archiveBtn.getAttribute("data-archive-session"));
        return;
      }
      var deleteBtn = event.target.closest("[data-delete-session]");
      if (deleteBtn) {
        event.stopPropagation();
        confirmDeleteSession(deleteBtn.getAttribute("data-delete-session"));
        return;
      }
      var toggle = event.target.closest("[data-toggle-project]");
      if (toggle) {
        var key = toggle.getAttribute("data-toggle-project");
        if (collapsedProjects.has(key)) collapsedProjects.delete(key);
        else collapsedProjects.add(key);
        renderSidebar();
        return;
      }
      if (event.target.closest("[data-new-session]")) {
        newSession();
        return;
      }
      var row = event.target.closest("[data-session-id]");
      if (row) openSession(row.getAttribute("data-session-id"));
    });
    projectsEl.addEventListener("keydown", function (event) {
      if (event.key !== "Enter" && event.key !== " ") return;
      var row = event.target.closest(".session-row[data-session-id]");
      if (!row || event.target !== row) return;
      event.preventDefault();
      openSession(row.getAttribute("data-session-id"));
    });

    $("ws-refresh").addEventListener("click", function () { refreshSessions(true); });
    $("ws-collapse").addEventListener("click", function () {
      var keys = (state.projects || []).map(function (p) { return String(p.cwd || "").toLowerCase(); });
      var allCollapsed = keys.length > 0 && keys.every(function (key) { return collapsedProjects.has(key); });
      if (allCollapsed) {
        keys.forEach(function (key) { collapsedProjects.delete(key); });
      } else {
        keys.forEach(function (key) { collapsedProjects.add(key); });
      }
      renderSidebar();
    });
    $("ws-add").addEventListener("click", function () { OV.openWorkspacePicker(app, $("ws-add")); });
    $("account-btn").addEventListener("click", function () { OV.openSettings(app, { tab: "profile" }); });
    $("hero-edit").addEventListener("click", function () { OV.openSettings(app, { tab: "profile" }); });

    $("session-title-btn").addEventListener("click", function () { openSessionMenu($("session-title-btn")); });
    $("top-mode").addEventListener("click", function () { OV.openPresetPicker(app, $("top-mode")); });
    $("btn-theme").addEventListener("click", function () {
      setThemePref(effectiveTheme() === "dark" ? "light" : "dark");
    });
    $("btn-export").addEventListener("click", function () {
      if (!state.session) {
        UI.toast("还没有活动会话可导出", "info");
        return;
      }
      post("/api/send", { text: "/export" });
    });

    $("chip-workspace").addEventListener("click", function () { OV.openWorkspacePicker(app, $("chip-workspace")); });
    $("chip-preset").addEventListener("click", function () { OV.openPresetPicker(app, $("chip-preset")); });
    $("chip-permission").addEventListener("click", function () { OV.openPermissionPicker(app, $("chip-permission")); });
    $("chip-model").addEventListener("click", function () { OV.openModelPicker(app, $("chip-model")); });
    $("chip-effort").addEventListener("click", function () { OV.openEffortPicker(app, $("chip-effort")); });
    $("ctx-ring").addEventListener("click", function () { OV.openContextPopover(app, $("ctx-ring")); });
    $("btn-more").addEventListener("click", function () { OV.openMoreMenu(app, $("btn-more")); });

    $("send-btn").addEventListener("click", function () {
      if (state.busy) stopTurn();
      else submitInput();
    });
    $("btn-slash").addEventListener("click", function () {
      if (!inputEl.value.startsWith("/")) inputEl.value = "/";
      inputEl.focus();
      suggestOpen = false;
      showSuggest();
      resizeInput();
    });

    inputEl.addEventListener("input", function () {
      resizeInput();
      showSuggest();
    });
    inputEl.addEventListener("keydown", function (event) {
      if (event.isComposing || event.keyCode === 229) return;
      if (suggestOpen) {
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          event.preventDefault();
          suggestIndex = (suggestIndex + (event.key === "ArrowDown" ? 1 : -1) + suggestItems.length) % suggestItems.length;
          renderSuggest();
          return;
        }
        if (event.key === "Tab") {
          event.preventDefault();
          applySuggest(suggestIndex);
          return;
        }
        if (event.key === "Enter" && !event.shiftKey && inputEl.value.trim().indexOf(" ") < 0) {
          event.preventDefault();
          applySuggest(suggestIndex);
          return;
        }
        if (event.key === "Escape") {
          event.preventDefault();
          hideSuggest();
          return;
        }
      }
      if (event.key === "Enter" && !event.shiftKey && !event.altKey) {
        event.preventDefault();
        suggestOpen = false;
        submitInput();
      }
    });
    suggestEl.addEventListener("click", function (event) {
      var row = event.target.closest("[data-suggest-index]");
      if (!row) return;
      applySuggest(Number(row.getAttribute("data-suggest-index")));
    });

    var chatView = $("chat-view");
    chatView.addEventListener("click", function (event) {
      var copyBtn = event.target.closest("[data-copy-code]");
      if (copyBtn) {
        var card = copyBtn.closest(".code-card");
        var code = card ? card.querySelector(".code-pre code") : null;
        UI.copyText(code ? code.textContent : "", "已复制代码");
        return;
      }
      var toolToggle = event.target.closest("[data-toggle-tool]");
      if (toolToggle) {
        var toolId = toolToggle.getAttribute("data-toggle-tool");
        if (expandedTools.has(toolId)) expandedTools.delete(toolId);
        else expandedTools.add(toolId);
        chatView.querySelectorAll('[data-tool-id="' + toolId + '"]').forEach(function (card) {
          card.classList.toggle("collapsed", !expandedTools.has(toolId));
        });
        return;
      }
      var reasoningToggle = event.target.closest("[data-toggle-reasoning]");
      if (reasoningToggle) {
        var rid = reasoningToggle.getAttribute("data-toggle-reasoning");
        if (reasoningCollapsed.has(rid)) reasoningCollapsed.delete(rid);
        else reasoningCollapsed.add(rid);
        var wrap = reasoningToggle.closest(".reasoning");
        if (wrap) wrap.classList.toggle("collapsed", reasoningCollapsed.has(rid));
        return;
      }
      var turnToggle = event.target.closest("[data-toggle-turn]");
      if (turnToggle) {
        var tid = turnToggle.getAttribute("data-toggle-turn");
        if (turnCollapsed.has(tid)) turnCollapsed.delete(tid);
        else turnCollapsed.add(tid);
        var group = turnToggle.closest(".turn-group");
        if (group) group.classList.toggle("collapsed", turnCollapsed.has(tid));
      }
    });

    document.querySelectorAll("[data-usage-tab]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        usageTab = btn.getAttribute("data-usage-tab");
        document.querySelectorAll("[data-usage-tab]").forEach(function (b) {
          b.classList.toggle("active", b === btn);
        });
        $("usage-overview").classList.toggle("hidden", usageTab !== "overview");
        $("usage-models").classList.toggle("hidden", usageTab !== "models");
      });
    });
    document.querySelectorAll("[data-range]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        statsRange = btn.getAttribute("data-range");
        document.querySelectorAll("[data-range]").forEach(function (b) {
          b.classList.toggle("active", b === btn);
        });
        loadStats(statsRange, false);
      });
    });

    document.addEventListener("keydown", function (event) {
      if ((event.ctrlKey || event.metaKey) && (event.key === "k" || event.key === "K")) {
        event.preventDefault();
        if (UI.modalOpen()) return;
        OV.closePopover();
        OV.openSearch(app);
      }
    });

    var focusTimer = null;
    window.addEventListener("focus", function () {
      if (focusTimer) window.clearTimeout(focusTimer);
      focusTimer = window.setTimeout(function () {
        refreshSessions(false);
        if (isHome()) loadStats(statsRange, true);
      }, 350);
    });
  }

  /* -------------------------------------------------------------- SSE */
  function connectEvents() {
    var source = new EventSource("/api/events?token=" + encodeURIComponent(token));
    function parse(event) {
      try { return JSON.parse(event.data); } catch (err) { return null; }
    }
    source.addEventListener("state", function (event) {
      var data = parse(event);
      if (data) applySnapshot(data);
    });
    source.addEventListener("patch", function (event) {
      var data = parse(event);
      if (data) applyPatch(data);
    });
    source.addEventListener("sessions", function (event) {
      var data = parse(event);
      if (!data) return;
      state.projects = data.projects || [];
      if (data.cwd) {
        state.cwd = data.cwd;
        state.workspace = UI.baseName(data.cwd);
      }
      renderSidebar();
      updateHeader();
      updateComposerState();
      statsCache = {};
      if (isHome()) loadStats(statsRange, true);
    });
    source.addEventListener("status", function (event) {
      var data = parse(event);
      if (!data) return;
      state.busy = Boolean(data.busy);
      state.status = data.label || "";
      updateComposerState();
      scheduleTranscriptRender();
    });
    source.addEventListener("blocks.replace", function (event) {
      var data = parse(event);
      if (!data) return;
      blocks = data.blocks || [];
      afterBlocksChanged();
      renderSidebar();
      rsSelected = "";
      rsPreviewStamp = null;
      rsFileContent = null;
      if (rsOpen && rsTab === "files") loadArtifacts();
    });
    source.addEventListener("block.add", function (event) {
      var data = parse(event);
      if (!data || !data.block) return;
      blocks.push(data.block);
      afterBlocksChanged();
      scheduleArtifactsRefresh();
    });
    source.addEventListener("block.insert", function (event) {
      var data = parse(event);
      if (!data || !data.block) return;
      var index = Math.max(0, Math.min(Number(data.index || 0), blocks.length));
      blocks.splice(index, 0, data.block);
      afterBlocksChanged();
    });
    source.addEventListener("block.update", function (event) {
      var data = parse(event);
      if (!data) return;
      var block = blocks.find(function (item) { return item.id === data.id; });
      if (!block) return;
      Object.assign(block, data.patch || {});
      afterBlocksChanged();
      scheduleArtifactsRefresh();
    });
    source.addEventListener("block.append", function (event) {
      var data = parse(event);
      if (!data) return;
      var block = blocks.find(function (item) { return item.id === data.id; });
      if (!block) return;
      block[data.field] = String(block[data.field] || "") + String(data.delta || "");
      scheduleBlockRefresh(data.id);
    });
    source.addEventListener("approval.request", function (event) {
      var data = parse(event);
      if (!data) return;
      approvalQueue.push(data);
      maybeShowBlocking();
    });
    source.addEventListener("askuser.request", function (event) {
      var data = parse(event);
      if (!data) return;
      askQueue.push(data);
      maybeShowBlocking();
    });
  }

  /* --------------------------------------------------------------- app */
  var app = {
    state: state,
    api: api,
    post: post,
    get: function (path) { return api(path); },
    applySnapshot: applySnapshot,
    newSession: newSession,
    openSession: openSession,
    selectPreset: selectPreset,
    selectPermission: selectPermission,
    setEffort: setEffort,
    pickModel: pickModel,
    openWorkspace: openWorkspace,
    refreshSessions: refreshSessions,
    getThemePref: function () { return prefs.theme; },
    getPalette: function () { return prefs.palette; },
    setThemePref: setThemePref,
    setPalette: setPalette,
    getProfile: getProfile,
    setProfile: setProfile,
    maybeShowBlocking: maybeShowBlocking,
    toast: UI.toast,
  };
  window.ElaApp = app;

  function init() {
    sideNav = $("side-nav");
    projectsEl = $("projects");
    transcriptEl = $("transcript");
    scrollArea = $("scroll-area");
    inputEl = $("input");
    suggestEl = $("suggest");
    mainEl = $("main");
    rsWorkspaceEl = $("rs-workspace");
    rsFileListEl = $("rs-file-list");
    rsPreviewEl = $("rs-preview");
    rsFilesCountEl = $("rs-files-count");
    rsTermOutputEl = $("rs-term-output");
    rsTermInputEl = $("rs-term-input");
    rsTermFormEl = $("rs-term-form");
    rsTermCwdEl = $("rs-term-cwd");

    applyTheme();
    UI.hydrateIcons(document);
    renderSideNav();
    bindEvents();
    renderSidebar();
    updateComposerState();
    resizeInput();
    renderPreviewPlaceholder("点击上方文件查看内容");
    renderTerminalEmpty();
    setTerminalBusy(false);
    setRightTab(rsTab, true);
    applyRightSidebar();

    if (!token) {
      UI.toast("缺少访问令牌，请通过 ela desktop 启动", "error", 5000);
    }
    connectEvents();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
