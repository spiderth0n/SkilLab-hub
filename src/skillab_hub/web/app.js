/* SkilLab hub PWA: browse, search, export-preview and diff a static skill library. No build step. */
"use strict";
(function () {
  var state = { index: null, cache: {} };
  var view = document.getElementById("view");
  var chips = document.getElementById("chips");
  var q = document.getElementById("q");

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function enc(s) { return encodeURIComponent(s); }
  function getJSON(url) {
    return fetch(url).then(function (r) { if (!r.ok) throw new Error(url + ": " + r.status); return r.json(); });
  }
  function skillData(name) {
    if (state.cache[name]) return Promise.resolve(state.cache[name]);
    return getJSON("data/skills/" + enc(name) + ".json").then(function (d) { state.cache[name] = d; return d; });
  }

  /* --- search (mirrors registry.py scoring) --- */
  var STOP = "a an the and or of to for in on with by from is are be this that it as at your you i me my we our use used using when user users asks ask skill skills can will should into any some please".split(" ");
  function stem(t) {
    if (t.length > 4 && /ies$/.test(t)) return t.slice(0, -3) + "y";
    if (t.length > 3 && /s$/.test(t) && !/ss$/.test(t)) return t.slice(0, -1);
    return t;
  }
  function tokens(s) { return (String(s || "").toLowerCase().match(/[a-z0-9]+/g) || []).map(stem); }
  function count(list, t) { var n = 0; for (var i = 0; i < list.length; i++) if (list[i] === t) n++; return n; }
  function search(query) {
    var all = tokens(query), qs = all.filter(function (t) { return STOP.indexOf(t) < 0; });
    if (!qs.length) qs = all;
    if (!qs.length) return state.index.skills.slice();
    var full = [], part = [];
    state.index.skills.forEach(function (s) {
      var name = tokens(s.name), tags = tokens((s.tags || []).join(" ")), desc = tokens(s.description), body = tokens(s.text);
      var words = desc.concat(body), score = 0, hit = 0;
      qs.forEach(function (t) {
        var x = 0;
        if (name.indexOf(t) >= 0) x += 8; else if (name.some(function (n) { return n.indexOf(t) === 0; })) x += 4;
        if (tags.indexOf(t) >= 0) x += 6;
        x += 3 * Math.min(3, count(desc, t)) + Math.min(5, count(body, t));
        if (!x && t.length >= 3 && words.some(function (w) { return w.indexOf(t) === 0; })) x = 1;
        if (x) { hit++; score += x; }
      });
      if (score) (hit === qs.length ? full : part).push({ s: s, score: score });
    });
    var pool = full.length ? full : part;
    pool.sort(function (a, b) { return b.score - a.score || a.s.name.localeCompare(b.s.name); });
    return pool.map(function (o) { return o.s; });
  }

  /* --- suggestion chips --- */
  function chipFor(s) {
    if (s.href || s.copy) return s;
    var i = s.intent || {}, a = i.args || {};
    if (i.action === "show") return { text: s.text, href: "#/skill/" + enc(a.skill) };
    if (i.action === "search") return { text: s.text, href: "#/search/" + enc(a.query) };
    if (i.action === "list") return { text: s.text, href: "#/" };
    if (i.action === "diff" && a.versions && a.versions.length === 2)
      return { text: s.text, href: "#/diff/" + enc(a.skill) + "/" + enc(a.versions[0]) + "/" + enc(a.versions[1]) };
    if (i.action === "convert") return { text: s.text, href: "#/skill/" + enc(a.skill) + "/export/" + enc(a.to) };
    if (i.action === "versions") return { text: s.text, href: "#/skill/" + enc(a.skill) + "/history" };
    return s.command ? { text: s.text, copy: s.command } : { text: s.text };
  }
  function setChips(list) {
    chips.innerHTML = "";
    (list || []).slice(0, 6).forEach(function (s) {
      var c = chipFor(s), el;
      if (c.href) { el = document.createElement("a"); el.href = c.href; }
      else {
        el = document.createElement("button"); el.type = "button";
        if (c.copy) { el.title = "Copy: " + c.copy; el.addEventListener("click", function () { copy(c.copy, el); }); }
      }
      el.className = "chip"; el.textContent = c.text; chips.appendChild(el);
    });
    chips.hidden = !chips.children.length;
  }
  function copy(text, el) {
    if (!navigator.clipboard) return;
    navigator.clipboard.writeText(text).then(function () {
      var old = el.textContent; el.textContent = "Copied"; setTimeout(function () { el.textContent = old; }, 1200);
    });
  }

  /* --- tiny Markdown renderer (headings, lists, code, quotes, inline code/bold/links) --- */
  function inline(s) {
    return esc(s).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" rel="noopener">$1</a>');
  }
  function md(src) {
    var out = [], lines = String(src || "").split("\n"), listTag = null, para = [];
    function endPara() { if (para.length) { out.push("<p>" + inline(para.join(" ")) + "</p>"); para = []; } }
    function endList() { if (listTag) { out.push("</" + listTag + ">"); listTag = null; } }
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i], m;
      if (/^\s*(```|~~~)/.test(line)) {
        endPara(); endList();
        var buf = []; i++;
        while (i < lines.length && !/^\s*(```|~~~)/.test(lines[i])) { buf.push(lines[i]); i++; }
        out.push("<pre><code>" + esc(buf.join("\n")) + "</code></pre>");
        continue;
      }
      if ((m = /^(#{1,6})\s+(.*)$/.exec(line))) {
        endPara(); endList();
        var lv = Math.min(6, m[1].length + 1);
        out.push("<h" + lv + ">" + inline(m[2]) + "</h" + lv + ">");
        continue;
      }
      if ((m = /^\s*([-*]|\d+\.)\s+(.*)$/.exec(line))) {
        endPara();
        var tag = /\d/.test(m[1]) ? "ol" : "ul";
        if (listTag !== tag) { endList(); out.push("<" + tag + ">"); listTag = tag; }
        out.push("<li>" + inline(m[2]) + "</li>");
        continue;
      }
      if ((m = /^>\s?(.*)$/.exec(line))) { endPara(); endList(); out.push("<blockquote>" + inline(m[1]) + "</blockquote>"); continue; }
      if (!line.trim()) { endPara(); endList(); continue; }
      endList(); para.push(line.trim());
    }
    endPara(); endList();
    return out.join("\n");
  }
  function tagsHtml(tags) { return (tags || []).map(function (t) { return '<a class="tag" href="#/search/' + enc(t) + '">' + esc(t) + "</a>"; }).join(""); }

  /* --- views --- */
  function showList(query) {
    var results = search(query);
    var head = query ? "<p class=muted>" + results.length + " result" + (results.length === 1 ? "" : "s") + " for <strong>" + esc(query) + "</strong></p>"
      : "<p class=muted>" + state.index.skills.length + " skills &middot; " + state.index.formats.length + " export formats</p>";
    var cards = results.map(function (s) {
      return '<li><a class="card" href="#/skill/' + enc(s.name) + '"><h2>' + esc(s.name) + ' <span class="ver">' + esc(s.version) +
        "</span></h2><div>" + esc(s.description) + "</div><div>" + (s.tags || []).map(function (t) { return '<span class="tag">' + esc(t) + "</span>"; }).join("") +
        (s.lint ? ' <span class="badge">' + s.lint + " lint</span>" : "") + "</div></a></li>";
    }).join("");
    view.innerHTML = head + '<ul class="cards">' + cards + "</ul>";
    if (!query) return setChips(state.index.suggestions);
    var c = [];
    if (results.length) {
      c.push({ text: "Open " + results[0].name, href: "#/skill/" + enc(results[0].name) });
      c.push({ text: "Export " + results[0].name + " to Gemini", href: "#/skill/" + enc(results[0].name) + "/export/gemini" });
      if (results.length > 1) c.push({ text: (results.length - 1) + " similar skill" + (results.length > 2 ? "s" : ""), href: "#/skill/" + enc(results[1].name) });
    } else {
      c.push({ text: "Show all skills", href: "#/" });
      state.index.tags.slice(0, 4).forEach(function (t) { c.push({ text: "Tag: " + t, href: "#/search/" + enc(t) }); });
    }
    setChips(c);
  }

  function showSkill(name, tab, arg) {
    skillData(name).then(function (d) {
      var latest = d.versions[d.versions.length - 1];
      var ver = latest;
      if (tab === "overview" && arg) d.versions.forEach(function (v) { if (v.version === arg) ver = v; });
      var tabs = [["overview", "Overview"], ["files", "Files (" + ver.files.length + ")"], ["lint", "Lint (" + ver.lint.length + ")"], ["export", "Export"], ["history", "History"]];
      var h = '<article><h1>' + esc(d.name) + ' <span class="ver">' + esc(ver.version) + '</span></h1><p>' + esc(ver.description) + "</p><p>" + tagsHtml(ver.tags) + "</p>";
      h += '<nav class="tabs" role="tablist">' + tabs.map(function (t) {
        return '<a role="tab" href="#/skill/' + enc(d.name) + "/" + t[0] + '" aria-selected="' + (t[0] === tab) + '">' + esc(t[1]) + "</a>";
      }).join("") + "</nav><section>";
      var extra = [];
      if (tab === "files") {
        h += ver.files.length ? "<ul>" + ver.files.map(function (f) { return "<li><code>" + esc(f.path) + "</code> <span class=muted>" + f.size + " B" + (f.executable ? ", executable" : "") + "</span></li>"; }).join("") + "</ul>" : "<p class=muted>SKILL.md only.</p>";
      } else if (tab === "lint") {
        h += ver.lint.length ? ver.lint.map(function (i) {
          return '<div class="issue ' + esc(i.severity) + '"><strong>' + esc(i.code) + "</strong> " + esc(i.message) + (i.hint ? '<div class="muted">' + esc(i.hint) + "</div>" : "") + "</div>";
        }).join("") : "<p>No issues.</p>";
        if (ver.suggested_description) {
          h += '<h3>Suggested description</h3><pre id="sugg">' + esc(ver.suggested_description) + '</pre><button class="btn" id="copysugg" type="button">Copy</button>';
          extra.push({ text: "Copy suggested description", copy: ver.suggested_description });
        }
      } else if (tab === "export") {
        var fmt = d.exports[arg] ? arg : "cursor", ex = d.exports[fmt];
        h += '<div class="row"><label for="fmt">Format</label><select id="fmt">' + Object.keys(d.exports).map(function (k) {
          return '<option value="' + esc(k) + '"' + (k === fmt ? " selected" : "") + ">" + esc(d.exports[k].label) + "</option>";
        }).join("") + '</select><button class="btn" id="copyex" type="button">Copy</button></div>';
        h += "<p class=muted><code>" + esc(ex.main) + "</code>" + (ex.files.length > 1 ? " + " + (ex.files.length - 1) + " more file(s)" : "") + "</p>";
        h += ex.warnings.map(function (w) { return '<p class="warn">&#9888; ' + esc(w) + "</p>"; }).join("");
        h += "<pre><code>" + esc(ex.text) + "</code></pre>";
        h += "<p class=muted>Locally: <code>skillab-hub install " + esc(d.name) + " --to " + esc(fmt) + " --target .</code></p>";
        Object.keys(d.exports).filter(function (k) { return k !== fmt; }).slice(0, 3).forEach(function (k) {
          extra.push({ text: "Also export to " + d.exports[k].label, href: "#/skill/" + enc(d.name) + "/export/" + enc(k) });
        });
      } else if (tab === "history") {
        h += "<ol reversed>" + d.versions.slice().reverse().map(function (v, i, arr) {
          var prev = arr[i + 1];
          return "<li><a href=\"#/skill/" + enc(d.name) + "/overview/" + enc(v.version) + "\"><strong>" + esc(v.version) + "</strong></a> <span class=muted>" + esc(v.added) + "</span> " + esc(v.message) +
            (prev ? ' &middot; <a href="#/diff/' + enc(d.name) + "/" + enc(prev.version) + "/" + enc(v.version) + '">diff vs ' + esc(prev.version) + "</a>" : "") + "</li>";
        }).join("") + "</ol>";
      } else {
        if (d.versions.length > 1) {
          h += '<div class="row"><label for="ver">Version</label><select id="ver">' + d.versions.map(function (v) {
            return '<option' + (v.version === ver.version ? " selected" : "") + ">" + esc(v.version) + "</option>";
          }).join("") + "</select></div>";
        }
        h += md(ver.body);
      }
      view.innerHTML = h + "</section></article>";
      var sel = document.getElementById("ver");
      if (sel) sel.addEventListener("change", function () { location.hash = "#/skill/" + enc(d.name) + "/overview/" + enc(sel.value); });
      var f = document.getElementById("fmt");
      if (f) f.addEventListener("change", function () { location.hash = "#/skill/" + enc(d.name) + "/export/" + enc(f.value); });
      var ce = document.getElementById("copyex");
      if (ce) ce.addEventListener("click", function () { copy(d.exports[f.value].text, ce); });
      var cs = document.getElementById("copysugg");
      if (cs) cs.addEventListener("click", function () { copy(ver.suggested_description, cs); });
      setChips(extra.concat(d.suggestions || []));
      view.focus();
    }).catch(fail);
  }

  function showDiff(name, a, b) {
    skillData(name).then(function (d) {
      var key = a + ".." + b, diff = d.diffs[key];
      var h = '<h1><a href="#/skill/' + enc(name) + '">' + esc(name) + "</a> " + esc(a) + " &rarr; " + esc(b) + "</h1>";
      if (!diff) {
        h += "<p class=muted>This static build has diffs between consecutive versions only. Run <code>skillab-hub diff " + esc(name) + "@" + esc(a) + " " + esc(name) + "@" + esc(b) + "</code> locally.</p>";
      } else {
        var f = Object.keys(diff.fields);
        h += "<p>" + (f.length ? "Changed: " + esc(f.join(", ")) + ". " : "") + "+" + diff.stats.added_lines + " / -" + diff.stats.removed_lines + " lines.</p>";
        h += '<pre class="diff">' + diff.patch.split("\n").map(function (l) {
          var c = /^(\+\+\+|---|@@)/.test(l) ? "h" : l[0] === "+" ? "a" : l[0] === "-" ? "d" : "";
          return '<span class="' + c + '">' + (esc(l) || " ") + "</span>";
        }).join("") + "</pre>";
      }
      view.innerHTML = h;
      setChips([{ text: "Open " + name + " " + b, href: "#/skill/" + enc(name) + "/overview/" + enc(b) },
        { text: "History of " + name, href: "#/skill/" + enc(name) + "/history" },
        { text: "Install " + name + "@" + b, copy: "skillab-hub install " + name + "@" + b + " --target skills" }]);
    }).catch(fail);
  }

  function fail(err) { view.innerHTML = '<p class="warn">Could not load: ' + esc(err.message) + '</p><p><a href="#/">Back to all skills</a></p>'; setChips([{ text: "Show all skills", href: "#/" }]); }

  function route() {
    if (!state.index) return;
    var parts = location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
    if (parts[0] === "skill" && parts[1]) return showSkill(parts[1], parts[2] || "overview", parts[3]);
    if (parts[0] === "diff" && parts[1]) return showDiff(parts[1], parts[2], parts[3]);
    if (parts[0] === "search") { q.value = parts.slice(1).join("/"); return showList(q.value); }
    q.value = "";
    showList("");
  }

  var timer = null;
  q.addEventListener("input", function () {
    clearTimeout(timer);
    timer = setTimeout(function () {
      var v = q.value.trim();
      history.replaceState(null, "", v ? "#/search/" + enc(v) : "#/");
      showList(v);
    }, 120);
  });
  window.addEventListener("hashchange", route);
  getJSON("data/index.json").then(function (idx) { state.index = idx; route(); }).catch(fail);
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(function () {});
})();
