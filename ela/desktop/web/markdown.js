/* Minimal, dependency-free Markdown renderer for the desktop transcript. */
(function () {
  "use strict";

  function escapeHtml(text) {
    return String(text == null ? "" : text).replace(/[&<>"']/g, function (ch) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch];
    });
  }

  var KEYWORDS = new Set(
    (
      "const let var function return if else for while do switch case break continue new class extends " +
      "import export from default async await try catch finally throw typeof instanceof in of this super null " +
      "undefined true false void yield static get set interface type enum implements public private protected " +
      "readonly namespace declare abstract as is keyof infer def elif lambda pass with yield None True False " +
      "and or not except finally raise global nonlocal assert del class from import self param foreach begin " +
      "end elseif function param process param return using struct fn pub mod impl trait match where use crate " +
      "SELECT FROM WHERE INSERT UPDATE DELETE JOIN ON GROUP BY ORDER LIMIT"
    ).split(/\s+/)
  );

  var HASH_LANGS = new Set([
    "py", "python", "sh", "bash", "shell", "zsh", "ps1", "powershell", "pwsh",
    "yaml", "yml", "toml", "rb", "ruby", "r", "ini", "conf", "dockerfile", "makefile",
  ]);

  function highlight(code, lang) {
    var norm = String(lang || "").toLowerCase();
    if (!code) return "";
    var comment = HASH_LANGS.has(norm)
      ? "#[^\\n]*"
      : "\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?\\*\\/";
    var re;
    try {
      re = new RegExp(
        "(" + comment + ")|(\"(?:\\\\.|[^\"\\\\\\n])*\"|'(?:\\\\.|[^'\\\\\\n])*'|`(?:\\\\.|[^`\\\\])*`)|\\b(\\d+(?:\\.\\d+)?)\\b|\\b([A-Za-z_$][\\w$]*)\\b",
        "g"
      );
    } catch (err) {
      return escapeHtml(code);
    }
    var out = "";
    var last = 0;
    var match;
    while ((match = re.exec(code))) {
      out += escapeHtml(code.slice(last, match.index));
      last = re.lastIndex;
      if (match[1]) {
        out += '<span class="tok-com">' + escapeHtml(match[0]) + "</span>";
      } else if (match[2]) {
        out += '<span class="tok-str">' + escapeHtml(match[0]) + "</span>";
      } else if (match[3]) {
        out += '<span class="tok-num">' + escapeHtml(match[0]) + "</span>";
      } else {
        var word = match[4];
        if (KEYWORDS.has(word)) {
          out += '<span class="tok-kw">' + escapeHtml(word) + "</span>";
        } else if (code[re.lastIndex] === "(") {
          out += '<span class="tok-fn">' + escapeHtml(word) + "</span>";
        } else {
          out += escapeHtml(word);
        }
      }
    }
    out += escapeHtml(code.slice(last));
    return out;
  }

  function extractCodeSpans(src, codes) {
    var out = "";
    var i = 0;
    while (i < src.length) {
      if (src[i] === "`") {
        var run = 1;
        while (src[i + run] === "`") run++;
        var fence = src.slice(i, i + run);
        var search = i + run;
        var end = -1;
        while (true) {
          var idx = src.indexOf(fence, search);
          if (idx < 0) break;
          if (src[idx + run] !== "`" && (idx === 0 || src[idx - 1] !== "`")) {
            end = idx;
            break;
          }
          search = idx + 1;
        }
        if (end >= 0) {
          var code = src.slice(i + run, end);
          if (code.length > 1 && code.charAt(0) === " " && code.charAt(code.length - 1) === " " && code.trim()) {
            code = code.slice(1, -1);
          }
          codes.push('<code class="inline">' + escapeHtml(code) + "</code>");
          out += "\u0000" + (codes.length - 1) + "\u0000";
          i = end + run;
          continue;
        }
      }
      out += src[i];
      i++;
    }
    return out;
  }

  function renderInline(src) {
    var codes = [];
    var text = extractCodeSpans(String(src == null ? "" : src), codes);
    text = escapeHtml(text);
    text = text.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, function (_, label, url) {
      return '<a href="' + url + '" target="_blank" rel="noreferrer">' + label + "</a>";
    });
    text = text.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
    text = text.replace(/__([^_\n]+)__/g, "<strong>$1</strong>");
    text = text.replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
    text = text.replace(/~~([^~\n]+)~~/g, "<del>$1</del>");
    text = text.replace(/\u0000(\d+)\u0000/g, function (_, index) {
      return codes[Number(index)] || "";
    });
    return text;
  }

  function splitTableRow(line) {
    var text = line.trim();
    if (text.startsWith("|")) text = text.slice(1);
    if (text.endsWith("|")) text = text.slice(0, -1);
    var cells = [];
    var cur = "";
    for (var i = 0; i < text.length; i++) {
      var ch = text[i];
      if (ch === "\\" && text[i + 1] === "|") {
        cur += "|";
        i++;
        continue;
      }
      if (ch === "|") {
        cells.push(cur.trim());
        cur = "";
        continue;
      }
      cur += ch;
    }
    cells.push(cur.trim());
    return cells;
  }

  function isTableSep(line) {
    if (!line || line.indexOf("|") < 0 || line.indexOf("-") < 0) return false;
    return /^[\s|:-]+$/.test(line);
  }

  function tableHtml(header, rows) {
    var html = '<div class="table-wrap"><table><thead><tr>';
    header.forEach(function (cell) {
      html += "<th>" + renderInline(cell) + "</th>";
    });
    html += "</tr></thead><tbody>";
    rows.forEach(function (row) {
      html += "<tr>";
      for (var i = 0; i < header.length; i++) {
        html += "<td>" + renderInline(row[i] == null ? "" : row[i]) + "</td>";
      }
      html += "</tr>";
    });
    html += "</tbody></table></div>";
    return html;
  }

  function codeCard(code, lang) {
    var label = String(lang || "").trim();
    var body = label ? highlight(code, label) : escapeHtml(code);
    return (
      '<div class="code-card"><div class="code-head"><span class="code-lang">' +
      escapeHtml(label || "text") +
      '</span><button class="code-copy" data-copy-code="1" title="复制代码">' +
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="11" height="11" rx="2"></rect><path d="M5 15V6a2 2 0 0 1 2-2h9"></path></svg>' +
      "</button></div><pre class=\"code-pre\"><code>" +
      body +
      "</code></pre></div>"
    );
  }

  function buildList(items) {
    var base = items[0].indent;
    var ordered = items[0].ordered;
    var hasTask = items.some(function (item) {
      return item.task !== null && item.indent === base;
    });
    var html = ordered ? "<ol>" : hasTask ? '<ul class="task-list">' : "<ul>";
    var i = 0;
    while (i < items.length) {
      var item = items[i];
      if (item.indent < base) break;
      if (item.indent > base) {
        // Should not happen for the first item of a level; skip defensively.
        i++;
        continue;
      }
      i++;
      var children = [];
      while (i < items.length && items[i].indent > base) {
        children.push(items[i]);
        i++;
      }
      var inner = children.length ? buildList(children) : "";
      if (item.task !== null) {
        html +=
          '<li class="task-item"><span class="task-box ' +
          (item.task ? "checked" : "") +
          '"></span><div>' +
          renderInline(item.text) +
          inner +
          "</div></li>";
      } else {
        html += "<li>" + renderInline(item.text) + inner + "</li>";
      }
    }
    html += ordered ? "</ol>" : "</ul>";
    return html;
  }

  function renderList(lines, start) {
    var items = [];
    var i = start;
    while (i < lines.length) {
      var line = lines[i];
      if (!line.trim()) break;
      var match = line.match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
      if (!match) break;
      var indent = match[1].replace(/\t/g, "  ").length;
      var ordered = /\d/.test(match[2]);
      var text = match[3];
      var task = null;
      var taskMatch = text.match(/^\[([ xX])\]\s+(.*)$/);
      if (taskMatch) {
        task = taskMatch[1].toLowerCase() === "x";
        text = taskMatch[2];
      }
      items.push({ indent: indent, ordered: ordered, text: text, task: task });
      i++;
      while (i < lines.length && lines[i].trim() && !/^\s*([-*+]|\d+[.)])\s+/.test(lines[i])) {
        var nextIndent = lines[i].match(/^\s*/)[0].replace(/\t/g, "  ").length;
        if (nextIndent > indent) {
          items[items.length - 1].text += " " + lines[i].trim();
          i++;
        } else {
          break;
        }
      }
    }
    if (!items.length) return ["", start + 1];
    return [buildList(items), i];
  }

  function renderMarkdown(src) {
    var lines = String(src == null ? "" : src).replace(/\r\n?/g, "\n").split("\n");
    var html = "";
    var i = 0;
    var n = lines.length;
    while (i < n) {
      var line = lines[i];
      if (!line.trim()) {
        i++;
        continue;
      }
      var fence = line.match(/^\s*(```|~~~)\s*([\w+#.-]*)\s*$/);
      if (fence) {
        var marker = fence[1];
        var lang = fence[2] || "";
        i++;
        var body = [];
        var closeRe = new RegExp("^\\s*" + marker);
        while (i < n && !closeRe.test(lines[i])) {
          body.push(lines[i]);
          i++;
        }
        if (i < n) i++;
        html += codeCard(body.join("\n"), lang);
        continue;
      }
      var heading = line.match(/^(#{1,6})\s+(.*)$/);
      if (heading) {
        var level = Math.min(6, heading[1].length);
        html += "<h" + level + ">" + renderInline(heading[2]) + "</h" + level + ">";
        i++;
        continue;
      }
      if (/^\s*([-*_])\s*(\1\s*){2,}$/.test(line)) {
        html += "<hr>";
        i++;
        continue;
      }
      if (/^\s*>\s?/.test(line)) {
        var quote = [];
        while (i < n && /^\s*>\s?/.test(lines[i])) {
          quote.push(lines[i].replace(/^\s*>\s?/, ""));
          i++;
        }
        html += "<blockquote>" + renderMarkdown(quote.join("\n")) + "</blockquote>";
        continue;
      }
      if (line.indexOf("|") >= 0 && i + 1 < n && isTableSep(lines[i + 1])) {
        var header = splitTableRow(line);
        i += 2;
        var rows = [];
        while (i < n && lines[i].trim() && lines[i].indexOf("|") >= 0) {
          rows.push(splitTableRow(lines[i]));
          i++;
        }
        html += tableHtml(header, rows);
        continue;
      }
      if (/^\s*([-*+]|\d+[.)])\s+/.test(line)) {
        var result = renderList(lines, i);
        html += result[0];
        i = result[1];
        continue;
      }
      var para = [];
      while (
        i < n &&
        lines[i].trim() &&
        !/^\s*(```|~~~)/.test(lines[i]) &&
        !/^(#{1,6})\s+/.test(lines[i]) &&
        !/^\s*>\s?/.test(lines[i]) &&
        !/^\s*([-*+]|\d+[.)])\s+/.test(lines[i]) &&
        !/^\s*([-*_])\s*(\1\s*){2,}$/.test(lines[i])
      ) {
        para.push(lines[i]);
        i++;
      }
      if (para.length) {
        html += "<p>" + para.map(renderInline).join("<br>") + "</p>";
      } else {
        html += "<p>" + renderInline(line) + "</p>";
        i++;
      }
    }
    return html;
  }

  window.ElaMarkdown = {
    escapeHtml: escapeHtml,
    highlight: highlight,
    renderInline: renderInline,
    renderMarkdown: renderMarkdown,
  };
})();
