/* Popovers, pickers and modals for the desktop UI. */
(function () {
  "use strict";

  var UI = window.ElaUI;
  var esc = UI.escapeHtml;

  function icon(name, size) {
    return UI.icon(name, size);
  }

  function checkSpan(active) {
    return '<span class="pop-check ' + (active ? "" : "empty") + '">' + icon("check") + "</span>";
  }

  function menuRow(iconName, label, hint, onClick) {
    var btn = document.createElement("button");
    btn.className = "pop-option";
    btn.innerHTML =
      '<span class="pop-check">' + icon(iconName) + '</span><span class="pop-body"><span class="pop-name">' +
      esc(label) +
      "</span>" +
      (hint ? '<span class="pop-hint">' + esc(hint) + "</span>" : "") +
      "</span>";
    btn.addEventListener("click", onClick);
    return btn;
  }

  /* ----------------------------------------------------- preset picker */
  function openPresetPicker(app, anchor) {
    UI.openPopover(
      anchor,
      function (el, close) {
        var state = app.state;
        el.innerHTML = '<div class="popover-title">Agent 预设 · 切换后立即生效</div>';
        (state.presets || []).forEach(function (preset) {
          var active = preset.id === state.preset;
          var btn = document.createElement("button");
          btn.className = "pop-option";
          btn.setAttribute("data-preset", preset.id);
          btn.innerHTML =
            checkSpan(active) +
            '<span class="pop-body"><span class="pop-name">' +
            esc(preset.name) +
            (active ? ' <span style="font-size:11px;color:var(--ink-3);font-weight:400">当前</span>' : "") +
            '</span><span class="pop-desc">' +
            esc(preset.description) +
            '</span><span class="pop-hint">' +
            esc(preset.hint) +
            "</span></span>";
          btn.addEventListener("click", async function () {
            close();
            await app.selectPreset(preset.id);
          });
          el.appendChild(btn);
        });
      },
      { placement: "above", align: "left", wide: true }
    );
  }

  /* ------------------------------------------------- permission picker */
  function openPermissionPicker(app, anchor) {
    var state = app.state;
    if (state.permission && state.permission.locked) {
      UI.toast("当前预设已锁定为完全访问，无法调整权限", "info");
      return;
    }
    UI.openPopover(
      anchor,
      function (el, close) {
        el.innerHTML = '<div class="popover-title">权限模式 · 下一次工具调用生效</div>';
        var current = state.permission ? state.permission.mode : "";
        (state.permission_modes || []).forEach(function (mode) {
          var active = mode.id === current;
          var btn = document.createElement("button");
          btn.className = "pop-option";
          btn.innerHTML =
            checkSpan(active) +
            '<span class="pop-body"><span class="pop-name">' +
            esc(mode.name) +
            ' <span style="font-size:11px;color:var(--ink-3);font-weight:400">' +
            esc(mode.label) +
            '</span></span><span class="pop-desc">' +
            esc(mode.description) +
            "</span></span>";
          btn.addEventListener("click", async function () {
            close();
            await app.selectPermission(mode.id);
          });
          el.appendChild(btn);
        });
      },
      { placement: "above", align: "left", wide: true }
    );
  }

  /* ----------------------------------------------------- effort picker */
  function openEffortPicker(app, anchor) {
    UI.openPopover(
      anchor,
      function (el, close) {
        var state = app.state;
        el.innerHTML = '<div class="popover-title">思考深度</div>';
        var labels = { low: "低 · 直接行动", medium: "中 · 必要时简短推理", high: "高 · 仔细推理并验证边界" };
        (state.efforts || ["low", "medium", "high"]).forEach(function (level) {
          var active = level === state.effort;
          var btn = document.createElement("button");
          btn.className = "pop-option";
          btn.innerHTML =
            checkSpan(active) +
            '<span class="pop-body"><span class="pop-name">' +
            esc(level.charAt(0).toUpperCase() + level.slice(1)) +
            '</span><span class="pop-desc">' +
            esc(labels[level] || "") +
            "</span></span>";
          btn.addEventListener("click", async function () {
            close();
            await app.setEffort(level);
          });
          el.appendChild(btn);
        });
        if (state.preset === "std") {
          var sep = document.createElement("div");
          sep.className = "pop-sep";
          el.appendChild(sep);
          var row = document.createElement("div");
          row.className = "pop-toggle";
          row.innerHTML =
            "<div>ultracode<small>并行子 agent：每个任务可独立执行</small></div>";
          var sw = document.createElement("button");
          sw.className = "switch" + (state.ultracode ? " on" : "");
          sw.title = "切换 ultracode";
          sw.addEventListener("click", async function () {
            var next = !sw.classList.contains("on");
            sw.disabled = true;
            var res = await app.setEffort(null, next);
            sw.disabled = false;
            if (res && res.ok) sw.classList.toggle("on", next);
          });
          row.appendChild(sw);
          el.appendChild(row);
        }
      },
      { placement: "above", align: "right" }
    );
  }

  /* --------------------------------------------------- context popover */
  var CTX_COLORS = {
    system: "var(--accent)",
    tools: "var(--effort)",
    user: "var(--data-blue)",
    assistant: "var(--success)",
    tool: "var(--warn)",
    other: "var(--ink-4)",
  };
  function contextShare(tokens, windowSize) {
    var pct = windowSize > 0 ? (Number(tokens || 0) * 100) / windowSize : 0;
    if (pct <= 0) return "0%";
    if (pct < 1) return "<1%";
    return Math.round(pct) + "%";
  }
  function formatRate(value) {
    var n = Math.round(Number(value || 0) * 10) / 10;
    return (Math.abs(n - Math.round(n)) < 0.05 ? Math.round(n).toFixed(0) : n.toFixed(1)) + "%";
  }
  function renderContextPopover(el, data, close, app) {
    var tokens = Math.max(0, Number(data.tokens || 0));
    var windowSize = Math.max(1, Number(data.window || 128000));
    var percent = Math.max(0, Math.min(100, Number(data.percent || 0)));
    var share = (tokens * 100) / windowSize;
    var width = tokens > 0 ? Math.max(2, Math.min(100, share)) : 0;
    var pctText = tokens > 0 && percent === 0 ? "<1%" : percent + "%";
    var metrics = data.metrics || {};
    var speedValue = metrics.output_speed;
    var cacheValue = metrics.cache_hit_rate;
    var speedText = speedValue == null ? "—" : Number(speedValue).toFixed(1) + " tok/s";
    var cacheText = cacheValue == null ? "—" : formatRate(cacheValue);
    var speedTitle = metrics.generation_seconds
      ? "累计输出 " + UI.formatTokens(metrics.completion_tokens || 0) + " tokens · 生成耗时 " + Number(metrics.generation_seconds).toFixed(1) + " 秒"
      : "还没有模型输出记录";
    var cacheTitle = metrics.prompt_tokens
      ? "命中 " + UI.formatTokens(metrics.cached_tokens || 0) + " / " + UI.formatTokens(metrics.prompt_tokens || 0) + " prompt tokens"
      : "端点未返回缓存命中信息";
    var html =
      '<div class="ctx-pop-head"><span class="ctx-pop-title">上下文窗口</span>' +
      '<span class="ctx-pop-pct">' + esc(pctText) + "</span></div>" +
      '<p class="ctx-pop-desc">展示当前任务的上下文占用情况；压缩会摘要早期内容，需等待片刻并消耗少量 token。</p>' +
      '<div class="ctx-pop-bar"><i style="width:' + width.toFixed(1) + '%"></i></div>' +
      '<div class="ctx-pop-total">' + esc(UI.formatTokens(tokens)) + " / " + esc(UI.formatTokens(windowSize)) + " tokens</div>" +
      '<div class="ctx-metrics">' +
      '<div class="ctx-metric" title="' + esc(speedTitle) + '"><span class="ctx-metric-label">模型输出速度</span>' +
      '<span class="ctx-metric-value">' + esc(speedText) + "</span></div>" +
      '<div class="ctx-metric" title="' + esc(cacheTitle) + '"><span class="ctx-metric-label">缓存命中率</span>' +
      '<span class="ctx-metric-value">' + esc(cacheText) + "</span></div></div>";
    var items = data.items || [];
    html += '<div class="ctx-pop-list">';
    if (!items.length) {
      html += '<div class="ctx-pop-none">还没有上下文内容</div>';
    } else {
      items.forEach(function (item) {
        var color = CTX_COLORS[item.id] || "var(--ink-4)";
        html +=
          '<div class="ctx-pop-row"><span class="ctx-pop-dot" style="background:' + color + '"></span>' +
          '<span class="ctx-pop-name">' + esc(item.label) + "</span>" +
          '<span class="ctx-pop-val">' + esc(contextShare(item.tokens, windowSize)) + "</span></div>";
      });
    }
    html += "</div>";
    html +=
      '<button type="button" class="ctx-pop-compact" data-compact>' +
      icon("fold") + "<span>压缩上下文</span></button>";
    el.innerHTML = html;
    var btn = el.querySelector("[data-compact]");
    if (!data.can_compact) {
      btn.disabled = true;
      btn.title = data.busy ? "正在运行，请先停止当前任务" : "还没有可压缩的上下文";
      return;
    }
    btn.addEventListener("click", async function () {
      btn.disabled = true;
      close();
      var res = await app.post("/api/send", { text: "/compact" });
      if (!res || res.ok === false) {
        UI.toast((res && res.error) || "压缩失败", "error");
        return;
      }
      UI.toast("正在压缩上下文…", "info", 1800);
    });
  }
  var contextReqSeq = 0;
  function openContextPopover(app, anchor) {
    var seq = ++contextReqSeq;
    app.get("/api/context").then(function (data) {
      if (seq !== contextReqSeq) return;
      UI.openPopover(
        anchor,
        function (el, close) {
          el.classList.add("ctx-pop");
          if (!data || data.ok === false) {
            el.innerHTML =
              '<div class="popover-title">上下文窗口</div><div class="pop-empty">' +
              esc((data && data.error) || "读取上下文信息失败") + "</div>";
            return;
          }
          renderContextPopover(el, data, close, app);
        },
        { placement: "above", align: "right" }
      );
    });
  }

  /* -------------------------------------------------- workspace picker */
  function openWorkspacePicker(app, anchor) {
    UI.openPopover(
      anchor,
      function (el, close) {
        var state = app.state;
        el.innerHTML = '<div class="popover-title">切换工作区（新开会话）</div>';
        (state.projects || []).forEach(function (project) {
          var btn = document.createElement("button");
          btn.className = "pop-option";
          btn.innerHTML =
            checkSpan(Boolean(project.active)) +
            '<span class="pop-body"><span class="pop-name">' +
            esc(project.name) +
            '</span><span class="pop-hint" style="word-break:break-all">' +
            esc(project.cwd) +
            "</span></span>";
          btn.addEventListener("click", async function () {
            close();
            await app.openWorkspace(project.cwd);
          });
          el.appendChild(btn);
        });
        var sep = document.createElement("div");
        sep.className = "pop-sep";
        el.appendChild(sep);
        var row = document.createElement("div");
        row.className = "pop-input-row";
        row.innerHTML =
          '<input type="text" placeholder="打开其他目录…" spellcheck="false" /><button type="button">打开</button>';
        var input = row.querySelector("input");
        var go = async function () {
          var value = input.value.trim();
          if (!value) return;
          close();
          await app.openWorkspace(value);
        };
        row.querySelector("button").addEventListener("click", go);
        input.addEventListener("keydown", function (event) {
          if (event.key === "Enter") {
            event.preventDefault();
            go();
          }
        });
        el.appendChild(row);
        window.setTimeout(function () { input.focus(); }, 20);
      },
      { placement: "above", align: "left", wide: true }
    );
  }

  /* ---------------------------------------------- model picker (popover) */
  function formatContextWindow(tokens) {
    var n = Number(tokens || 0);
    if (!n) return "";
    if (n >= 1000000) {
      var m = n / 1000000;
      return (Math.abs(m - Math.round(m)) < 0.05 ? Math.round(m).toString() : m.toFixed(1)) + "M";
    }
    if (n >= 1000) return Math.round(n / 1000) + "k";
    return String(n);
  }

  function modelListHtml(models, current, contextWindows) {
    if (!models.length) return '<div class="pop-empty">端点没有返回模型。</div>';
    var windows = contextWindows || {};
    return models
      .map(function (name) {
        var ctx = formatContextWindow(windows[name]);
        return (
          '<button class="pop-model-row ' +
          (name === current ? "current" : "") +
          '" data-model="' +
          esc(name) +
          '"><span class="mrow-check">' +
          (name === current ? icon("check") : "") +
          '</span><span class="mrow-text">' +
          esc(name) +
          "</span>" +
          (ctx ? '<span class="mrow-ctx" title="上下文窗口 ' + esc(String(windows[name])) + ' tokens">' + esc(ctx) + "</span>" : "") +
          "</button>"
        );
      })
      .join("");
  }

  function bindModelPicker(el, listEl, app, current, onPick) {
    listEl.addEventListener("click", function (event) {
      var row = event.target.closest("[data-model]");
      if (!row) return;
      onPick(row.getAttribute("data-model"));
    });
    var search = el.querySelector("[data-model-search]");
    if (search) {
      search.addEventListener("input", function () {
        var query = search.value.trim().toLowerCase();
        listEl.querySelectorAll("[data-model]").forEach(function (row) {
          var name = (row.getAttribute("data-model") || "").toLowerCase();
          row.classList.toggle("hidden", query && name.indexOf(query) < 0);
        });
      });
    }
  }

  function loginSectionHtml(logins, contextWindows) {
    if (!logins || !logins.length) return "";
    var windows = contextWindows || {};
    return (
      '<div class="pop-section-title">已保存的登录</div>' +
      '<div class="pop-login-list">' +
      logins
        .map(function (item) {
          var ctx = item.model
            ? formatContextWindow(item.context_window || windows[item.model])
            : "";
          var search = (item.label + " " + item.base_url + " " + (item.model || "")).toLowerCase();
          return (
            '<button type="button" class="pop-login-row ' +
            (item.active ? "current" : "") +
            '" data-login-id="' +
            esc(item.id) +
            '" data-search="' +
            esc(search) +
            '"><span class="login-check">' +
            (item.active ? icon("check") : icon("key")) +
            '</span><span class="login-body"><span class="login-name">' +
            esc(item.label) +
            (item.active ? '<span class="login-current">当前</span>' : "") +
            '</span><span class="login-sub">' +
            esc(item.base_url) +
            (item.model ? " · " + esc(item.model) : "") +
            (ctx ? " · " + esc(ctx) : "") +
            "</span></span></button>"
          );
        })
        .join("") +
      '</div><div class="pop-sep"></div>'
    );
  }

  async function useSavedLogin(app, id) {
    var res = await app.post("/api/logins/use", { id: id });
    if (!res || res.ok === false) {
      UI.toast((res && res.error) || "切换登录失败", "error");
      return null;
    }
    if (res.logins) app.state.logins = res.logins;
    var label = (res.login && res.login.label) || "登录记录";
    UI.toast("已切换到 " + label + (res.model ? " · " + res.model : ""), "success", 1800);
    return res;
  }

  function setupModelBrowser(app, root, close) {
    var listEl = root.querySelector("[data-model-list]");
    var loginEl = root.querySelector("[data-login-list]");
    var search = root.querySelector("[data-model-search]");
    var logins = app.state.logins || [];
    var contextWindows = {};

    function applyFilter() {
      var query = search ? search.value.trim().toLowerCase() : "";
      listEl.querySelectorAll("[data-model]").forEach(function (row) {
        var name = (row.getAttribute("data-model") || "").toLowerCase();
        row.classList.toggle("hidden", query && name.indexOf(query) < 0);
      });
      if (loginEl) {
        loginEl.querySelectorAll("[data-login-id]").forEach(function (row) {
          var text = (row.getAttribute("data-search") || "").toLowerCase();
          row.classList.toggle("hidden", query && text.indexOf(query) < 0);
        });
      }
    }

    function renderLogins(next) {
      if (next) logins = next;
      if (!loginEl) return;
      loginEl.innerHTML = loginSectionHtml(logins, contextWindows);
      applyFilter();
    }

    function renderModels(res) {
      if (!res || res.ok === false || !res.models) {
        listEl.innerHTML =
          '<div class="pop-empty">' +
          esc((res && res.error) || "无法获取模型列表") +
          '</div><div class="pop-input-row"><button type="button" data-login>登录 / 更换端点</button></div>';
        var loginBtn = listEl.querySelector("[data-login]");
        if (loginBtn) {
          loginBtn.addEventListener("click", function () {
            close();
            openLogin(app);
          });
        }
        return;
      }
      if (res.context_windows) {
        contextWindows = res.context_windows;
        renderLogins();
      }
      if (res.logins) {
        app.state.logins = res.logins;
        renderLogins(res.logins);
      }
      var current = res.current || app.state.model;
      listEl.innerHTML = modelListHtml(res.models || [], current, contextWindows);
      applyFilter();
    }

    if (search) search.addEventListener("input", applyFilter);
    listEl.addEventListener("click", async function (event) {
      var row = event.target.closest("[data-model]");
      if (!row) return;
      var model = row.getAttribute("data-model");
      close();
      await app.pickModel(model, true);
    });
    if (loginEl) {
      loginEl.addEventListener("click", async function (event) {
        var row = event.target.closest("[data-login-id]");
        if (!row) return;
        var res = await useSavedLogin(app, row.getAttribute("data-login-id"));
        if (!res) return;
        renderLogins(res.logins || null);
        if (res.model) {
          close();
          return;
        }
        listEl.innerHTML = '<div class="pop-empty">正在加载模型列表…</div>';
        app.get("/api/models").then(renderModels);
      });
    }
    renderLogins();
    app.get("/api/models").then(renderModels);
  }

  function openModelPicker(app, anchor) {
    UI.openPopover(
      anchor,
      function (el, close) {
        el.innerHTML =
          '<div class="pop-search">' +
          icon("search") +
          '<input type="text" data-model-search placeholder="搜索模型或登录…" spellcheck="false" /></div>' +
          '<div data-login-list></div>' +
          '<div data-model-list><div class="pop-empty">正在加载模型列表…</div></div>';
        setupModelBrowser(app, el, close);
      },
      { placement: "above", align: "right", wide: true }
    );
  }

  function openModelPickerModal(app) {
    UI.openModal({
      title: "选择模型",
      subtitle: "选择后自动保存；顶部可切换已保存的模型登录记录。",
      footer: false,
      render: function (modal, close) {
        modal.body.innerHTML =
          '<div class="pop-search" style="border:1px solid var(--border-1);border-radius:10px;margin-bottom:0">' +
          icon("search") +
          '<input type="text" data-model-search placeholder="搜索模型或登录…" spellcheck="false" /></div>' +
          '<div data-login-list></div>' +
          '<div class="model-pick-list" data-model-list style="margin-top:8px"><div class="pop-empty">正在加载模型列表…</div></div>';
        setupModelBrowser(app, modal.body, close);
      },
    });
  }

  /* --------------------------------------------------------- more menu */
  function openMoreMenu(app, anchor) {
    UI.openPopover(
      anchor,
      function (el, close) {
        el.appendChild(
          menuRow("refresh", "刷新会话记录", "重新读取 ~/.ela/sessions", function () {
            close();
            app.refreshSessions(true);
          })
        );
        el.appendChild(
          menuRow("theme", "外观与设置", "主题、配色、思维链与账户", function () {
            close();
            openSettings(app);
          })
        );
        el.appendChild(
          menuRow("login", "登录 / 更换端点", "验证端点并选择模型", function () {
            close();
            openLogin(app);
          })
        );
        el.appendChild(
          menuRow("download", "导出当前会话", "保存为 Markdown", async function () {
            close();
            await app.post("/api/send", { text: "/export" });
          })
        );
        el.appendChild(
          menuRow("help", "命令帮助", "查看 / 命令列表", async function () {
            close();
            await app.post("/api/send", { text: "/help" });
          })
        );
        el.appendChild(
          menuRow("info", "关于 ela desktop", "版本 " + app.state.version, function () {
            close();
            openSettings(app);
          })
        );
      },
      { placement: "above", align: "left" }
    );
  }

  /* ----------------------------------------------------------- confirm */
  function openConfirm(app, opts) {
    opts = opts || {};
    return new Promise(function (resolve) {
      var root = document.getElementById("modal-root");
      var backdrop = document.createElement("div");
      backdrop.className = "confirm-backdrop";
      var modal = document.createElement("div");
      modal.className = "confirm-modal";
      modal.setAttribute("role", "alertdialog");
      modal.innerHTML =
        '<div class="confirm-body"><div class="confirm-title">' +
        esc(opts.title || "确认") +
        '</div><div class="confirm-message">' +
        esc(opts.message || "") +
        '</div></div><div class="confirm-foot"><button type="button" class="btn ghost" data-cancel>' +
        esc(opts.cancelText || "取消") +
        '</button><button type="button" class="btn primary' +
        (opts.danger ? " danger" : "") +
        '" data-ok>' +
        esc(opts.confirmText || "确定") +
        "</button></div>";
      backdrop.appendChild(modal);
      root.appendChild(backdrop);
      var done = false;
      function finish(value) {
        if (done) return;
        done = true;
        document.removeEventListener("keydown", onKey, true);
        if (backdrop.parentNode) backdrop.parentNode.removeChild(backdrop);
        resolve(value);
      }
      function onKey(event) {
        if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          finish(false);
        } else if (event.key === "Enter" && !event.shiftKey) {
          if (document.activeElement && document.activeElement.hasAttribute("data-cancel")) return;
          event.preventDefault();
          event.stopPropagation();
          finish(true);
        }
      }
      backdrop.addEventListener("mousedown", function (event) {
        if (event.target === backdrop) finish(false);
      });
      modal.querySelector("[data-cancel]").addEventListener("click", function () { finish(false); });
      modal.querySelector("[data-ok]").addEventListener("click", function () { finish(true); });
      document.addEventListener("keydown", onKey, true);
      window.setTimeout(function () {
        var btn = modal.querySelector("[data-ok]");
        if (btn) btn.focus();
      }, 20);
    });
  }

  /* ------------------------------------------------------------ settings */
  var PALETTES = [
    { id: "deepseek", name: "深海", color: "#4d6bfe" },
    { id: "claude", name: "Claude", color: "#d97757" },
    { id: "parchment", name: "羊皮纸", color: "#b5673a" },
    { id: "forest", name: "森林", color: "#3f8f6f" },
    { id: "dusk", name: "暮色", color: "#8a6ae6" },
    { id: "rose", name: "蔷薇", color: "#d4577c" },
  ];
  var AVATAR_OPTIONS = ["", "🐱", "🦊", "🐼", "🐧", "🚀", "⚡", "🌙", "🍀", "⭐", "🎯", "🎨"];
  var SETTINGS_TABS = [
    ["appearance", "外观", "theme"],
    ["profile", "主页", "user"],
    ["chat", "对话", "message"],
    ["account", "账户", "key"],
    ["models", "模型", "box"],
    ["archive", "归档记录", "archive"],
    ["about", "关于", "info"],
  ];

  function openSettings(app, opts) {
    opts = opts || {};
    UI.openModal({
      title: "设置",
      subtitle: "外观、主页、对话、账户与归档记录",
      wide: true,
      footer: false,
      render: function (modal, close) {
        modal.modal.classList.add("settings-modal");
        modal.body.style.padding = "0";
        var state = app.state;
        var profile = app.getProfile();
        var themePref = app.getThemePref();
        var palette = app.getPalette();
        modal.body.innerHTML =
          '<div class="settings-layout"><nav class="settings-nav" data-settings-nav>' +
          SETTINGS_TABS.map(function (tab) {
            return (
              '<button type="button" data-settings-tab="' +
              tab[0] +
              '">' +
              icon(tab[2]) +
              "<span>" +
              tab[1] +
              "</span></button>"
            );
          }).join("") +
          '</nav><div class="settings-pages">' +
          // appearance
          '<section class="settings-page" data-settings-page="appearance">' +
          '<h3>主题</h3><div class="settings-card"><div class="settings-row"><span class="sr-label">明暗外观</span><div class="seg" data-theme-seg>' +
          [["system", "跟随系统"], ["light", "浅色"], ["dark", "深色"]]
            .map(function (pair) {
              return (
                '<button type="button" data-theme-pref="' +
                pair[0] +
                '" class="' +
                (themePref === pair[0] ? "active" : "") +
                '">' +
                pair[1] +
                "</button>"
              );
            })
            .join("") +
          '</div></div></div>' +
          '<h3>配色</h3><div class="settings-card"><div class="palette-grid" data-palette-grid>' +
          PALETTES.map(function (p) {
            return (
              '<button type="button" class="palette-card ' +
              (palette === p.id ? "active" : "") +
              '" data-palette="' +
              p.id +
              '"><span class="palette-dot" style="background:' +
              p.color +
              '"></span>' +
              p.name +
              "</button>"
            );
          }).join("") +
          "</div></div></section>" +
          // profile
          '<section class="settings-page hidden" data-settings-page="profile">' +
          '<h3>主页</h3>' +
          '<div class="profile-preview"><span class="avatar" data-profile-avatar></span><div><div class="pv-name" data-profile-name></div><div class="pv-sub">显示在欢迎语与侧栏账户头像处</div></div></div>' +
          '<div class="settings-card"><div class="field"><label for="profile-name">显示名称</label><input id="profile-name" type="text" maxlength="24" placeholder="输入显示名称" spellcheck="false" data-profile-input /></div><div class="field-hint">留空时使用系统用户名。</div></div>' +
          '<div class="settings-card"><div class="field"><label>头像</label><div class="avatar-grid" data-avatar-grid>' +
          AVATAR_OPTIONS.map(function (value) {
            return (
              '<button type="button" class="avatar-option ' +
              (value === "" ? "initial" : "") +
              '" data-avatar-value="' +
              esc(value) +
              '" title="' +
              (value === "" ? "使用名称首字母" : "头像") +
              '">' +
              (value === "" ? "A" : value) +
              "</button>"
            );
          }).join("") +
          '</div></div><div style="display:flex;justify-content:flex-end"><button type="button" class="btn ghost sm" data-profile-reset>恢复默认</button></div></div>' +
          "</section>" +
          // chat
          '<section class="settings-page hidden" data-settings-page="chat">' +
          '<h3>对话</h3>' +
          '<div class="settings-card"><div class="settings-row"><span class="sr-label">展开思维链（reasoning）</span><button type="button" class="switch ' +
          (state.show_reasoning ? "on" : "") +
          '" data-cot-switch title="切换思维链显示"></button></div></div>' +
          '<div class="settings-card"><div class="settings-row"><span class="sr-label">当前预设</span><span class="sr-value" data-preset-value></span></div>' +
          '<div class="settings-row"><span class="sr-label">权限模式</span><span class="sr-value" data-perm-value></span></div></div>' +
          "</section>" +
          // account
          '<section class="settings-page hidden" data-settings-page="account">' +
          '<h3>账户与模型</h3>' +
          '<div class="settings-card"><div class="settings-row"><span class="sr-label">端点</span><span class="sr-value" data-endpoint></span></div>' +
          '<div class="settings-row"><span class="sr-label">API key</span><span class="sr-value" data-key-state></span></div>' +
          '<div class="settings-row"><span class="sr-label">模型</span><span class="sr-value" data-model-value></span></div>' +
          '<div style="display:flex;gap:8px;margin-top:4px"><button type="button" class="btn ghost sm" data-open-login>登录 / 更换端点</button><button type="button" class="btn ghost sm" data-open-models>切换模型</button></div></div>' +
          "</section>" +
          // models
          '<section class="settings-page hidden" data-settings-page="models">' +
          '<h3>模型登录记录</h3>' +
          '<div class="settings-card"><div class="settings-row"><span class="sr-label">当前模型</span><span class="sr-value" data-models-current></span></div>' +
          '<div class="settings-row"><span class="sr-label">当前端点</span><span class="sr-value" data-models-endpoint></span></div>' +
          '<div style="display:flex;gap:8px;margin-top:4px;flex-wrap:wrap"><button type="button" class="btn ghost sm" data-models-save-current>保存当前登录</button><button type="button" class="btn ghost sm" data-models-login>新增登录</button></div></div>' +
          '<div class="login-list" data-login-list><div class="archive-empty">正在读取模型登录记录…</div></div>' +
          "</section>" +
          // archive
          '<section class="settings-page hidden" data-settings-page="archive">' +
          '<h3>归档记录</h3>' +
          '<div class="archive-toolbar"><label class="check-label"><input type="checkbox" data-archive-all />全选</label>' +
          '<span class="sr-value" data-archive-count></span><span class="spacer"></span>' +
          '<button type="button" class="btn ghost sm" data-archive-refresh>刷新</button>' +
          '<button type="button" class="btn ghost danger sm" data-archive-delete-selected disabled>批量删除</button></div>' +
          '<div class="archive-list" data-archive-list><div class="archive-empty">正在读取归档记录…</div></div>' +
          "</section>" +
          // about
          '<section class="settings-page hidden" data-settings-page="about">' +
          '<h3>关于</h3>' +
          '<div class="settings-card"><div class="settings-row"><span class="sr-label">版本</span><span class="sr-value">ela ' +
          esc(state.version) +
          " · Pyloid WebUI</span></div>" +
          '<div class="settings-row"><span class="sr-label">会话目录</span><span class="sr-value" title="' +
          esc(state.sessions_dir || state.home + "\\.ela\\sessions") +
          '">' +
          esc(state.sessions_dir || state.home + "\\.ela\\sessions") +
          "</span></div>" +
          '<div class="settings-row"><span class="sr-label">当前工作区</span><span class="sr-value" title="' +
          esc(state.cwd) +
          '">' +
          esc(state.cwd) +
          "</span></div>" +
          '<div class="settings-row"><span class="sr-label">CLI 记录</span><span class="sr-value" data-session-count></span></div></div>' +
          "</section>" +
          "</div></div>";

        var foot = document.createElement("div");
        foot.className = "modal-foot";
        foot.innerHTML = '<button type="button" class="btn primary" data-done>完成</button>';
        foot.querySelector("[data-done]").addEventListener("click", function () { close(); });
        modal.modal.appendChild(foot);

        // ---- appearance bindings
        modal.body.querySelectorAll("[data-theme-pref]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            app.setThemePref(btn.getAttribute("data-theme-pref"));
            modal.body.querySelectorAll("[data-theme-pref]").forEach(function (b) {
              b.classList.toggle("active", b === btn);
            });
          });
        });
        modal.body.querySelectorAll("[data-palette]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            app.setPalette(btn.getAttribute("data-palette"));
            modal.body.querySelectorAll("[data-palette]").forEach(function (b) {
              b.classList.toggle("active", b === btn);
            });
          });
        });

        // ---- profile bindings
        function renderProfile() {
          var p = app.getProfile();
          var initial = (p.displayName || "E").charAt(0).toUpperCase() || "E";
          var avatarEl = modal.body.querySelector("[data-profile-avatar]");
          if (avatarEl) {
            avatarEl.textContent = p.avatar || initial;
            avatarEl.classList.toggle("emoji", Boolean(p.avatar));
          }
          var nameEl = modal.body.querySelector("[data-profile-name]");
          if (nameEl) nameEl.textContent = "What's up next, " + p.displayName + "?";
          var input = modal.body.querySelector("[data-profile-input]");
          if (input && document.activeElement !== input) input.value = p.name || "";
          modal.body.querySelectorAll("[data-avatar-value]").forEach(function (opt) {
            var val = opt.getAttribute("data-avatar-value");
            opt.classList.toggle("active", val === p.avatar);
            if (val === "") opt.textContent = initial;
          });
        }
        var nameInput = modal.body.querySelector("[data-profile-input]");
        nameInput.addEventListener("input", function () {
          app.setProfile({ name: nameInput.value });
          renderProfile();
        });
        modal.body.querySelectorAll("[data-avatar-value]").forEach(function (opt) {
          opt.addEventListener("click", function () {
            app.setProfile({ avatar: opt.getAttribute("data-avatar-value") });
            renderProfile();
          });
        });
        modal.body.querySelector("[data-profile-reset]").addEventListener("click", function () {
          app.setProfile({ name: "", avatar: "" });
          if (nameInput) nameInput.value = "";
          renderProfile();
        });

        // ---- chat bindings
        var cotSwitch = modal.body.querySelector("[data-cot-switch]");
        cotSwitch.addEventListener("click", async function () {
          var next = !cotSwitch.classList.contains("on");
          cotSwitch.disabled = true;
          var res = await app.post("/api/cot", { enabled: next });
          cotSwitch.disabled = false;
          if (res && res.ok !== false) cotSwitch.classList.toggle("on", next);
        });

        // ---- account bindings
        modal.body.querySelector("[data-open-login]").addEventListener("click", function () {
          close();
          openLogin(app);
        });
        modal.body.querySelector("[data-open-models]").addEventListener("click", function () {
          close();
          openModelPickerModal(app);
        });

        // ---- archive page
        var archiveItems = [];
        var selectedArchive = new Set();
        var archiveListEl = modal.body.querySelector("[data-archive-list]");
        var archiveAllEl = modal.body.querySelector("[data-archive-all]");
        var archiveCountEl = modal.body.querySelector("[data-archive-count]");
        var archiveBatchBtn = modal.body.querySelector("[data-archive-delete-selected]");

        function renderArchive() {
          var valid = new Set(archiveItems.map(function (item) { return item.id; }));
          Array.from(selectedArchive).forEach(function (id) {
            if (!valid.has(id)) selectedArchive.delete(id);
          });
          archiveCountEl.textContent = archiveItems.length ? "共 " + archiveItems.length + " 条归档" : "";
          archiveAllEl.checked = archiveItems.length > 0 && selectedArchive.size === archiveItems.length;
          archiveAllEl.disabled = archiveItems.length === 0;
          archiveBatchBtn.disabled = selectedArchive.size === 0;
          archiveBatchBtn.textContent = selectedArchive.size ? "批量删除 (" + selectedArchive.size + ")" : "批量删除";
          if (!archiveItems.length) {
            archiveListEl.innerHTML = '<div class="archive-empty">暂无归档记录。在侧栏会话上点击归档按钮即可移到这里。</div>';
            return;
          }
          archiveListEl.innerHTML = archiveItems.map(function (item) {
            var checked = selectedArchive.has(item.id) ? " checked" : "";
            var meta = [
              item.project || "",
              (item.messages || 0) + " 条消息",
              item.model || "",
              UI.relativeTime(item.updated || item.created),
            ].filter(Boolean).join(" · ");
            return (
              '<div class="archive-row"><input type="checkbox" data-archive-check="' +
              esc(item.id) +
              '"' +
              checked +
              ' aria-label="选择归档记录" /><div class="a-info"><div class="a-title" title="' +
              esc(item.title) +
              '">' +
              esc(item.title) +
              '</div><div class="a-meta" title="' +
              esc(item.cwd || "") +
              '">' +
              esc(meta) +
              '</div></div><div class="a-actions"><button type="button" class="btn ghost sm" data-archive-restore="' +
              esc(item.id) +
              '">恢复</button><button type="button" class="btn ghost danger sm" data-archive-remove="' +
              esc(item.id) +
              '">删除</button></div></div>'
            );
          }).join("");
        }

        function loadArchive() {
          archiveListEl.innerHTML = '<div class="archive-empty">正在读取归档记录…</div>';
          app.get("/api/archive").then(function (res) {
            archiveItems = (res && res.items) || [];
            renderArchive();
          });
        }

        archiveAllEl.addEventListener("change", function () {
          if (archiveAllEl.checked) archiveItems.forEach(function (item) { selectedArchive.add(item.id); });
          else selectedArchive.clear();
          renderArchive();
        });
        archiveListEl.addEventListener("change", function (event) {
          var check = event.target.closest("[data-archive-check]");
          if (!check) return;
          var id = check.getAttribute("data-archive-check");
          if (check.checked) selectedArchive.add(id);
          else selectedArchive.delete(id);
          renderArchive();
        });
        archiveListEl.addEventListener("click", async function (event) {
          var restoreBtn = event.target.closest("[data-archive-restore]");
          if (restoreBtn) {
            var rid = restoreBtn.getAttribute("data-archive-restore");
            restoreBtn.disabled = true;
            var res = await app.post("/api/restore", { id: rid });
            if (!res || res.ok === false) {
              UI.toast((res && res.error) || "恢复失败", "error");
              restoreBtn.disabled = false;
              return;
            }
            UI.toast("已恢复会话", "success", 1800);
            selectedArchive.delete(rid);
            loadArchive();
            app.refreshSessions(false);
            return;
          }
          var removeBtn = event.target.closest("[data-archive-remove]");
          if (removeBtn) {
            var id = removeBtn.getAttribute("data-archive-remove");
            var item = archiveItems.find(function (x) { return x.id === id; });
            var ok = await openConfirm(app, {
              title: "删除归档记录",
              message: "确定永久删除「" + ((item && item.title) || id) + "」？此操作不可恢复。",
              confirmText: "删除",
              danger: true,
            });
            if (!ok) return;
            var res2 = await app.post("/api/archive/delete", { ids: [id] });
            if (!res2 || res2.ok === false) {
              UI.toast((res2 && res2.error) || "删除失败", "error");
              return;
            }
            UI.toast("已永久删除", "success", 1600);
            selectedArchive.delete(id);
            loadArchive();
          }
        });
        modal.body.querySelector("[data-archive-refresh]").addEventListener("click", loadArchive);
        archiveBatchBtn.addEventListener("click", async function () {
          var ids = Array.from(selectedArchive);
          if (!ids.length) return;
          var ok = await openConfirm(app, {
            title: "批量删除归档记录",
            message: "确定永久删除选中的 " + ids.length + " 条归档记录？此操作不可恢复。",
            confirmText: "全部删除",
            danger: true,
          });
          if (!ok) return;
          archiveBatchBtn.disabled = true;
          var res = await app.post("/api/archive/delete", { ids: ids });
          if (!res || res.ok === false) {
            UI.toast((res && res.error) || "批量删除失败", "error");
            renderArchive();
            return;
          }
          UI.toast("已删除 " + (res.deleted || ids.length) + " 条归档记录", "success", 1800);
          selectedArchive.clear();
          loadArchive();
        });

        // ---- models page
        var settingsLogins = [];
        var loginListEl = modal.body.querySelector("[data-login-list]");

        function renderSettingsLogins() {
          if (!settingsLogins.length) {
            loginListEl.innerHTML =
              '<div class="archive-empty">还没有保存的模型登录记录。点击「新增登录」验证端点后会自动保存；也可以用「保存当前登录」保存当前配置。</div>';
            return;
          }
          loginListEl.innerHTML = settingsLogins
            .map(function (item) {
              return (
                '<div class="login-card ' +
                (item.active ? "active" : "") +
                '"><span class="login-ico">' +
                icon("key") +
                '</span><div class="login-info"><div class="login-name">' +
                esc(item.label) +
                (item.active ? '<span class="login-badge">当前</span>' : "") +
                '</div><div class="login-url" title="' +
                esc(item.base_url) +
                '">' +
                esc(item.base_url) +
                '</div><div class="login-meta">' +
                (item.has_key ? "Key " + esc(item.key_hint) : "无需 key") +
                " · 模型 " +
                esc(item.model || "未选择") +
                '</div></div><div class="login-actions">' +
                (item.active
                  ? ""
                  : '<button type="button" class="btn ghost sm" data-login-use="' +
                    esc(item.id) +
                    '">使用</button>') +
                '<button type="button" class="btn ghost danger sm" data-login-delete="' +
                esc(item.id) +
                '" title="删除登录记录">' +
                icon("trash") +
                "</button></div></div>"
              );
            })
            .join("");
        }

        function applyLogins(logins) {
          settingsLogins = logins || [];
          app.state.logins = settingsLogins;
          renderSettingsLogins();
          refreshValues();
        }

        function loadLogins() {
          if (!settingsLogins.length) {
            loginListEl.innerHTML = '<div class="archive-empty">正在读取模型登录记录…</div>';
          }
          app.get("/api/logins").then(function (res) {
            if (!res || res.ok === false) {
              loginListEl.innerHTML =
                '<div class="archive-empty">' +
                esc((res && res.error) || "读取登录记录失败") +
                "</div>";
              return;
            }
            applyLogins(res.logins || []);
          });
        }

        loginListEl.addEventListener("click", async function (event) {
          var useBtn = event.target.closest("[data-login-use]");
          if (useBtn) {
            useBtn.disabled = true;
            var res = await app.post("/api/logins/use", {
              id: useBtn.getAttribute("data-login-use"),
            });
            if (!res || res.ok === false) {
              UI.toast((res && res.error) || "切换登录失败", "error");
              useBtn.disabled = false;
              return;
            }
            UI.toast(
              "已切换到 " + ((res.login && res.login.label) || "登录记录") +
                (res.model ? " · " + res.model : ""),
              "success",
              1800
            );
            applyLogins(res.logins || []);
            return;
          }
          var delBtn = event.target.closest("[data-login-delete]");
          if (delBtn) {
            var id = delBtn.getAttribute("data-login-delete");
            var item = settingsLogins.find(function (x) { return x.id === id; });
            var ok = await openConfirm(app, {
              title: "删除模型登录记录",
              message:
                "确定删除登录记录「" +
                ((item && item.label) || id) +
                "」？仅删除保存的记录，不会改变当前端点配置。",
              confirmText: "删除",
              danger: true,
            });
            if (!ok) return;
            var delRes = await app.post("/api/logins/delete", { id: id });
            if (!delRes || delRes.ok === false) {
              UI.toast((delRes && delRes.error) || "删除失败", "error");
              return;
            }
            UI.toast("已删除登录记录", "success", 1600);
            applyLogins(delRes.logins || []);
          }
        });
        modal.body.querySelector("[data-models-save-current]").addEventListener("click", async function () {
          var res = await app.post("/api/logins/save_current", {});
          if (!res || res.ok === false) {
            UI.toast((res && res.error) || "保存失败", "error");
            return;
          }
          UI.toast("已保存当前登录记录", "success", 1800);
          applyLogins(res.logins || []);
        });
        modal.body.querySelector("[data-models-login]").addEventListener("click", function () {
          close();
          openLogin(app, {
            onDone: function () {
              openSettings(app, { tab: "models" });
            },
          });
        });

        // ---- dynamic values per page
        function refreshValues() {
          var s = app.state;
          var preset = (s.presets || []).find(function (p) { return p.id === s.preset; });
          var perm = (s.permission_modes || []).find(function (m) { return m.id === (s.permission && s.permission.mode); });
          var presetEl = modal.body.querySelector("[data-preset-value]");
          if (presetEl) presetEl.textContent = (preset ? preset.name : s.preset) + (s.preset === "chat" ? "（仅本次）" : "");
          var permEl = modal.body.querySelector("[data-perm-value]");
          if (permEl) permEl.textContent = perm ? perm.name : (s.permission && s.permission.label) || "";
          var endpointEl = modal.body.querySelector("[data-endpoint]");
          if (endpointEl) endpointEl.textContent = s.base_url || "https://api.openai.com/v1 (默认)";
          var keyEl = modal.body.querySelector("[data-key-state]");
          if (keyEl) keyEl.textContent = s.has_key ? "已设置（明文保存于 ~/.ela/config.json）" : "未设置";
          var modelEl = modal.body.querySelector("[data-model-value]");
          if (modelEl) modelEl.textContent = s.model || "—";
          var modelsCurrent = modal.body.querySelector("[data-models-current]");
          if (modelsCurrent) modelsCurrent.textContent = s.model || "—";
          var modelsEndpoint = modal.body.querySelector("[data-models-endpoint]");
          if (modelsEndpoint) {
            modelsEndpoint.textContent = s.base_url || "https://api.openai.com/v1 (默认)";
          }
          var count = 0;
          (s.projects || []).forEach(function (p) { count += (p.sessions || []).length; });
          var countEl = modal.body.querySelector("[data-session-count]");
          if (countEl) countEl.textContent = count + " 个 CLI 会话";
        }

        function activate(tab) {
          modal.body.querySelectorAll("[data-settings-tab]").forEach(function (btn) {
            btn.classList.toggle("active", btn.getAttribute("data-settings-tab") === tab);
          });
          modal.body.querySelectorAll("[data-settings-page]").forEach(function (page) {
            page.classList.toggle("hidden", page.getAttribute("data-settings-page") !== tab);
          });
          if (tab === "profile") renderProfile();
          if (tab === "chat" || tab === "account" || tab === "about" || tab === "models") refreshValues();
          if (tab === "models") loadLogins();
          if (tab === "archive") loadArchive();
        }
        modal.body.querySelectorAll("[data-settings-tab]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            activate(btn.getAttribute("data-settings-tab"));
          });
        });
        activate(opts.tab || "appearance");
      },
    });
  }

  /* --------------------------------------------------------------- login */
  function openLogin(app, opts) {
    opts = opts || {};
    UI.openModal({
      title: "登录 / 更换端点",
      subtitle: "验证通过后写入 ~/.ela/config.json 并保存为模型登录记录；key 仅保存在本机。",
      wide: false,
      render: function (modal, close) {
        var state = app.state;
        var providers = state.providers || [];

        function renderCredentials() {
          modal.titleEl.textContent = "登录 / 更换端点";
          modal.body.innerHTML =
            '<div class="field"><label>端点预设</label><div class="provider-list" data-providers>' +
            providers
              .map(function (p) {
                return (
                  '<button type="button" class="provider-row" data-provider="' +
                  esc(p.id) +
                  '"><span>' +
                  esc(p.label) +
                  (p.needs_key ? "" : ' <span style="font-size:11px;color:var(--ink-3)">无需 key</span>') +
                  '</span><span class="p-url">' +
                  esc(p.base_url || "(自定义地址)") +
                  "</span></button>"
                );
              })
              .join("") +
            '</div></div><div class="field"><label for="login-url">Base URL</label><input id="login-url" type="text" placeholder="https://api.example.com/v1" spellcheck="false" /></div>' +
            '<div class="field"><label for="login-key">API Key</label><input id="login-key" type="password" placeholder="本地端点可留空" autocomplete="off" /></div>' +
            '<div class="field-hint">连接时会请求 GET {base_url}/models 验证凭据，成功后才会落盘。</div><div class="form-error hidden" data-error></div>';
          var urlInput = modal.body.querySelector("#login-url");
          var keyInput = modal.body.querySelector("#login-key");
          urlInput.value = state.base_url || "";
          var errorEl = modal.body.querySelector("[data-error]");

          providers.forEach(function (p) {
            var row = modal.body.querySelector('[data-provider="' + p.id + '"]');
            if (!row) return;
            if (state.base_url && p.base_url === state.base_url) row.classList.add("active");
            row.addEventListener("click", function () {
              modal.body.querySelectorAll(".provider-row").forEach(function (r) { r.classList.remove("active"); });
              row.classList.add("active");
              urlInput.value = p.base_url || "";
              if (p.base_url) keyInput.focus();
              else urlInput.focus();
            });
          });
          modal.footer.innerHTML =
            '<button type="button" class="btn ghost" data-cancel>取消</button><button type="button" class="btn primary" data-connect>连接</button>';
          var connectBtn = modal.footer.querySelector("[data-connect]");
          var cancelBtn = modal.footer.querySelector("[data-cancel]");
          cancelBtn.addEventListener("click", function () { close(); });
          var submit = async function () {
            var baseUrl = urlInput.value.trim();
            var key = keyInput.value.trim();
            if (!baseUrl) {
              errorEl.textContent = "请填写 Base URL";
              errorEl.classList.remove("hidden");
              return;
            }
            var isLocal = /^https?:\/\/(localhost|127\.0\.0\.1|\[::1\])/.test(baseUrl);
            if (!isLocal && !key) {
              errorEl.textContent = "该端点需要 API key";
              errorEl.classList.remove("hidden");
              return;
            }
            errorEl.classList.add("hidden");
            connectBtn.disabled = true;
            cancelBtn.disabled = true;
            connectBtn.textContent = "验证中…";
            var res = await app.post("/api/login", { base_url: baseUrl, api_key: key });
            if (!res || res.ok === false) {
              connectBtn.disabled = false;
              cancelBtn.disabled = false;
              connectBtn.textContent = "连接";
              errorEl.textContent = (res && res.error) || "登录失败";
              errorEl.classList.remove("hidden");
              return;
            }
            var models = res.models || [];
            if (!models.length) {
              UI.toast("已登录，但端点未返回模型列表", "success", 2200);
              close();
              if (opts.onDone) opts.onDone();
              return;
            }
            renderModels(models, res.base_url || baseUrl, res.context_windows || {});
          };
          connectBtn.addEventListener("click", submit);
          modal.body.querySelectorAll("input").forEach(function (input) {
            input.addEventListener("keydown", function (event) {
              if (event.key === "Enter") {
                event.preventDefault();
                submit();
              }
            });
          });
        }

        function renderModels(models, baseUrl, contextWindows) {
          var windows = contextWindows || {};
          modal.titleEl.textContent = "选择模型";
          var subEl = modal.head.querySelector(".modal-sub");
          if (subEl) subEl.textContent = "已登录 · " + baseUrl + " · 选择后写入配置";
          modal.body.innerHTML =
            '<div class="pop-search" style="border:1px solid var(--border-1);border-radius:10px;margin-bottom:0">' +
            icon("search") +
            '<input type="text" placeholder="搜索模型…" spellcheck="false" data-model-search /></div><div class="model-pick-list" data-model-list style="margin-top:8px"></div>';
          var listEl = modal.body.querySelector("[data-model-list]");
          var search = modal.body.querySelector("[data-model-search]");
          var current = app.state.model;
          var renderList = function (query) {
            var q = (query || "").trim().toLowerCase();
            var shown = models.filter(function (name) { return !q || name.toLowerCase().indexOf(q) >= 0; });
            listEl.innerHTML = shown.length
              ? shown
                  .map(function (name) {
                    var ctx = formatContextWindow(windows[name]);
                    return (
                      '<button type="button" class="model-pick ' +
                      (name === current ? "current" : "") +
                      '" data-model="' +
                      esc(name) +
                      '">' +
                      icon(name === current ? "check" : "box", 14) +
                      "<span>" +
                      esc(name) +
                      "</span>" +
                      (ctx ? '<span class="model-ctx">' + esc(ctx) + "</span>" : "") +
                      "</button>"
                    );
                  })
                  .join("")
              : '<div class="pop-empty">没有匹配的模型。</div>';
          };
          renderList("");
          search.addEventListener("input", function () { renderList(search.value); });
          listEl.addEventListener("click", async function (event) {
            var row = event.target.closest("[data-model]");
            if (!row) return;
            var model = row.getAttribute("data-model");
            var res = await app.post("/api/model", { model: model, persist: true });
            if (res && res.ok === false) {
              UI.toast(res.error || "设置模型失败", "error");
              return;
            }
            UI.toast("已登录并选择 " + model, "success", 2000);
            close();
            if (opts.onDone) opts.onDone();
          });
          modal.footer.innerHTML =
            '<button type="button" class="btn ghost" data-skip>稍后选择</button>';
          modal.footer.querySelector("[data-skip]").addEventListener("click", function () {
            close();
            if (opts.onDone) opts.onDone();
          });
        }

        renderCredentials();
      },
    });
  }

  /* --------------------------------------------------------------- search */
  function flattenSessions(state) {
    var list = [];
    (state.projects || []).forEach(function (project) {
      (project.sessions || []).forEach(function (session) {
        list.push(Object.assign({ project: project.name }, session));
      });
    });
    return list;
  }

  function renderSearchResults(container, results, app, onOpen) {
    if (!results.length) {
      container.innerHTML = '<div class="pop-empty" style="text-align:center;padding:22px">没有匹配的会话。</div>';
      return;
    }
    container.innerHTML = results
      .map(function (item, index) {
        return (
          '<button type="button" class="search-result' +
          (index === 0 ? " active" : "") +
          '" data-result-index="' +
          index +
          '" data-session-id="' +
          esc(item.id) +
          '"><span class="sr-top"><span class="sr-title">' +
          esc(item.title || item.snippet || item.id) +
          '</span><span class="sr-project">' +
          esc(item.project || "") +
          " · " +
          esc(UI.relativeTime(item.updated || item.created)) +
          '</span></span><span class="sr-snippet">' +
          esc(item.match || item.snippet || "") +
          "</span></button>"
        );
      })
      .join("");
    container.querySelectorAll("[data-result-index]").forEach(function (row) {
      row.addEventListener("click", function () {
        var item = results[Number(row.getAttribute("data-result-index"))];
        if (item) onOpen(item);
      });
    });
  }

  function openSearch(app) {
    UI.openModal({
      title: "搜索会话",
      subtitle: "在 CLI 会话记录中搜索标题、模型、工作区或消息内容",
      wide: true,
      footer: false,
      render: function (modal, close) {
        modal.body.innerHTML =
          '<div class="pop-search" style="border:1px solid var(--border-2);border-radius:10px;margin-bottom:8px">' +
          icon("search") +
          '<input type="text" placeholder="输入关键词…" spellcheck="false" data-search-input /></div><div class="search-results" data-search-results></div>';
        var input = modal.body.querySelector("[data-search-input]");
        var resultsEl = modal.body.querySelector("[data-search-results]");
        var results = [];
        var active = 0;
        var seq = 0;
        var onOpen = function (item) {
          close();
          app.openSession(item.id);
        };
        var run = function (query) {
          var mySeq = ++seq;
          if (!query.trim()) {
            var recent = flattenSessions(app.state)
              .sort(function (a, b) { return String(b.updated || "").localeCompare(String(a.updated || "")); })
              .slice(0, 40);
            results = recent;
            active = 0;
            if (mySeq !== seq) return;
            renderSearchResults(resultsEl, results, app, onOpen);
            return;
          }
          app.get("/api/search?q=" + encodeURIComponent(query)).then(function (res) {
            if (mySeq !== seq) return;
            results = (res && res.results) || [];
            active = 0;
            renderSearchResults(resultsEl, results, app, onOpen);
          });
        };
        var timer = null;
        input.addEventListener("input", function () {
          if (timer) window.clearTimeout(timer);
          timer = window.setTimeout(function () { run(input.value); }, 160);
        });
        input.addEventListener("keydown", function (event) {
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            if (!results.length) return;
            active = (active + (event.key === "ArrowDown" ? 1 : -1) + results.length) % results.length;
            resultsEl.querySelectorAll("[data-result-index]").forEach(function (row) {
              row.classList.toggle("active", Number(row.getAttribute("data-result-index")) === active);
            });
            var el = resultsEl.querySelector('[data-result-index="' + active + '"]');
            if (el && el.scrollIntoView) el.scrollIntoView({ block: "nearest" });
          } else if (event.key === "Enter") {
            event.preventDefault();
            if (results[active]) onOpen(results[active]);
          }
        });
        run("");
        window.setTimeout(function () { input.focus(); }, 20);
      },
    });
  }

  /* -------------------------------------------------------- approvals */
  function openApproval(app, request, onResolve) {
    UI.openModal({
      title: "等待授权",
      subtitle: "模型请求执行工具，请确认是否允许。",
      dismissible: false,
      footer: false,
      onKey: function (event, close) {
        if (event.key === "Escape") {
          event.preventDefault();
          onResolve(false);
        } else if (event.key === "Enter" && !event.shiftKey) {
          event.preventDefault();
          onResolve(true);
        }
      },
      render: function (modal) {
        modal.body.innerHTML =
          '<div class="approval-tool"><span class="approval-pill">' +
          esc(request.tool) +
          "</span><span>" +
          esc(request.summary || "") +
          '</span></div><pre class="approval-pre">' +
          esc((request.preview || [request.detail || ""]).join("\n")) +
          "</pre>";
        modal.footer = null;
        var foot = document.createElement("div");
        foot.className = "modal-foot";
        foot.innerHTML =
          '<button type="button" class="btn ghost" data-deny>拒绝 <span style="opacity:.6">Esc</span></button>' +
          '<button type="button" class="btn primary" data-allow>允许 <span style="opacity:.7">Enter</span></button>';
        var resolve = function (allow) {
          var allowBtn = foot.querySelector("[data-allow]");
          var denyBtn = foot.querySelector("[data-deny]");
          allowBtn.disabled = true;
          denyBtn.disabled = true;
          onResolve(allow);
        };
        foot.querySelector("[data-deny]").addEventListener("click", function () { resolve(false); });
        foot.querySelector("[data-allow]").addEventListener("click", function () { resolve(true); });
        modal.modal.appendChild(foot);
      },
    });
  }

  function openAskUser(app, request, onSubmit) {
    UI.openModal({
      title: "需要你的选择",
      subtitle: "模型提出了一个选择题。",
      dismissible: false,
      footer: false,
      render: function (modal, close) {
        modal.body.innerHTML =
          '<div style="font-size:14px;line-height:1.6;color:var(--ink);white-space:pre-wrap">' +
          esc(request.question) +
          '</div><div class="ask-options" data-options>' +
          (request.options || [])
            .map(function (option, index) {
              return (
                '<button type="button" class="ask-option" data-option-index="' +
                index +
                '">' +
                esc(option) +
                "</button>"
              );
            })
            .join("") +
          '</div><div class="field"><label for="ask-custom">其他…（输入自定义答案）</label><input id="ask-custom" type="text" placeholder="输入答案后按 Enter 发送" spellcheck="false" /></div>';
        var custom = modal.body.querySelector("#ask-custom");
        var busy = false;
        var submit = function (answer) {
          if (busy) return;
          busy = true;
          modal.body.querySelectorAll("button").forEach(function (btn) { btn.disabled = true; });
          onSubmit(answer || "User did not answer.");
        };
        modal.body.querySelectorAll("[data-option-index]").forEach(function (btn) {
          btn.addEventListener("click", function () {
            var index = Number(btn.getAttribute("data-option-index"));
            submit((request.options || [])[index]);
          });
        });
        custom.addEventListener("keydown", function (event) {
          if (event.key === "Enter") {
            event.preventDefault();
            var value = custom.value.trim();
            if (value) submit(value);
          }
        });
        modal.footer = null;
        var foot = document.createElement("div");
        foot.className = "modal-foot";
        foot.innerHTML =
          '<button type="button" class="btn ghost" data-cancel>取消</button>' +
          '<button type="button" class="btn primary" data-confirm>确认</button>';
        foot.querySelector("[data-cancel]").addEventListener("click", function () {
          submit("User cancelled the question.");
        });
        foot.querySelector("[data-confirm]").addEventListener("click", function () {
          var value = custom.value.trim();
          if (!value) {
            UI.toast("请选择一个选项或输入自定义答案", "info");
            return;
          }
          submit(value);
        });
        modal.modal.appendChild(foot);
        window.setTimeout(function () { custom.focus(); }, 30);
      },
    });
  }

  window.ElaOverlays = {
    openConfirm: openConfirm,
    openPresetPicker: openPresetPicker,
    openPermissionPicker: openPermissionPicker,
    openEffortPicker: openEffortPicker,
    openContextPopover: openContextPopover,
    openWorkspacePicker: openWorkspacePicker,
    openModelPicker: openModelPicker,
    openModelPickerModal: openModelPickerModal,
    openMoreMenu: openMoreMenu,
    openSettings: openSettings,
    openLogin: openLogin,
    openSearch: openSearch,
    openApproval: openApproval,
    openAskUser: openAskUser,
    flattenSessions: flattenSessions,
  };
})();
