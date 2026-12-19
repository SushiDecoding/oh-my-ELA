/* Icons, formatting helpers, popovers, modals and toasts. */
(function () {
  "use strict";

  var STROKE =
    'fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"';

  var ICONS = {
    plus: '<path d="M12 5v14M5 12h14"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    spark:
      '<path d="M12 3l2.1 6.9L21 12l-6.9 2.1L12 21l-2.1-6.9L3 12l6.9-2.1L12 3z"/>',
    settings:
      '<path d="M4 7h9M18 7h2M4 17h2M11 17h9"/><circle cx="15.5" cy="7" r="2.2"/><circle cx="8.5" cy="17" r="2.2"/>',
    dots: '<circle cx="5" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1.2" fill="currentColor" stroke="none"/>',
    panel:
      '<rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9.5 4.5v15"/>',
    "chevron-down": '<path d="m6 9 6 6 6-6"/>',
    "chevron-right": '<path d="m9 6 6 6-6 6"/>',
    folder:
      '<path d="M3.5 7a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2V7z"/>',
    "folder-plus":
      '<path d="M3.5 7a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2V7z"/><path d="M12 11v5M9.5 13.5h5"/>',
    refresh:
      '<path d="M20 11a8 8 0 0 0-14.9-3M4 5v4h4M4 13a8 8 0 0 0 14.9 3M20 19v-4h-4"/>',
    fold: '<path d="M8 4h8M4 9h16M4 15h16M8 20h8"/>',
    edit: '<path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="m13.5 6.5 4 4"/>',
    send: '<path d="M12 19V5M6 11l6-6 6 6"/>',
    stop: '<rect x="7" y="7" width="10" height="10" rx="1.5" fill="currentColor" stroke="none"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V6a2 2 0 0 1 2-2h9"/>',
    download: '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
    terminal:
      '<rect x="3" y="4.5" width="18" height="15" rx="3"/><path d="m7 9.5 3.5 2.5L7 14.5M12.5 14.5H17"/>',
    info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5M12 8h.01"/>',
    alert:
      '<path d="M12 4 3.5 19h17L12 4z"/><path d="M12 10v4M12 16.5h.01"/>',
    error: '<circle cx="12" cy="12" r="8.5"/><path d="m9 9 6 6M15 9l-6 6"/>',
    circle: '<circle cx="12" cy="12" r="7.5"/>',
    loader: '<path d="M12 3a9 9 0 1 0 9 9"/>',
    lock: '<rect x="5.5" y="10.5" width="13" height="9" rx="2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M18.7 5.3l-1.4 1.4M6.7 17.3l-1.4 1.4"/>',
    moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    theme: '<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor" stroke="none"/>',
    box: '<path d="M12 3 4 7.5v9L12 21l8-4.5v-9L12 3z"/><path d="M4 7.5 12 12l8-4.5M12 12v9"/>',
    help: '<circle cx="12" cy="12" r="8.5"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6M12 17h.01"/>',
    login:
      '<path d="M14 4h4a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-4M10 8l4 4-4 4M14 12H4"/>',
    file: '<path d="M6 3.5h8l4 4V20a1.5 1.5 0 0 1-1.5 1.5h-10A1.5 1.5 0 0 1 5 20V5A1.5 1.5 0 0 1 6.5 3.5z"/><path d="M14 3.5V8h4"/>',
    user: '<circle cx="12" cy="8" r="3.5"/><path d="M5 20a7 7 0 0 1 14 0"/>',
    key: '<circle cx="8" cy="15" r="3.5"/><path d="M10.5 12.5 19 4M15 8l3 3M17 6l2 2"/>',
    message: '<path d="M4 5.5h16v11H9.5L5.5 20v-3.5H4z"/>',
    archive:
      '<rect x="3.5" y="4.5" width="17" height="4" rx="1.5"/><path d="M5 8.5V19a1.5 1.5 0 0 0 1.5 1.5h11A1.5 1.5 0 0 0 19 19V8.5M10 12h4"/>',
    trash:
      '<path d="M4 7h16M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2M6.5 7l1 12A1.5 1.5 0 0 0 9 20.5h6a1.5 1.5 0 0 0 1.5-1.5l1-12M10 11v6M14 11v6"/>',
    restore:
      '<path d="M4 10a8 8 0 1 1 2.3 6.3M4 5v5h5"/>',
  };

  function icon(name, size) {
    var body = ICONS[name] || ICONS.circle;
    var dim = size ? ' width="' + size + '" height="' + size + '"' : "";
    return '<svg viewBox="0 0 24 24" ' + STROKE + dim + ">" + body + "</svg>";
  }

  function hydrateIcons(root) {
    (root || document).querySelectorAll("[data-icon]").forEach(function (el) {
      var name = el.getAttribute("data-icon");
      if (name) el.innerHTML = icon(name);
    });
  }

  function escapeHtml(text) {
    return window.ElaMarkdown.escapeHtml(text);
  }

  var toastRoot = null;
  function toast(message, kind, ms) {
    if (!toastRoot) toastRoot = document.getElementById("toast-root");
    if (!toastRoot) return;
    var el = document.createElement("div");
    el.className = "toast " + (kind || "info");
    el.textContent = String(message == null ? "" : message);
    toastRoot.appendChild(el);
    window.setTimeout(function () {
      el.style.transition = "opacity 180ms ease";
      el.style.opacity = "0";
      window.setTimeout(function () {
        if (el.parentNode) el.parentNode.removeChild(el);
      }, 200);
    }, ms || 2600);
  }

  function formatTokens(value) {
    var n = Number(value || 0);
    if (n >= 1000000) return (n / 1000000).toFixed(1).replace(/\.0$/, "") + "M";
    if (n >= 1000) {
      return n >= 10000 ? Math.round(n / 1000) + "k" : (n / 1000).toFixed(1).replace(/\.0$/, "") + "k";
    }
    return String(n);
  }

  function formatCount(value) {
    var n = Number(value || 0);
    if (n >= 1000000) return (n / 1000000).toFixed(1).replace(/\.0$/, "") + "M";
    if (n >= 10000) return (n / 1000).toFixed(0) + "K";
    if (n >= 1000) return (n / 1000).toFixed(1).replace(/\.0$/, "") + "K";
    return String(n);
  }

  function formatDuration(seconds) {
    var s = Number(seconds || 0);
    if (s < 1) return Math.max(1, Math.round(s * 1000)) + " 毫秒";
    if (s < 10) return (Math.round(s * 10) / 10).toFixed(1).replace(/\.0$/, "") + " 秒";
    if (s < 60) return Math.round(s) + " 秒";
    var m = Math.floor(s / 60);
    return m + " 分 " + Math.round(s - m * 60) + " 秒";
  }

  function parseDate(value) {
    if (!value) return null;
    var date = new Date(value);
    if (isNaN(date.getTime())) return null;
    return date;
  }

  function pad2(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function clock(date) {
    if (!date) return "";
    return pad2(date.getHours()) + ":" + pad2(date.getMinutes());
  }

  function relativeTime(value) {
    var date = parseDate(value);
    if (!date) return "";
    var now = new Date();
    var diff = (now.getTime() - date.getTime()) / 1000;
    if (diff < 0) diff = 0;
    if (diff < 60) return "刚刚";
    if (diff < 3600) return Math.floor(diff / 60) + " 分钟前";
    var sameDay =
      date.getFullYear() === now.getFullYear() &&
      date.getMonth() === now.getMonth() &&
      date.getDate() === now.getDate();
    if (sameDay) return clock(date);
    var yesterday = new Date(now.getTime() - 86400000);
    if (
      date.getFullYear() === yesterday.getFullYear() &&
      date.getMonth() === yesterday.getMonth() &&
      date.getDate() === yesterday.getDate()
    ) {
      return "昨天";
    }
    if (date.getFullYear() === now.getFullYear()) {
      return pad2(date.getMonth() + 1) + "-" + pad2(date.getDate());
    }
    return date.getFullYear() + "-" + pad2(date.getMonth() + 1) + "-" + pad2(date.getDate());
  }

  function baseName(path) {
    var text = String(path || "").replace(/[\\/]+$/, "");
    if (!text) return "";
    var parts = text.split(/[\\/]/);
    return parts[parts.length - 1] || text;
  }

  /* ----------------------------------------------------------- popovers */
  var activePopover = null;

  function closePopover() {
    if (!activePopover) return;
    var entry = activePopover;
    activePopover = null;
    document.removeEventListener("pointerdown", entry.onDown, true);
    document.removeEventListener("keydown", entry.onKey, true);
    window.removeEventListener("resize", entry.onResize);
    if (entry.onClose) entry.onClose();
    if (entry.el.parentNode) entry.el.parentNode.removeChild(entry.el);
  }

  function positionPopover(el, anchor, placement, align) {
    if (!anchor || !anchor.getBoundingClientRect) return;
    var rect = anchor.getBoundingClientRect();
    var width = el.offsetWidth;
    var height = el.offsetHeight;
    var margin = 8;
    var above = placement === "above";
    if (!placement) {
      var spaceBelow = window.innerHeight - rect.bottom;
      above = spaceBelow < height + margin + 24 && rect.top > height + margin + 24;
    }
    var top = above ? rect.top - height - 8 : rect.bottom + 8;
    if (top < margin) top = Math.min(window.innerHeight - height - margin, rect.bottom + 8);
    if (top + height > window.innerHeight - margin) top = Math.max(margin, window.innerHeight - height - margin);
    var left;
    if (align === "right") left = rect.right - width;
    else if (align === "center") left = rect.left + rect.width / 2 - width / 2;
    else left = rect.left;
    if (left + width > window.innerWidth - margin) left = window.innerWidth - width - margin;
    if (left < margin) left = margin;
    el.style.left = Math.round(left) + "px";
    el.style.top = Math.round(top) + "px";
  }

  function openPopover(anchor, render, opts) {
    opts = opts || {};
    if (activePopover && activePopover.anchor === anchor) {
      closePopover();
      return null;
    }
    closePopover();
    var root = document.getElementById("popover-root");
    var el = document.createElement("div");
    el.className = "popover" + (opts.wide ? " wide" : "");
    el.setAttribute("role", "menu");
    root.appendChild(el);
    var entry = {
      el: el,
      anchor: anchor,
      onDown: function (event) {
        if (el.contains(event.target)) return;
        if (anchor && anchor.contains && anchor.contains(event.target)) return;
        closePopover();
      },
      onKey: function (event) {
        if (event.key === "Escape") {
          event.stopPropagation();
          closePopover();
        }
      },
      onResize: function () {
        closePopover();
      },
      onClose: opts.onClose || null,
    };
    activePopover = entry;
    render(el, closePopover);
    positionPopover(el, anchor, opts.placement, opts.align);
    window.setTimeout(function () {
      if (!activePopover || activePopover !== entry) return;
      document.addEventListener("pointerdown", entry.onDown, true);
      document.addEventListener("keydown", entry.onKey, true);
      window.addEventListener("resize", entry.onResize);
    }, 0);
    var focusable = el.querySelector("input");
    if (focusable) window.setTimeout(function () { focusable.focus(); }, 10);
    return el;
  }

  /* -------------------------------------------------------------- modals */
  var activeModal = null;

  function closeModal(silent) {
    if (!activeModal) return;
    var entry = activeModal;
    activeModal = null;
    document.removeEventListener("keydown", entry.onKey, true);
    if (entry.el.parentNode) entry.el.parentNode.removeChild(entry.el);
    if (!silent) {
      if (entry.opts.onClose) entry.opts.onClose();
      var app = window.ElaApp;
      if (app && app.maybeShowBlocking) {
        window.setTimeout(function () { app.maybeShowBlocking(); }, 0);
      }
    }
  }

  function openModal(opts) {
    closeModal(true);
    closePopover();
    var root = document.getElementById("modal-root");
    var backdrop = document.createElement("div");
    backdrop.className = "modal-backdrop";
    var modal = document.createElement("div");
    modal.className = "modal" + (opts.wide ? " wide" : "");
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    var head = document.createElement("div");
    head.className = "modal-head";
    var titles = document.createElement("div");
    var title = document.createElement("div");
    title.className = "modal-title";
    title.textContent = opts.title || "";
    titles.appendChild(title);
    if (opts.subtitle) {
      var sub = document.createElement("div");
      sub.className = "modal-sub";
      sub.textContent = opts.subtitle;
      titles.appendChild(sub);
    }
    head.appendChild(titles);
    if (opts.dismissible !== false) {
      var closeBtn = document.createElement("button");
      closeBtn.className = "icon-btn";
      closeBtn.title = "关闭";
      closeBtn.innerHTML = icon("x");
      closeBtn.addEventListener("click", function () {
        closeModal();
      });
      head.appendChild(closeBtn);
    }
    modal.appendChild(head);
    var body = document.createElement("div");
    body.className = "modal-body";
    modal.appendChild(body);
    var footer = null;
    if (opts.footer !== false) {
      footer = document.createElement("div");
      footer.className = "modal-foot";
      modal.appendChild(footer);
    }
    backdrop.appendChild(modal);
    root.appendChild(backdrop);
    var entry = {
      el: backdrop,
      opts: opts,
      backdrop: backdrop,
      modal: modal,
      body: body,
      footer: footer,
      titleEl: title,
      head: head,
      onKey: function (event) {
        if (opts.onKey) opts.onKey(event, closeModal);
        if (event.key === "Escape" && opts.dismissible !== false && !opts.onKey) {
          event.stopPropagation();
          closeModal();
        }
      },
    };
    activeModal = entry;
    if (opts.dismissible !== false) {
      backdrop.addEventListener("mousedown", function (event) {
        if (event.target === backdrop) closeModal();
      });
    }
    document.addEventListener("keydown", entry.onKey, true);
    if (opts.render) opts.render(entry, closeModal);
    var focusable = modal.querySelector("input, textarea, select, button.primary");
    if (focusable) window.setTimeout(function () { focusable.focus(); }, 20);
    return entry;
  }

  function modalOpen() {
    return Boolean(activeModal);
  }

  function copyText(text, okMessage) {
    var value = String(text == null ? "" : text);
    function fallback() {
      var area = document.createElement("textarea");
      area.value = value;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      try {
        document.execCommand("copy");
      } catch (err) {
        /* ignore */
      }
      document.body.removeChild(area);
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(value).then(
        function () { toast(okMessage || "已复制", "success", 1500); },
        function () { fallback(); toast(okMessage || "已复制", "success", 1500); }
      );
    } else {
      fallback();
      toast(okMessage || "已复制", "success", 1500);
    }
  }

  window.ElaUI = {
    icon: icon,
    icons: ICONS,
    hydrateIcons: hydrateIcons,
    escapeHtml: escapeHtml,
    toast: toast,
    formatTokens: formatTokens,
    formatCount: formatCount,
    formatDuration: formatDuration,
    relativeTime: relativeTime,
    clock: clock,
    parseDate: parseDate,
    baseName: baseName,
    openPopover: openPopover,
    closePopover: closePopover,
    openModal: openModal,
    closeModal: closeModal,
    modalOpen: modalOpen,
    copyText: copyText,
  };
})();
