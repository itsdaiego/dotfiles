/* Editor features for the code map: cursor and Vim keys, "/" search, go to definition,
 * the Cmd+K finder, fonts, and "Ask Pi" chat windows. Inlined into the page by code_map.py.
 *
 * Ask Pi talks to whatever is available:
 *   - window.__CODE_MAP_BRIDGE__ (code_map.py serve): live chats with Pi in RPC mode.
 *   - a Pi Pocket artifact frame: a follow-up in the session's message box.
 *   - neither: the prompt is copied, with the command that starts the local server.
 * All text from the map, the code, and Pi is set with textContent, never as HTML. */
(function () {
  "use strict";
  const CM = window.__codeMap;
  if (!CM) return;
  const { DATA, state, el } = CM;
  const LIFE = window.__cmLife;
  const ON = { signal: LIFE.signal };
  const BRIDGE = window.__CODE_MAP_BRIDGE__ || null;
  // The hub serves each map under /m/<id>; every API call and link goes under that prefix.
  const BASE = (BRIDGE && BRIDGE.base) || "";
  const FRAMED = window.parent !== window;
  const IS_MAC = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent);
  const $ = (id) => document.getElementById(id);
  const code = $("code");
  const isWord = (ch) => /[A-Za-z0-9_$]/.test(ch || "");
  const HL = typeof CSS !== "undefined" && CSS.highlights && typeof Highlight !== "undefined";
  const IS_FIREFOX = /Firefox\//.test(navigator.userAgent);

  // Page zoom. The map opens at a chosen total zoom (170% by default). Firefox already zooms each
  // site by its saved level, so the page scales itself by the difference. Under CSS zoom, mouse and
  // layout coordinates are in zoomed pixels, so positions set in CSS are divided by the scale.
  let scale = 1;
  function measureScale() {
    const probe = el("div"); probe.style.cssText = "position:absolute;left:0;top:0;width:100px;height:1px;visibility:hidden";
    document.body.appendChild(probe); const s = probe.getBoundingClientRect().width / 100; probe.remove();
    return s > 0.1 ? s : 1;
  }
  // The visible area in the page's own CSS pixels. Browsers disagree on whether innerWidth
  // includes CSS zoom, so measure a fixed element that covers the window instead.
  function viewport() {
    const probe = el("div"); probe.style.cssText = "position:fixed;inset:0;visibility:hidden;pointer-events:none";
    document.body.appendChild(probe); const r = probe.getBoundingClientRect(); probe.remove();
    return { w: r.width / scale, h: r.height / scale };
  }
  function fitApp() {
    const root = document.documentElement.style;
    if (scale === 1) { root.removeProperty("--app-w"); root.removeProperty("--app-h"); return; }
    const v = viewport(); root.setProperty("--app-w", v.w + "px"); root.setProperty("--app-h", v.h + "px");
  }
  function fitHeader() {
    const head = document.querySelector("header");
    head.classList.remove("tight", "tighter");
    if (head.scrollWidth > head.clientWidth + 1) head.classList.add("tight");
    if (head.scrollWidth > head.clientWidth + 1) head.classList.add("tighter");
  }
  window.addEventListener("resize", () => { fitApp(); fitHeader(); window.scrollTo(0, 0); }, ON);
  // scrollIntoView can scroll a container that hides its overflow; the app itself never scrolls.
  document.querySelector(".app").addEventListener("scroll", (e) => { e.currentTarget.scrollLeft = 0; e.currentTarget.scrollTop = 0; });
  function browserZoom() { return IS_FIREFOX ? Number((BRIDGE && BRIDGE.browserZoom) || DATA.browserZoom || 1) : 1; }
  window.__cmScale = () => scale;

  // ------------------------------------------------------------ small helpers
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) {} }
  function toast(text) {
    let t = $("cm-toast");
    if (!t) { t = el("div", "cm-toast"); t.id = "cm-toast"; document.body.appendChild(t); }
    t.textContent = text; t.classList.add("on");
    clearTimeout(t._timer); t._timer = setTimeout(() => t.classList.remove("on"), 2600);
  }
  async function api(path) {
    const r = await fetch(BASE + path, { headers: { "X-Code-Map-Token": BRIDGE.token, "X-Code-Map-Page": BRIDGE.page || "" } });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || r.statusText);
    return d;
  }
  async function post(path, body) {
    const r = await fetch(BASE + path, { method: "POST", headers: { "Content-Type": "application/json", "X-Code-Map-Token": BRIDGE.token, "X-Code-Map-Page": BRIDGE.page || "" }, body: JSON.stringify(body || {}) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || r.statusText);
    return d;
  }
  function setHighlight(name, ranges) {
    if (!HL) return;
    if (!ranges || !ranges.length) CSS.highlights.delete(name);
    else CSS.highlights.set(name, new Highlight(...ranges));
  }
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) {}
    const ta = el("textarea"); ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0"; document.body.appendChild(ta); ta.select();
    let ok = false; try { ok = document.execCommand("copy"); } catch (e) {} ta.remove(); return ok;
  }

  // ------------------------------------------------------------ preferences
  // Saved in localStorage, in the page itself (baked in at render time), and, when served,
  // in ~/.config/code-map/prefs.json, so a choice follows every map and every server port.
  const FONT_OK = /^[A-Za-z0-9][A-Za-z0-9 ._+-]{0,79}$/;
  let prefs = {};
  function readLocalPrefs() { try { return JSON.parse(lsGet("code-map-prefs") || "{}") || {}; } catch (e) { return {}; } }
  function newest(...sets) { return sets.filter(Boolean).reduce((best, p) => ((p.at || 0) >= (best.at || 0) ? p : best), {}); }
  function applyPrefs(p) {
    prefs = { ...p };
    const root = document.documentElement.style;
    root.setProperty("--ui", prefs.uiFont && FONT_OK.test(prefs.uiFont) ? `"${prefs.uiFont}", var(--ui-stack)` : "var(--ui-stack)");
    root.setProperty("--mono", prefs.codeFont && FONT_OK.test(prefs.codeFont) ? `"${prefs.codeFont}", var(--mono-stack)` : "var(--mono-stack)");
    if (prefs.codeSize) root.setProperty("--code-size", prefs.codeSize + "px"); else root.removeProperty("--code-size");
    const target = (prefs.zoom || DATA.defaultZoom || 100) / 100, factor = target / browserZoom();
    const applied = Math.abs(factor - 1) > 0.01 ? Math.round(factor * 1000) / 1000 : 1;
    document.documentElement.style.zoom = applied === 1 ? "" : String(applied);
    root.setProperty("--page-zoom", String(applied));
    scale = measureScale(); cw = 0;
    fitApp(); requestAnimationFrame(fitHeader);
    if ("scrollRestoration" in history) history.scrollRestoration = "manual";
    window.scrollTo(0, 0);
    if (prefs.theme && DATA.themes.some((t) => t.slug === prefs.theme)) CM.applyTheme(prefs.theme);
    if (typeof prefs.swapped === "boolean" && $("main").classList.contains("swapped") !== prefs.swapped) CM.setSwapped(prefs.swapped);
    setVim(!!prefs.vim, false);
    requestAnimationFrame(() => { drawCaret(); CM.fit(); });
  }
  function savePref(update) {
    const next = { ...prefs, ...update, at: Date.now() };
    applyPrefs(next);
    lsSet("code-map-prefs", JSON.stringify(next));
    if (BRIDGE) post("/api/prefs", update).catch(() => toast("Could not save the preference to ~/.config/code-map."));
  }
  function setupPrefs() {
    applyPrefs(newest(DATA.prefs || {}, readLocalPrefs()));
    if (BRIDGE) api("/api/prefs").then((server) => { const best = newest(prefs, server); if (best !== prefs) applyPrefs(best); }).catch(() => {});
    $("theme").addEventListener("change", () => savePref({ theme: $("theme").value }));
    $("swap").addEventListener("click", () => setTimeout(() => savePref({ swapped: $("main").classList.contains("swapped") }), 0));
    $("cm-font").addEventListener("click", (e) => { e.stopPropagation(); toggleSettings(); });
  }

  let settingsBox = null;
  function toggleSettings() {
    if (settingsBox) { settingsBox.remove(); settingsBox = null; return; }
    const box = el("div", "cm-settings"); settingsBox = box;
    const fonts = DATA.fonts || { ui: [], code: [] };
    function fontPicker(label, key, list, systemLabel) {
      const wrap = el("label", null, label);
      const select = el("select");
      const add = (value, text) => { const o = el("option", null, text); o.value = value; select.appendChild(o); };
      add("", systemLabel);
      for (const name of list) add(name, name);
      add("__other__", "Another font\u2026");
      const other = el("input"); other.type = "text"; other.placeholder = "Exact font family name"; other.hidden = true;
      const current = prefs[key] || "";
      if (current && !list.includes(current)) { select.value = "__other__"; other.hidden = false; other.value = current; } else select.value = current;
      select.addEventListener("change", () => {
        if (select.value === "__other__") { other.hidden = false; other.focus(); return; }
        other.hidden = true; savePref({ [key]: select.value });
      });
      other.addEventListener("change", () => {
        const v = other.value.trim();
        if (v && !FONT_OK.test(v)) { toast("Use letters, digits, spaces, dots, dashes or underscores."); return; }
        savePref({ [key]: v });
      });
      wrap.appendChild(select); wrap.appendChild(other);
      return wrap;
    }
    box.appendChild(fontPicker("Interface font", "uiFont", fonts.ui, "System (SF Pro)"));
    box.appendChild(fontPicker("Code font", "codeFont", fonts.code, "Default (JetBrains Mono)"));
    const size = el("label", null, "Code size");
    const range = el("input"); range.type = "range"; range.min = "10"; range.max = "20"; range.step = "0.5";
    range.value = String(prefs.codeSize || 12.5);
    const sizeText = el("span", "saved", (prefs.codeSize || 12.5) + " px");
    range.addEventListener("input", () => { document.documentElement.style.setProperty("--code-size", range.value + "px"); sizeText.textContent = range.value + " px"; });
    range.addEventListener("change", () => savePref({ codeSize: Number(range.value) }));
    size.appendChild(range); size.appendChild(sizeText); box.appendChild(size);
    const zoomLabel = el("label", null, "Page zoom");
    const zoom = el("input"); zoom.type = "range"; zoom.min = "80"; zoom.max = "250"; zoom.step = "10";
    const currentZoom = prefs.zoom || DATA.defaultZoom || 100;
    zoom.value = String(currentZoom);
    const zoomText = el("span", "saved", `${currentZoom}%` + (IS_FIREFOX && browserZoom() !== 1 ? ` (Firefox zooms this site to ${Math.round(browserZoom() * 100)}%; the map evens it out)` : ""));
    zoom.addEventListener("input", () => { zoomText.textContent = zoom.value + "%"; });
    zoom.addEventListener("change", () => savePref({ zoom: Number(zoom.value) }));
    zoomLabel.appendChild(zoom); zoomLabel.appendChild(zoomText); box.appendChild(zoomLabel);
    const preview = el("div", "preview");
    preview.appendChild(el("div", "ui", "The worker claims one job, then builds puzzles."));
    preview.appendChild(el("div", "mono", "def drain(db) -> int:  # 0O 1lI {}"));
    box.appendChild(preview);
    box.appendChild(el("div", "saved", BRIDGE ? "Saved for every code map, in ~/.config/code-map/prefs.json." : "Saved in this browser. New maps also start with it."));
    document.body.appendChild(box);
    const r = $("cm-font").getBoundingClientRect();
    box.style.top = r.bottom / scale + 8 + "px";
    box.style.left = Math.max(12, Math.min(viewport().w - 332, r.right / scale - 320)) + "px";
    setTimeout(() => document.addEventListener("click", function off(ev) {
      if (settingsBox && !settingsBox.contains(ev.target)) { settingsBox.remove(); settingsBox = null; document.removeEventListener("click", off); }
      else if (!settingsBox) document.removeEventListener("click", off);
    }), 0);
  }

  // ------------------------------------------------------------ files and jumps
  let repoFiles = null;
  async function loadRepoFiles() {
    if (repoFiles || !BRIDGE) return repoFiles || [];
    try { repoFiles = (await api("/api/files")).files; } catch (e) { repoFiles = []; }
    return repoFiles;
  }
  async function ensureFile(path) {
    if (DATA.files[path]) return true;
    if (!BRIDGE) return false;
    try {
      const d = await api("/api/file?path=" + encodeURIComponent(path));
      DATA.files[path] = { lang: d.lang, summary: "Not on the map. Opened from the repository at the map's commit.", lines: d.lines, notes: {}, oldNotes: {}, view: "source", rows: [], added: 0, removed: 0 };
      return true;
    } catch (e) { return false; }
  }
  const back = [], fwd = [];
  function here() { return state.file ? { path: state.file, line: cursorLine(), view: state.view } : null; }
  function remember() { const h = here(); if (h) { back.push(h); if (back.length > 100) back.shift(); fwd.length = 0; } updateBackButtons(); }
  async function openAt(path, line, opts) {
    opts = opts || {};
    if (!(await ensureFile(path))) { toast(BRIDGE ? `Could not open ${path}.` : `${path} is not in this map. Run the map with code_map.py serve to open any file.`); return false; }
    if (!opts.noRemember) remember();
    const f = DATA.files[path];
    let view = opts.view;
    if (!view && f.view === "diff" && line != null && !f.rows.some((r) => r.new === line)) view = "source";
    CM.openFile(path, { line, view });
    if (line != null) placeCursorAtLine(line, opts.col);
    code.focus({ preventScroll: true });
    return true;
  }
  async function goBack() {
    const t = back.pop(); if (!t) { toast("Nothing to go back to."); return; }
    const h = here(); if (h) fwd.push(h);
    await openAt(t.path, t.line, { noRemember: true, view: t.view }); updateBackButtons();
  }
  async function goForward() {
    const t = fwd.pop(); if (!t) return;
    const h = here(); if (h) back.push(h);
    await openAt(t.path, t.line, { noRemember: true, view: t.view }); updateBackButtons();
  }
  function updateBackButtons() {
    const head = $("filehead"); if (!head) return;
    let nav = head.querySelector(".cm-back");
    const path = head.querySelector(".path");
    if (!path) return;
    if (!nav) {
      nav = el("span", "cm-back");
      const b = el("button", null, "\u2190"); b.title = "Back (\u2325\u2190, or Ctrl-o in Vim mode)"; b.onclick = goBack;
      const f = el("button", null, "\u2192"); f.title = "Forward (\u2325\u2192, or Ctrl-i in Vim mode)"; f.onclick = goForward;
      nav.appendChild(b); nav.appendChild(f); path.insertBefore(nav, path.firstChild);
    }
    nav.children[0].disabled = !back.length; nav.children[1].disabled = !fwd.length;
  }

  // ------------------------------------------------------------ rows, positions, cursor
  let rowCache = null;
  function rows() { if (!rowCache) rowCache = [...code.querySelectorAll("tr")].filter((tr) => tr.codeText !== undefined); return rowCache; }
  function textNodes(td) {
    const out = [];
    (function walk(n) { for (const c of n.childNodes) { if (c.nodeType === 3) out.push(c); else if (!(c.classList && c.classList.contains("ghost"))) walk(c); } })(td);
    return out;
  }
  function domPoint(tr, col) {
    const td = tr.querySelector("td.src"); const nodes = textNodes(td);
    let left = col;
    for (const t of nodes) { if (left <= t.length) return [t, left]; left -= t.length; }
    return nodes.length ? [nodes[nodes.length - 1], nodes[nodes.length - 1].length] : [td, 0];
  }
  function rangeOf(tr, a, b) { const r = document.createRange(); const [n1, o1] = domPoint(tr, a); const [n2, o2] = domPoint(tr, b); r.setStart(n1, o1); r.setEnd(n2, o2); return r; }
  function posFromDom(node, offset) {
    const elNode = node.nodeType === 3 ? node.parentElement : node;
    const tr = elNode && elNode.closest("tr");
    if (!tr || tr.codeText === undefined || (elNode.closest(".ghost"))) return null;
    const td = tr.querySelector("td.src");
    if (!td.contains(node)) return { tr, col: 0 };
    let acc = 0;
    for (const t of textNodes(td)) { if (t === node) return { tr, col: acc + offset }; acc += t.length; }
    return { tr, col: acc };
  }
  function caretAt(x, y) {
    if (document.caretPositionFromPoint) { const p = document.caretPositionFromPoint(x, y); return p && posFromDom(p.offsetNode, p.offset); }
    if (document.caretRangeFromPoint) { const r = document.caretRangeFromPoint(x, y); return r && posFromDom(r.startContainer, r.startOffset); }
    return null;
  }
  function wordAt(text, col) {
    if (!isWord(text[col]) && isWord(text[col - 1])) col -= 1;
    if (!isWord(text[col])) return null;
    let a = col, b = col; while (isWord(text[a - 1])) a--; while (isWord(text[b])) b++;
    const word = text.slice(a, b);
    return /^[0-9]/.test(word) ? null : { word, a, b };
  }

  const cursor = { row: 0, col: 0, want: 0 };
  const caret = el("div", "cm-caret"); caret.hidden = true;
  function cursorTr() { return rows()[cursor.row] || null; }
  function cursorLine() { const tr = cursorTr() || state.line; return tr ? tr.codeLine : null; }
  function firstNonBlank(text) { const m = /\S/.exec(text); return m ? m.index : 0; }
  function clampCol(tr, col) { const len = tr.codeText.length; return Math.max(0, Math.min(col, Math.max(0, len - 1))); }
  function placeCursorAtLine(line, col) {
    const list = rows(); const i = list.findIndex((tr) => tr.codeLine === line && tr.dataset.side === "new");
    if (i < 0) return;
    cursor.row = i; cursor.col = col != null ? clampCol(list[i], col) : firstNonBlank(list[i].codeText); cursor.want = cursor.col;
    drawCaret();
  }
  function drawCaret() {
    const tr = cursorTr();
    if (!vim.on || !tr) { caret.hidden = true; updateMode(); return; }
    if (!caret.isConnected) code.appendChild(caret);
    const box = code.getBoundingClientRect(), rowRect = tr.getBoundingClientRect();
    let left, width;
    if (!tr.codeText.length) { const td = tr.querySelector("td.src").getBoundingClientRect(); left = td.left; width = charWidth(); }
    else { const c = clampCol(tr, cursor.col); const rr = rangeOf(tr, c, c + 1).getClientRects()[0]; left = rr ? rr.left : rowRect.left; width = rr && rr.width > 1 ? rr.width : charWidth(); }
    caret.hidden = false;
    caret.style.left = (left - box.left) / scale + code.scrollLeft + "px";
    caret.style.top = (rowRect.top - box.top) / scale + code.scrollTop + "px";
    caret.style.width = width / scale + "px"; caret.style.height = rowRect.height / scale + "px";
    updateMode();
  }
  let cw = 0;
  function charWidth() { if (!cw) { const s = el("span", null, "MMMMMMMMMM"); s.style.font = getComputedStyle(code).font; s.style.position = "absolute"; s.style.visibility = "hidden"; code.appendChild(s); cw = s.getBoundingClientRect().width / 10; s.remove(); } return cw; }
  function revealCursor() {
    const tr = cursorTr(); if (!tr) return;
    const box = code.getBoundingClientRect(), r = tr.getBoundingClientRect();
    if (r.top < box.top + 4 || r.bottom > box.bottom - 4) tr.scrollIntoView({ block: "nearest" });
    drawCaret();
    if (!caret.hidden) caret.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  function moveTo(row, col, keepWant) {
    const list = rows(); if (!list.length) return;
    cursor.row = Math.max(0, Math.min(row, list.length - 1));
    const tr = list[cursor.row];
    cursor.col = clampCol(tr, col);
    if (!keepWant) cursor.want = cursor.col;
    CM.selectRow(tr);
    if (visual.mode) updateVisual();
    revealCursor();
  }

  function onDrawn() {
    rowCache = null; cw = 0;
    if (!caret.isConnected || caret.parentElement !== code) code.appendChild(caret);
    const list = rows(); const sel = state.line;
    const i = sel ? list.indexOf(sel) : -1;
    if (i >= 0) { cursor.row = i; cursor.col = firstNonBlank(sel.codeText); cursor.want = cursor.col; }
    else { cursor.row = 0; cursor.col = 0; }
    visual.mode = null;
    if (search.q) computeMatches(); else setHighlight("cm-search", null);
    setHighlight("cm-search-current", null); setHighlight("cm-link", null);
    updateBackButtons();
    requestAnimationFrame(drawCaret);
  }
  document.addEventListener("codemap:drawn", onDrawn, ON);
  code.addEventListener("scroll", () => { if (!caret.hidden) drawCaret(); }, { passive: true });
  window.addEventListener("resize", () => { cw = 0; drawCaret(); }, ON);
  code.addEventListener("focus", drawCaret); code.addEventListener("blur", () => setTimeout(drawCaret, 0));

  // ------------------------------------------------------------ mouse: cursor and Cmd-click
  code.addEventListener("mousedown", (e) => {
    if (e.button !== 0) return;
    const pos = caretAt(e.clientX, e.clientY);
    if (!pos) return;
    if (e.metaKey || e.ctrlKey) {
      const w = wordAt(pos.tr.codeText, pos.col);
      if (w) { e.preventDefault(); goToDefinition(w.word); }
      return;
    }
    const list = rows(); const i = list.indexOf(pos.tr);
    if (i >= 0) { cursor.row = i; cursor.col = clampCol(pos.tr, pos.col); cursor.want = cursor.col; if (visual.mode) exitVisual(); requestAnimationFrame(drawCaret); }
  });
  let linkKey = false;
  code.addEventListener("mousemove", (e) => {
    const on = e.metaKey || e.ctrlKey;
    if (!on) { if (linkKey) clearLink(); return; }
    const pos = caretAt(e.clientX, e.clientY);
    const w = pos && wordAt(pos.tr.codeText, pos.col);
    if (!w) { clearLink(); return; }
    linkKey = true; code.classList.add("cm-linking");
    setHighlight("cm-link", [rangeOf(pos.tr, w.a, w.b)]);
  });
  function clearLink() { linkKey = false; code.classList.remove("cm-linking"); setHighlight("cm-link", null); }
  code.addEventListener("mouseleave", clearLink);
  document.addEventListener("keyup", (e) => { if (e.key === "Meta" || e.key === "Control") clearLink(); }, ON);

  // ------------------------------------------------------------ go to definition
  function definitionPatterns(name) {
    const n = name.replace(/[$]/g, "\\$");
    return [
      `^\\s*(async\\s+)?def\\s+${n}\\b`, `^\\s*class\\s+${n}\\b`,
      `^\\s*(export\\s+)?(default\\s+)?(async\\s+)?function\\*?\\s+${n}\\b`,
      `^\\s*(export\\s+)?(declare\\s+)?(abstract\\s+)?(class|interface|type|enum)\\s+${n}\\b`,
      `^\\s*(export\\s+)?(const|let|var)\\s+${n}\\b`, `^${n}\\s*(:[^=]*)?=[^=]`,
      `^\\s*func\\s+(\\([^)]*\\)\\s*)?${n}\\b`,
      `^\\s*(pub(\\([^)]*\\))?\\s+)?(fn|struct|enum|trait|type|const|static)\\s+${n}\\b`,
      `^\\s*(defp?|defmodule)\\s+${n}\\b`,
    ].map((p) => new RegExp(p));
  }
  function localDefinitions(name) {
    const pats = definitionPatterns(name), out = [];
    for (const [path, f] of Object.entries(DATA.files)) {
      f.lines.forEach((text, i) => { if (pats.some((p) => p.test(text))) out.push({ path, line: i + 1, text: text.trim() }); });
    }
    const rank = (m) => [m.path === state.file ? 0 : 1, /test/i.test(m.path) ? 1 : 0, m.path.length, m.line];
    return out.sort((a, b) => { const ra = rank(a), rb = rank(b); for (let i = 0; i < ra.length; i++) if (ra[i] !== rb[i]) return ra[i] - rb[i]; return 0; });
  }
  async function goToDefinition(name) {
    let matches = localDefinitions(name);
    if (!matches.length && BRIDGE) {
      try { matches = (await api("/api/definition?name=" + encodeURIComponent(name))).matches; } catch (e) { matches = []; }
    }
    if (!matches.length) { toast(BRIDGE ? `No definition found for ${name}.` : `No definition of ${name} in this map. Run it with code_map.py serve to search the whole repository.`); return; }
    if (matches.length === 1 || matches[0].path === state.file) { const m = matches[0]; await openAt(m.path, m.line); flashWord(name); return; }
    openPalette({
      title: `Definitions of ${name}`,
      items: matches.map((m) => ({ label: m.path.split("/").pop() + ":" + m.line, detail: m.text, kind: m.path.includes("/") ? m.path.slice(0, m.path.lastIndexOf("/")) : "", run: () => openAt(m.path, m.line).then(() => flashWord(name)) })),
    });
  }
  function flashWord(name) {
    const tr = cursorTr(); if (!tr) return;
    const i = tr.codeText.search(new RegExp(`\\b${name.replace(/[$]/g, "\\$")}\\b`));
    if (i >= 0) { cursor.col = i; cursor.want = i; drawCaret(); setHighlight("cm-search-current", [rangeOf(tr, i, i + name.length)]); setTimeout(() => setHighlight("cm-search-current", null), 1200); }
  }

  // ------------------------------------------------------------ search ("/" and ":")
  const search = { q: "", matches: [], index: -1, prefix: "/" };
  const bar = $("cm-searchbar"), input = $("cm-search-input");
  function openBar(prefix) {
    search.prefix = prefix; $("cm-prefix").textContent = prefix;
    bar.hidden = false; input.value = prefix === "/" ? search.q : ""; input.select(); input.focus();
    $("cm-count").textContent = prefix === ":" ? "line number, e <file>, noh" : "";
  }
  function closeBar(keep) {
    bar.hidden = true; if (!keep) { search.q = ""; search.matches = []; setHighlight("cm-search", null); setHighlight("cm-search-current", null); }
    code.focus({ preventScroll: true });
  }
  function computeMatches() {
    const q = search.q; search.matches = [];
    if (!q) { setHighlight("cm-search", null); return; }
    const smart = q !== q.toLowerCase();
    const needle = smart ? q : q.toLowerCase();
    rows().forEach((tr, row) => {
      const hay = smart ? tr.codeText : tr.codeText.toLowerCase();
      let i = hay.indexOf(needle);
      while (i >= 0) { search.matches.push({ row, col: i, len: q.length }); i = hay.indexOf(needle, i + Math.max(1, q.length)); }
    });
    const list = rows();
    setHighlight("cm-search", search.matches.slice(0, 2000).map((m) => rangeOf(list[m.row], m.col, m.col + m.len)));
    $("cm-count").textContent = search.matches.length ? `${search.matches.length} match${search.matches.length === 1 ? "" : "es"}` : "no match";
  }
  function jumpMatch(dir, fromCursor) {
    if (!search.matches.length) { if (search.q) toast(`No match for ${search.q}`); return; }
    const after = (m) => m.row > cursor.row || (m.row === cursor.row && m.col > cursor.col);
    const before = (m) => m.row < cursor.row || (m.row === cursor.row && m.col < cursor.col);
    let m;
    if (dir > 0) m = search.matches.find(fromCursor ? (x) => after(x) || (x.row === cursor.row && x.col === cursor.col) : after) || search.matches[0];
    else m = [...search.matches].reverse().find(before) || search.matches[search.matches.length - 1];
    search.index = search.matches.indexOf(m);
    moveTo(m.row, m.col);
    setHighlight("cm-search-current", [rangeOf(rows()[m.row], m.col, m.col + m.len)]);
    $("cm-count").textContent = `${search.index + 1} of ${search.matches.length}`;
  }
  input.addEventListener("input", () => { if (search.prefix === "/") { search.q = input.value; computeMatches(); if (search.matches.length) jumpMatch(1, true); } });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { e.preventDefault(); closeBar(search.prefix === "/" ? false : true); return; }
    if (e.key !== "Enter") return;
    e.preventDefault();
    if (search.prefix === "/") { closeBar(true); if (search.matches.length) jumpMatch(1, true); return; }
    runCommand(input.value.trim()); closeBar(true);
  });
  function runCommand(cmd) {
    if (/^\d+$/.test(cmd)) { const n = Number(cmd); const i = rows().findIndex((tr) => tr.codeLine >= n && tr.dataset.side === "new"); if (i >= 0) { remember(); moveTo(i, firstNonBlank(rows()[i].codeText)); } return; }
    if (cmd === "noh" || cmd === "nohlsearch") { search.q = ""; computeMatches(); setHighlight("cm-search-current", null); return; }
    const e = /^e(?:dit)?\s+(\S+)/.exec(cmd); if (e) { openReference(e[1]); return; }
    if (cmd) toast(`Unknown command :${cmd}`);
  }

  // ------------------------------------------------------------ Vim mode
  const vim = { on: false, count: "", pending: "" };
  const visual = { mode: null, row: 0, col: 0 };
  const modeTag = el("div", "cm-mode"); modeTag.hidden = true;
  document.querySelector(".right").appendChild(modeTag);
  function setVim(on, save) {
    vim.on = on; $("cm-vim").classList.toggle("on", on);
    if (!on) exitVisual();
    if (save !== false) savePref({ vim: on });
    drawCaret();
  }
  function updateMode() {
    const focused = code.contains(document.activeElement) || document.activeElement === code;
    modeTag.hidden = !vim.on || !focused;
    modeTag.textContent = visual.mode === "line" ? "V-LINE" : visual.mode ? "VISUAL" : vim.pending || vim.count ? (vim.count + vim.pending) : "NORMAL";
    modeTag.classList.toggle("visual", !!visual.mode);
  }
  function exitVisual() { visual.mode = null; const s = window.getSelection(); if (s && code.contains(s.anchorNode)) s.removeAllRanges(); updateMode(); }
  function updateVisual() {
    const list = rows(); if (!visual.mode || !list.length) return;
    let a = { row: visual.row, col: visual.col }, b = { row: cursor.row, col: cursor.col };
    if (b.row < a.row || (b.row === a.row && b.col < a.col)) [a, b] = [b, a];
    const range = document.createRange();
    if (visual.mode === "line") { const [n1, o1] = domPoint(list[a.row], 0); const [n2, o2] = domPoint(list[b.row], list[b.row].codeText.length); range.setStart(n1, o1); range.setEnd(n2, o2); }
    else { const [n1, o1] = domPoint(list[a.row], a.col); const [n2, o2] = domPoint(list[b.row], Math.min(b.col + 1, list[b.row].codeText.length)); range.setStart(n1, o1); range.setEnd(n2, o2); }
    const s = window.getSelection(); s.removeAllRanges(); s.addRange(range);
  }
  function visualText() {
    const list = rows();
    let a = { row: visual.row, col: visual.col }, b = { row: cursor.row, col: cursor.col };
    if (b.row < a.row || (b.row === a.row && b.col < a.col)) [a, b] = [b, a];
    const lines = [];
    for (let r = a.row; r <= b.row; r++) {
      const t = list[r].codeText;
      if (visual.mode === "line") lines.push(t);
      else lines.push(t.slice(r === a.row ? a.col : 0, r === b.row ? b.col + 1 : t.length));
    }
    return { text: lines.join("\n"), start: list[a.row].codeLine, end: list[b.row].codeLine };
  }
  const cls = (ch) => (ch == null ? -1 : /\s/.test(ch) ? 0 : isWord(ch) ? 1 : 2);
  function wordForward(row, col) {
    const list = rows(); let t = list[row].codeText; let c = cls(t[col]);
    if (c > 0) while (col < t.length && cls(t[col]) === c) col++;
    for (;;) {
      while (col < t.length && cls(t[col]) === 0) col++;
      if (col < t.length) return [row, col];
      if (row >= list.length - 1) return [row, Math.max(0, t.length - 1)];
      row++; col = 0; t = list[row].codeText; if (!t.length) return [row, 0];
    }
  }
  function wordBackward(row, col) {
    const list = rows(); let t = list[row].codeText;
    for (;;) {
      col--;
      while (col >= 0 && cls(t[col]) === 0) col--;
      if (col >= 0) { const c = cls(t[col]); while (col > 0 && cls(t[col - 1]) === c) col--; return [row, col]; }
      if (row === 0) return [0, 0];
      row--; t = list[row].codeText; col = t.length; if (!t.length) return [row, 0];
    }
  }
  function wordEnd(row, col) {
    const list = rows(); let t = list[row].codeText; col++;
    for (;;) {
      while (col < t.length && cls(t[col]) === 0) col++;
      if (col < t.length) { const c = cls(t[col]); while (col < t.length - 1 && cls(t[col + 1]) === c) col++; return [row, col]; }
      if (row >= list.length - 1) return [row, Math.max(0, t.length - 1)];
      row++; col = 0; t = list[row].codeText;
    }
  }
  function paragraph(dir) {
    const list = rows(); let r = cursor.row + dir;
    while (r > 0 && r < list.length - 1 && !list[r].codeText.trim()) r += dir;
    while (r > 0 && r < list.length - 1 && list[r].codeText.trim()) r += dir;
    return Math.max(0, Math.min(r, list.length - 1));
  }
  function pageRows() { const tr = cursorTr(); const h = tr ? tr.getBoundingClientRect().height : 20; return Math.max(1, Math.floor(code.clientHeight / h)); }
  function rowOfLine(n) { const list = rows(); const i = list.findIndex((tr) => tr.codeLine >= n && tr.dataset.side === "new"); return i < 0 ? list.length - 1 : i; }
  function vimKey(e) {
    const k = e.key, list = rows();
    if (!list.length) return false;
    if (e.ctrlKey && !e.metaKey && !e.altKey) {
      const half = Math.floor(pageRows() / 2);
      if (k === "d") moveTo(cursor.row + half, cursor.want, true);
      else if (k === "u") moveTo(cursor.row - half, cursor.want, true);
      else if (k === "f") moveTo(cursor.row + pageRows(), cursor.want, true);
      else if (k === "b") moveTo(cursor.row - pageRows(), cursor.want, true);
      else if (k === "o") goBack();
      else if (k === "i") goForward();
      else return false;
      return true;
    }
    if (e.metaKey || e.altKey) return false;
    if (/^[0-9]$/.test(k) && !(k === "0" && !vim.count) && !vim.pending) { vim.count += k; updateMode(); return true; }
    const hadCount = vim.count !== "", n = Math.max(1, parseInt(vim.count || "1", 10)); vim.count = "";
    if (vim.pending === "g") {
      vim.pending = "";
      if (k === "g") { remember(); moveTo(hadCount ? rowOfLine(n) : 0, 0); }
      else if (k === "d") { const w = wordAt(cursorTr().codeText, cursor.col); if (w) goToDefinition(w.word); }
      else if (k === "a") askFromEditor();
      updateMode(); return true;
    }
    if (vim.pending === "z") { vim.pending = ""; if (k === "z") { const tr = cursorTr(); if (tr) tr.scrollIntoView({ block: "center" }); drawCaret(); } updateMode(); return true; }
    const t = cursorTr().codeText;
    switch (k) {
      case "h": case "ArrowLeft": moveTo(cursor.row, cursor.col - n); break;
      case "l": case "ArrowRight": moveTo(cursor.row, cursor.col + n); break;
      case "j": case "ArrowDown": moveTo(cursor.row + n, cursor.want, true); break;
      case "k": case "ArrowUp": moveTo(cursor.row - n, cursor.want, true); break;
      case "w": { let p = [cursor.row, cursor.col]; for (let i = 0; i < n; i++) p = wordForward(p[0], p[1]); moveTo(p[0], p[1]); break; }
      case "b": { let p = [cursor.row, cursor.col]; for (let i = 0; i < n; i++) p = wordBackward(p[0], p[1]); moveTo(p[0], p[1]); break; }
      case "e": { let p = [cursor.row, cursor.col]; for (let i = 0; i < n; i++) p = wordEnd(p[0], p[1]); moveTo(p[0], p[1]); break; }
      case "0": moveTo(cursor.row, 0); break;
      case "^": moveTo(cursor.row, firstNonBlank(t)); break;
      case "$": moveTo(cursor.row, t.length); cursor.want = Infinity; break;
      case "G": remember(); moveTo(hadCount ? rowOfLine(n) : list.length - 1, 0); break;
      case "g": vim.pending = "g"; break;
      case "z": vim.pending = "z"; break;
      case "}": remember(); moveTo(paragraph(1), 0); break;
      case "{": remember(); moveTo(paragraph(-1), 0); break;
      case "*": case "#": { const w = wordAt(t, cursor.col); if (w) { search.q = w.word; computeMatches(); jumpMatch(k === "*" ? 1 : -1); } break; }
      case "n": jumpMatch(1); break;
      case "N": jumpMatch(-1); break;
      case "/": openBar("/"); break;
      case ":": openBar(":"); break;
      case "v": if (visual.mode === "char") exitVisual(); else { visual.mode = "char"; visual.row = cursor.row; visual.col = cursor.col; updateVisual(); } break;
      case "V": if (visual.mode === "line") exitVisual(); else { visual.mode = "line"; visual.row = cursor.row; visual.col = 0; updateVisual(); } break;
      case "y": {
        const v = visual.mode ? visualText() : { text: t, start: cursorTr().codeLine, end: cursorTr().codeLine };
        copyText(v.text).then((ok) => toast(ok ? `Copied ${v.end - v.start + 1} line${v.end === v.start ? "" : "s"}.` : "Copy failed."));
        exitVisual(); break;
      }
      case "Escape": exitVisual(); search.q = ""; computeMatches(); setHighlight("cm-search-current", null); break;
      case "Enter": moveTo(cursor.row + n, 0); break;
      case "H": moveTo(rows().findIndex((tr) => tr.getBoundingClientRect().top >= code.getBoundingClientRect().top), 0); break;
      default: return k.length === 1;
    }
    updateMode(); drawCaret();
    return true;
  }

  // ------------------------------------------------------------ keyboard routing
  function editorFocused() { return document.activeElement === code || code.contains(document.activeElement); }
  document.addEventListener("keydown", (e) => {
    const t = e.target, typing = t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable;
    const primary = IS_MAC ? e.metaKey : e.ctrlKey;
    const stop = () => { e.preventDefault(); e.stopImmediatePropagation(); };
    if (primary && !e.shiftKey && !e.altKey && (e.key === "k" || e.key === "K" || e.key === "p")) { stop(); openPalette(); return; }
    if (primary && !e.shiftKey && (e.key === "i" || e.key === "I")) { stop(); askFromSelection(); return; }
    if (e.altKey && !primary && e.key === "ArrowLeft") { stop(); goBack(); return; }
    if (e.altKey && !primary && e.key === "ArrowRight") { stop(); goForward(); return; }
    if (typing || overlay) return;
    if (e.key === "F12") { stop(); const tr = cursorTr(); const w = tr && wordAt(tr.codeText, cursor.col); if (w) goToDefinition(w.word); return; }
    if (!editorFocused()) return;
    if (vim.on) {
      if (e.key === "[" || e.key === "]") return;
      if (vimKey(e)) stop();
      return;
    }
    if (e.key === "/" && !primary) { stop(); openBar("/"); return; }
    if ((e.key === "n" || e.key === "N") && search.q && !primary) { stop(); jumpMatch(e.key === "n" ? 1 : -1); return; }
    if (e.key === "Escape" && search.q) { stop(); search.q = ""; computeMatches(); setHighlight("cm-search-current", null); }
  }, { capture: true, signal: LIFE.signal });
  $("cm-vim").addEventListener("click", () => { setVim(!vim.on); if (vim.on) { code.focus(); toast("Vim keys on. Click the code, then use hjkl, w b e, gg G, / n N, gd, Ctrl-o, v V y, :123."); } });

  // ------------------------------------------------------------ Cmd+K finder
  let overlay = null;
  function fuzzy(q, s) {
    if (!q) return { score: 0, hits: [] };
    const t = s.toLowerCase(), hits = []; let ti = 0, score = 0, prev = -2;
    for (const ch of q.toLowerCase()) {
      if (ch === " ") continue;
      const i = t.indexOf(ch, ti); if (i < 0) return null;
      score += i === prev + 1 ? 6 : 1;
      if (i === 0 || "/_-. ".includes(t[i - 1])) score += 4;
      hits.push(i); prev = i; ti = i + 1;
    }
    if (hits[0] > t.lastIndexOf("/")) score += 6;
    return { score: score - t.length * 0.02, hits };
  }
  function marked(parent, text, hits, offset) {
    const set = new Set(hits.map((h) => h - offset));
    let buf = "";
    for (let i = 0; i < text.length; i++) {
      if (set.has(i)) { if (buf) parent.appendChild(document.createTextNode(buf)); buf = ""; parent.appendChild(el("b", null, text[i])); }
      else buf += text[i];
    }
    if (buf) parent.appendChild(document.createTextNode(buf));
  }
  async function defaultItems() {
    const items = [], seen = new Set();
    if (STACK) STACK.items.forEach((it, i) => { if (i !== STACK.index) items.push({ key: `!${it.iid} ${it.title}`, label: `!${it.iid} ${it.title}`, detail: `MR ${i + 1} of ${STACK.items.length}`, kind: "MR", run: () => softLoad(stackHref(it), { push: true }) }); });
    for (const n of DATA.nodes) items.push({ key: `${n.label} ${n.file}`, label: n.label, detail: `${n.file}:${n.lines[0]}-${n.lines[1]}`, kind: "box", run: () => CM.selectNode(n.id) });
    // Definitions in the code this map covers (in diff mode, every file the change touches), matched by name.
    for (const sym of DATA.symbols || []) {
      const where = `${sym.path}:${sym.line}`;
      items.push({ key: sym.container ? `${sym.name} ${sym.container}` : sym.name, label: sym.name, detail: sym.container ? `${sym.container} · ${where}` : where, kind: sym.kind, run: () => openAt(sym.path, sym.line) });
    }
    for (const path of Object.keys(DATA.files)) { seen.add(path); items.push({ key: path, path, kind: "map", run: () => openAt(path, null) }); }
    for (const path of await loadRepoFiles()) if (!seen.has(path)) items.push({ key: path, path, kind: "", run: () => openAt(path, null) });
    return items;
  }
  async function openPalette(opts) {
    opts = opts || {};
    if (overlay) closePalette();
    overlay = el("div", "cm-overlay");
    const box = el("div", "cm-palette"), inputEl = el("input"), list = el("ul"), foot = el("div", "foot");
    inputEl.placeholder = opts.title || (BRIDGE ? "Go to a class, function, file, or box (path:line jumps to a line)" : "Go to a class, function, file on this map, or box (path:line jumps to a line)");
    foot.textContent = opts.title ? "Enter opens · Esc closes" : BRIDGE ? "Enter opens · ↑↓ moves · Esc closes · symbols in the changed code, every file at the map's commit" : "Enter opens · ↑↓ moves · Esc closes · symbols and files on this map (serve the map to search the whole repo)";
    box.appendChild(inputEl); box.appendChild(list); box.appendChild(foot); overlay.appendChild(box); document.body.appendChild(overlay);
    overlay.addEventListener("mousedown", (e) => { if (e.target === overlay) closePalette(); });
    inputEl.focus();
    const items = opts.items || (await defaultItems());
    let shown = [], active = 0;
    function draw() {
      const raw = inputEl.value.trim(); const m = /^(.*?):(\d+)$/.exec(raw); const q = m ? m[1] : raw;
      shown = items.map((it) => ({ it, f: fuzzy(q, it.key || it.label || "") })).filter((x) => x.f).sort((a, b) => b.f.score - a.f.score).slice(0, 60);
      active = Math.min(active, Math.max(0, shown.length - 1));
      list.replaceChildren();
      if (!shown.length) { list.appendChild(el("div", "empty", "Nothing matches.")); return; }
      shown.forEach(({ it, f }, i) => {
        const li = el("li", i === active ? "on" : "");
        if (it.path) {
          const cut = it.path.lastIndexOf("/") + 1, name = el("span", "name"), dir = el("span", "dir");
          marked(name, it.path.slice(cut), f.hits, cut); marked(dir, it.path.slice(0, cut), f.hits.filter((h) => h < cut), 0);
          li.appendChild(name); li.appendChild(dir);
        } else { const name = el("span", "name"); marked(name, it.label, (it.key && it.key.startsWith(it.label)) ? f.hits : [], 0); li.appendChild(name); li.appendChild(el("span", "dir", it.detail || "")); }
        if (it.kind) li.appendChild(el("span", "kind", it.kind));
        li.addEventListener("mousedown", (e) => { e.preventDefault(); choose(i); });
        list.appendChild(li);
      });
      const on = list.children[active]; if (on && on.scrollIntoView) on.scrollIntoView({ block: "nearest" });
    }
    function choose(i) {
      const pick = shown[i]; if (!pick) return;
      const m = /:(\d+)$/.exec(inputEl.value.trim());
      closePalette();
      if (m && pick.it.path) openAt(pick.it.path, Number(m[1])); else pick.it.run();
    }
    inputEl.addEventListener("input", () => { active = 0; draw(); });
    inputEl.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { e.preventDefault(); closePalette(); }
      else if (e.key === "ArrowDown" || (e.ctrlKey && e.key === "n")) { e.preventDefault(); active = Math.min(active + 1, shown.length - 1); draw(); }
      else if (e.key === "ArrowUp" || (e.ctrlKey && e.key === "p")) { e.preventDefault(); active = Math.max(active - 1, 0); draw(); }
      else if (e.key === "Enter") { e.preventDefault(); choose(active); }
    });
    draw();
  }
  function closePalette() { if (overlay) { overlay.remove(); overlay = null; } }
  $("cm-goto").addEventListener("click", () => openPalette());

  // ------------------------------------------------------------ Ask Pi: context
  function fence(lang) { return { python: "python", ts: "ts", go: "go", rust: "rust", sql: "sql", shell: "bash", json: "json", yaml: "yaml" }[lang] || ""; }
  function currentNode() { return state.node ? CM.byId.get(state.node) : null; }
  function codeContext(text, start, end) {
    const f = DATA.files[state.file], node = currentNode();
    const where = `${state.file}:${start}${end !== start ? "-" + end : ""}`;
    const step = node && node.file === state.file ? ` (map step "${node.label}")` : "";
    const view = state.view === "diff" ? ", in the diff view" : "";
    return { label: where, text: `About \`${where}\`${step}${view}:\n\n\`\`\`${fence(f.lang)}\n${text}\n\`\`\`` };
  }
  function nodeContext(n) {
    return { label: n.label, text: `About the map box "${n.label}" (\`${n.file}:${n.lines[0]}-${n.lines[1]}\`, ${n.layer}): ${n.summary}` };
  }
  function selectionContext() {
    const sel = window.getSelection();
    const text = sel && !sel.isCollapsed ? sel.toString().trim() : "";
    if (!text) return null;
    const anchor = sel.anchorNode && (sel.anchorNode.nodeType === 3 ? sel.anchorNode.parentElement : sel.anchorNode);
    if (anchor && code.contains(anchor)) {
      const r = sel.getRangeAt(0);
      const a = posFromDom(r.startContainer, r.startOffset), b = posFromDom(r.endContainer, r.endOffset);
      const start = a ? a.tr.codeLine : cursorLine(), end = b ? b.tr.codeLine : start;
      return codeContext(text, Math.min(start, end), Math.max(start, end));
    }
    if (anchor && $("detail").contains(anchor)) {
      const n = currentNode();
      return { label: n ? `${n.label} · explanation` : "Explanation", text: `About this part of the explanation for ${n ? `"${n.label}" (\`${n.file}:${n.lines[0]}-${n.lines[1]}\`)` : "the map"}:\n\n> ${text.replace(/\n/g, "\n> ")}` };
    }
    if (anchor && anchor.closest(".cm-chat")) return { label: "Earlier answer", text: `About this part of an earlier answer:\n\n> ${text.replace(/\n/g, "\n> ")}` };
    return { label: "Selection", text: `About this text from the map:\n\n> ${text.replace(/\n/g, "\n> ")}` };
  }
  function askFromSelection(anchorRect) {
    const ctx = selectionContext() || (currentNode() ? nodeContext(currentNode()) : { label: DATA.title, text: `About the map "${DATA.title}".` });
    openChat(ctx, anchorRect);
  }
  function askFromEditor() {
    if (visual.mode) { const v = visualText(); exitVisual(); openChat(codeContext(v.text, v.start, v.end)); return; }
    const tr = cursorTr(); if (tr) openChat(codeContext(tr.codeText, tr.codeLine, tr.codeLine));
  }
  $("cm-ask").addEventListener("click", () => askFromSelection());

  // Floating "Ask Pi" button next to a selection.
  const askBtn = el("button", "cm-askbtn", "Ask Pi \u2318I"); askBtn.hidden = true; document.body.appendChild(askBtn);
  if (!IS_MAC) askBtn.textContent = "Ask Pi Ctrl+I";
  askBtn.addEventListener("mousedown", (e) => e.preventDefault());
  askBtn.addEventListener("click", () => { const r = askBtn.getBoundingClientRect(); askBtn.hidden = true; askFromSelection(r); });
  document.addEventListener("selectionchange", () => {
    clearTimeout(askBtn._t);
    askBtn._t = setTimeout(() => {
      const sel = window.getSelection();
      if (!sel || sel.isCollapsed || !sel.toString().trim() || visual.mode) { askBtn.hidden = true; return; }
      const node = sel.anchorNode && (sel.anchorNode.nodeType === 3 ? sel.anchorNode.parentElement : sel.anchorNode);
      if (!node || node.closest(".cm-form, .cm-palette, .cm-settings, .cm-searchbar, header")) { askBtn.hidden = true; return; }
      const rects = sel.getRangeAt(0).getClientRects(); const r = rects[rects.length - 1]; if (!r) return;
      askBtn.hidden = false;
      const v = viewport();
      askBtn.style.left = Math.min(v.w - 120, r.right / scale + 6) + "px";
      askBtn.style.top = Math.min(v.h - 40, r.bottom / scale + 6) + "px";
    }, 120);
  }, ON);
  document.getElementById("graph").addEventListener("contextmenu", (e) => {
    const g = e.target.closest(".node"); if (!g) return;
    e.preventDefault(); const n = CM.byId.get(g.dataset.id); if (n) openChat(nodeContext(n), { left: e.clientX, top: e.clientY, right: e.clientX, bottom: e.clientY });
  });

  // ------------------------------------------------------------ Ask Pi: chat windows
  let chats = 0, topZ = 61;
  function langOf(tag) { tag = (tag || "").toLowerCase(); return ({ py: "python", python: "python", ts: "ts", tsx: "ts", js: "ts", jsx: "ts", javascript: "ts", typescript: "ts", go: "go", rs: "rust", rust: "rust", sql: "sql", sh: "shell", bash: "shell", zsh: "shell", shell: "shell", json: "json", yaml: "yaml", yml: "yaml" })[tag] || "text"; }
  function resolvePath(p) {
    p = p.replace(/^\.\//, "").replace(/^\/+/, "");
    const known = [...Object.keys(DATA.files), ...(repoFiles || [])];
    if (known.includes(p)) return p;
    const tail = known.filter((k) => k.endsWith("/" + p) || k === p);
    return tail.length ? tail.sort((a, b) => a.length - b.length)[0] : (BRIDGE ? p : null);
  }
  async function openReference(ref) {
    // A chat window kept through a soft page swap still runs this run's code; open in the live page.
    const live = window.__cmEditor;
    if (LIFE.signal.aborted && live && live.openReference !== openReference) return live.openReference(ref);
    const m = /^(.+?)(?::(\d+)(?:-(\d+))?)?$/.exec(ref); if (!m) return;
    await loadRepoFiles();
    const path = resolvePath(m[1]);
    if (!path) { toast(`${m[1]} is not in this map.`); return; }
    openAt(path, m[2] ? Number(m[2]) : null);
  }
  const REF = /`([^`]+)`|\*\*([^*]+)\*\*|((?:[A-Za-z0-9_.-]+\/)*[A-Za-z0-9_.-]+\.[A-Za-z0-9]+):(\d+)(?:-(\d+))?/g;
  function inline(parent, text) {
    let last = 0, m; REF.lastIndex = 0;
    while ((m = REF.exec(text))) {
      if (m.index > last) parent.appendChild(document.createTextNode(text.slice(last, m.index)));
      if (m[1] != null) {
        if (/^[^\s]+\.[A-Za-z0-9]+:\d+(-\d+)?$/.test(m[1])) parent.appendChild(refButton(m[1])); else parent.appendChild(el("code", null, m[1]));
      } else if (m[2] != null) parent.appendChild(el("strong", null, m[2]));
      else parent.appendChild(refButton(m[0]));
      last = REF.lastIndex;
    }
    if (last < text.length) parent.appendChild(document.createTextNode(text.slice(last)));
  }
  function refButton(ref) { const b = el("button", "cm-ref", ref); b.title = "Open in the editor"; b.onclick = () => openReference(ref); return b; }
  function renderMarkdown(box, text) {
    box.replaceChildren();
    const lines = text.split("\n"); let i = 0;
    const block = /^```|^\s*[-*] |^\s*\d+[.)] |^#{1,4} /;
    while (i < lines.length) {
      const line = lines[i];
      const f = /^```(\S*)/.exec(line);
      if (f) {
        const buf = []; i++;
        while (i < lines.length && !lines[i].startsWith("```")) buf.push(lines[i++]);
        i++;
        const pre = el("pre", "cm-code"); let carry = {};
        for (const l of buf) { const d = el("div"); carry = CM.highlightInto(d, l, langOf(f[1]), carry); pre.appendChild(d); }
        box.appendChild(pre); continue;
      }
      if (/^\s*[-*] /.test(line) || /^\s*\d+[.)] /.test(line)) {
        const ordered = /^\s*\d+[.)] /.test(line), list = el(ordered ? "ol" : "ul");
        while (i < lines.length && (ordered ? /^\s*\d+[.)] /.test(lines[i]) : /^\s*[-*] /.test(lines[i]))) { const li = el("li"); inline(li, lines[i].replace(/^\s*(?:[-*]|\d+[.)]) /, "")); list.appendChild(li); i++; }
        box.appendChild(list); continue;
      }
      if (/^#{1,4} /.test(line)) { const h = el("div", "cm-h"); inline(h, line.replace(/^#+ /, "")); box.appendChild(h); i++; continue; }
      if (!line.trim()) { i++; continue; }
      const buf = [];
      while (i < lines.length && lines[i].trim() && !block.test(lines[i])) buf.push(lines[i++].trim());
      const p = el("p"); inline(p, buf.join(" ")); box.appendChild(p);
    }
  }
  function toolLine(name, args) {
    args = args || {};
    const target = args.path || args.file_path || args.pattern || args.query || args.command || "";
    const verb = { read: "Reading", grep: "Searching", find: "Finding", ls: "Listing" }[name] || name;
    return `${verb} ${String(target).slice(0, 120)}`;
  }

  function openChat(ctx, anchor) {
    chats++;
    const w = el("section", "cm-chat"); w.style.zIndex = String(++topZ);
    const v = viewport();
    const width = Math.min(460, v.w - 24), height = Math.min(540, v.h - 24);
    const vw = v.w, vh = v.h;
    let left = anchor ? anchor.right / scale + 12 : vw - width - 32 - (chats % 5) * 24;
    let top = anchor ? anchor.top / scale - 40 : 80 + (chats % 5) * 28;
    left = Math.max(12, Math.min(left, vw - width - 12)); top = Math.max(12, Math.min(top, vh - height - 12));
    w.style.left = left + "px"; w.style.top = top + "px"; w.style.width = width + "px"; w.style.height = height + "px";

    const head = el("div", "cm-chat-head");
    head.appendChild(el("span", "busy"));
    head.appendChild(el("span", "title", ctx ? ctx.label : "Ask Pi"));
    head.appendChild(el("span", "badge", BRIDGE ? BRIDGE.profile : FRAMED ? "Pi Pocket" : "offline"));
    const minBtn = el("button", null, "\u2013"); minBtn.title = "Minimize";
    const maxBtn = el("button", "max", "\u2922"); maxBtn.title = "Maximize to 70% of the window (double-click the title bar)";
    const closeBtn = el("button", null, "\u00d7"); closeBtn.title = "Close";
    head.appendChild(minBtn); head.appendChild(maxBtn); head.appendChild(closeBtn); w.appendChild(head);
    if (ctx) { const d = el("details", "cm-ctx"); d.appendChild(el("summary", null, "Context sent with your first message")); d.appendChild(el("pre", null, ctx.text)); w.appendChild(d); }
    const logWrap = el("div", "cm-logwrap"), log = el("div", "cm-log");
    const latest = el("button", "cm-latest", "\u2193 Latest"); latest.hidden = true;
    logWrap.appendChild(log); logWrap.appendChild(latest); w.appendChild(logWrap);
    const form = el("div", "cm-form"), ta = el("textarea"), thumbs = el("div", "cm-thumbs"), row = el("div", "row"), hint = el("span", "hint"), send = el("button", "send", "Send");
    ta.placeholder = ctx ? `Ask about ${ctx.label}` : "Ask anything about this code";
    hint.textContent = BRIDGE ? "Enter sends · Shift+Enter new line · paste images" : FRAMED ? "Goes to your Pi Pocket message box" : "No Pi connected here";
    row.appendChild(hint); row.appendChild(send); form.appendChild(thumbs); form.appendChild(ta); form.appendChild(row); w.appendChild(form);
    document.body.appendChild(w);
    setTimeout(() => ta.focus(), 0);

    const chat = { id: null, es: null, running: false, sentContext: false, images: [], current: null, target: "", shown: 0, done: false, thinking: null, follow: true };
    // Follow new text while the reader is at the bottom; scrolling up pauses it and offers "Latest".
    const atBottom = () => log.scrollHeight - log.scrollTop - log.clientHeight < 30;
    function follow() { if (chat.follow) log.scrollTop = log.scrollHeight; else latest.hidden = false; }
    log.addEventListener("scroll", () => { chat.follow = atBottom(); if (chat.follow) latest.hidden = true; }, { passive: true });
    latest.onclick = () => { chat.follow = true; latest.hidden = true; log.scrollTop = log.scrollHeight; };
    // New lines go above the thinking indicator, so it always sits last.
    const add = (cls, text) => { const m = el("div", "cm-msg " + cls, text); log.insertBefore(m, chat.thinking && chat.thinking.isConnected ? chat.thinking : null); follow(); return m; };
    if (!BRIDGE && !FRAMED) {
      const cmd = `python3 ~/.pi/agent/skills/code-story/scripts/code_map.py serve "${decodeURIComponent(location.pathname)}"`;
      const m = add("sys", "To chat with Pi here, start the map with its local server:");
      const pre = el("pre", "cm-code"); pre.appendChild(el("div", null, cmd)); m.appendChild(pre);
      const b = el("button", "cm-ref", "Copy command"); b.onclick = () => copyText(cmd).then((ok) => toast(ok ? "Command copied." : "Copy failed.")); m.appendChild(b);
      m.appendChild(document.createTextNode(" Add --profile pi-personal for your personal Pi. Send copies the prompt instead."));
    }
    function setRunning(on) { chat.running = on; w.classList.toggle("running", on); send.textContent = on ? "Stop" : "Send"; send.classList.toggle("stop", on); }
    function front() { w.style.zIndex = String(++topZ); document.querySelectorAll(".cm-chat.front").forEach((x) => x.classList.remove("front")); w.classList.add("front"); }
    w.addEventListener("mousedown", front); front();

    // Drag by the header.
    head.addEventListener("pointerdown", (e) => {
      if (e.target.tagName === "BUTTON") return;
      head.setPointerCapture(e.pointerId);
      const sx = e.clientX, sy = e.clientY, ox = w.offsetLeft, oy = w.offsetTop;
      const vp = viewport();
      const move = (ev) => { w.style.left = Math.max(0, Math.min(vp.w - 80, ox + (ev.clientX - sx) / scale)) + "px"; w.style.top = Math.max(0, Math.min(vp.h - 40, oy + (ev.clientY - sy) / scale)) + "px"; };
      const up = () => { head.removeEventListener("pointermove", move); head.removeEventListener("pointerup", up); };
      head.addEventListener("pointermove", move); head.addEventListener("pointerup", up);
    });
    minBtn.onclick = () => w.classList.toggle("min");
    // Maximize: 70% of the window's width and height, centered. A second click restores the window.
    let restore = null;
    function toggleMax() {
      if (restore) {
        Object.assign(w.style, restore); restore = null; w.classList.remove("maxed"); maxBtn.textContent = "\u2922"; maxBtn.title = "Maximize to 70% of the window (double-click the title bar)";
      } else {
        restore = { left: w.style.left, top: w.style.top, width: w.style.width, height: w.style.height };
        const v = viewport(), mw = Math.round(v.w * 0.7), mh = Math.round(v.h * 0.7);
        Object.assign(w.style, { width: mw + "px", height: mh + "px", left: Math.round((v.w - mw) / 2) + "px", top: Math.round((v.h - mh) / 2) + "px" });
        w.classList.remove("min"); w.classList.add("maxed"); maxBtn.textContent = "\u2921"; maxBtn.title = "Restore the window size";
      }
      if (chat.follow) log.scrollTop = log.scrollHeight;
    }
    maxBtn.onclick = toggleMax;
    head.addEventListener("dblclick", (e) => { if (e.target.tagName !== "BUTTON") toggleMax(); });
    closeBtn.onclick = () => {
      if (chat.es) chat.es.close();
      if (chat.id && BRIDGE) post(`/api/chat/${chat.id}/close`, {}).catch(() => {});
      w.remove();
    };

    // Images: paste or drop.
    function addImage(file) {
      if (!file || !file.type.startsWith("image/")) return;
      if (chat.images.length >= 6) { toast("Six images at most per message."); return; }
      const reader = new FileReader();
      reader.onload = () => {
        const url = String(reader.result), data = url.slice(url.indexOf(",") + 1);
        const item = { data, mimeType: file.type, url }; chat.images.push(item);
        const span = el("span"), img = el("img"); img.src = url; img.alt = "Pasted image";
        const x = el("button", null, "\u00d7"); x.title = "Remove"; x.onclick = () => { chat.images.splice(chat.images.indexOf(item), 1); span.remove(); };
        span.appendChild(img); span.appendChild(x); thumbs.appendChild(span);
      };
      reader.readAsDataURL(file);
    }
    ta.addEventListener("paste", (e) => { for (const it of e.clipboardData ? e.clipboardData.items : []) if (it.kind === "file") { addImage(it.getAsFile()); } });
    w.addEventListener("dragover", (e) => { if (e.dataTransfer && [...e.dataTransfer.types].includes("Files")) e.preventDefault(); });
    w.addEventListener("drop", (e) => { if (!e.dataTransfer || !e.dataTransfer.files.length) return; e.preventDefault(); for (const f of e.dataTransfer.files) addImage(f); });
    ta.addEventListener("input", () => { ta.style.height = "auto"; ta.style.height = Math.min(160, ta.scrollHeight) + "px"; });
    ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); } if (e.key === "Escape") { e.preventDefault(); code.focus(); } });
    send.onclick = () => (chat.running ? stopRun() : submit());

    // Thinking indicator until the first words arrive.
    function startThinking() {
      if (chat.thinking && chat.thinking.isConnected) return;
      chat.thinking = el("div", "cm-msg sys cm-thinking"); chat.thinking.dataset.start = String(Date.now());
      chat.thinking.textContent = "Thinking\u2026"; log.appendChild(chat.thinking); follow();
      clearInterval(chat.thinkTimer);
      chat.thinkTimer = setInterval(() => {
        if (!chat.thinking || !chat.thinking.isConnected) { clearInterval(chat.thinkTimer); return; }
        chat.thinking.textContent = `Thinking\u2026 ${Math.round((Date.now() - Number(chat.thinking.dataset.start)) / 1000)}s`;
      }, 1000);
    }
    function stopThinking() { clearInterval(chat.thinkTimer); if (chat.thinking) chat.thinking.remove(); chat.thinking = null; }
    function newAnswer() { stopThinking(); chat.current = add("a typing", ""); chat.target = ""; chat.shown = 0; chat.done = false; }
    function handle(ev) {
      if (ev.type === "agent_start") { setRunning(true); if (!chat.current) startThinking(); return; }
      if (ev.type === "message_update") {
        const a = ev.assistantMessageEvent || {};
        if (a.type === "text_delta") {
          if (!chat.current) newAnswer();
          chat.target += a.delta; animate();
        }
        return;
      }
      if (ev.type === "message_end") {
        const parts = ((ev.message || {}).content || []).filter((c) => c.type === "text").map((c) => c.text);
        if (parts.length) { if (!chat.current) newAnswer(); chat.target = parts.join("\n\n"); }
        if (chat.current) { chat.done = true; animate(); }
        return;
      }
      if (ev.type === "tool_execution_start") { add("tool", toolLine(ev.toolName, ev.args)); return; }
      if (ev.type === "tool_execution_end" && ev.isError) { add("err", `${ev.toolName} failed.`); return; }
      if (ev.type === "notice") { if (ev.text) add("sys", ev.text); return; }
      if (ev.type === "error") { add("err", ev.text || "Pi reported an error."); setRunning(false); return; }
      if (ev.type === "auto_retry_start") { add("sys", "Retrying\u2026"); return; }
      if (ev.type === "agent_settled") { stopThinking(); setRunning(false); return; }
      if (ev.type === "exit") { stopThinking(); add("err", "Pi stopped. Close this window and open a new one."); setRunning(false); if (chat.es) chat.es.close(); }
    }
    // Typing: received text is revealed at a steady pace that speeds up when it falls behind,
    // so a burst from the model still reads as typing. Reduced motion shows text as it arrives.
    const REDUCED = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
    let animating = false;
    function animate() { if (!animating) { animating = true; requestAnimationFrame(step); } }
    function step() {
      const box = chat.current;
      if (!box) { animating = false; return; }
      const backlog = chat.target.length - chat.shown;
      if (backlog > 0) chat.shown = REDUCED ? chat.target.length : Math.min(chat.target.length, chat.shown + Math.max(2, Math.ceil(backlog / 18)));
      renderMarkdown(box, chat.target.slice(0, chat.shown));
      const finished = chat.done && chat.shown >= chat.target.length;
      if (!finished) {
        const caret = el("span", "cm-caret-type");
        const last = box.lastElementChild;
        const host = last && last.tagName === "UL" || last && last.tagName === "OL" ? last.lastElementChild : last && last.tagName === "PRE" ? last.lastElementChild || last : last;
        (host || box).appendChild(caret);
      } else { box.classList.remove("typing"); chat.current = null; }
      follow();
      if (finished || (chat.shown >= chat.target.length && !chat.done)) { animating = false; return; }
      requestAnimationFrame(step);
    }
    function connect() {
      chat.es = new EventSource(`${BASE}/api/chat/${chat.id}/events?t=${encodeURIComponent(BRIDGE.token)}`);
      chat.es.onmessage = (m) => { try { handle(JSON.parse(m.data)); } catch (e) {} };
      chat.es.onerror = () => { if (chat.es && chat.es.readyState === EventSource.CLOSED) add("err", "Lost the connection to the local server."); };
    }
    async function stopRun() { if (chat.id) { try { await post(`/api/chat/${chat.id}/abort`, {}); } catch (e) {} } }
    async function submit() {
      const text = ta.value.trim();
      if (!text && !chat.images.length) return;
      const message = !chat.sentContext && ctx ? `${ctx.text}\n\n${text || "Explain this."}` : text;
      const bubble = add("u", text || "(image)");
      for (const img of chat.images) { const i = el("img"); i.src = img.url; i.alt = "Attached image"; bubble.appendChild(i); }
      const images = chat.images.map(({ data, mimeType }) => ({ data, mimeType }));
      ta.value = ""; ta.style.height = "auto"; chat.images = []; thumbs.replaceChildren();
      if (BRIDGE) {
        try {
          if (!chat.id) { chat.id = (await post("/api/chat", { title: ctx ? ctx.label : text.slice(0, 60) })).id; connect(); }
          setRunning(true); chat.follow = true; startThinking();
          await post(`/api/chat/${chat.id}/prompt`, { message, images });
          chat.sentContext = true;
        } catch (e) { add("err", `Could not reach Pi: ${e.message}`); setRunning(false); }
        return;
      }
      if (FRAMED) {
        if (images.length) add("sys", "Images stay here: attach them in Pi Pocket's message box.");
        const onReply = (m) => {
          if (m.source !== window.parent || !m.data || m.data.type !== "pocket-follow-up") return;
          window.removeEventListener("message", onReply);
          add(m.data.ok ? "sys" : "err", m.data.ok ? "Sent to your Pi Pocket message box. Read it there and press Send." : `Pi Pocket did not take it: ${m.data.error || "unknown error"}`);
        };
        window.addEventListener("message", onReply);
        const selection = ctx ? JSON.stringify({ label: ctx.label, map: DATA.title }).slice(0, 2000) : undefined;
        window.parent.postMessage({ type: "pocket-follow-up", text: message.slice(0, 2000), selection: selection ? JSON.parse(selection) : undefined }, "*");
        chat.sentContext = true;
        return;
      }
      const ok = await copyText(message);
      add("sys", ok ? "Copied the prompt. Paste it into Pi, or start the map with code_map.py serve to chat here." : "Copy failed.");
    }
    return w;
  }

  // ------------------------------------------------------------ MR stacks
  // A map rendered by render-stack carries the whole stack. The bar pages through it: each MR is its
  // own page, diffed against the MR below it.
  const STACK = DATA.stack || null;
  function stackHref(item) {
    return BRIDGE ? `${BASE}/${item.dir}/` : `../${item.dir}/index.html`;
  }
  // Soft page swap: fetch the page and replace the body in place, so moving between MRs or picking
  // up a re-rendered map never reloads the window. Open Ask Pi chats move over to the new page.
  let swapping = false;
  async function softLoad(url, opts) {
    opts = opts || {};
    if (!BRIDGE || !window.DOMParser) { location.href = url; return; }
    if (swapping) return;
    swapping = true;
    try {
      const r = await fetch(url, { cache: "no-store" });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const doc = new DOMParser().parseFromString(await r.text(), "text/html");
      if (!doc.getElementById("code-map-data")) throw new Error("not a code map");
      const target = new URL(url, location.href);
      const body = document.importNode(doc.body, true);
      // Scripts from DOMParser never run; swap in fresh copies after the new body is in place.
      const pending = [...body.querySelectorAll("script")].filter((x) => !x.type || x.type === "text/javascript").map((x) => {
        const mark = document.createComment("cm-script"); x.replaceWith(mark); return { mark, text: x.textContent };
      });
      const kept = [...document.querySelectorAll(".cm-chat")];
      if (opts.push) history.pushState({ codeMap: true }, "", target.pathname + target.search);
      LIFE.abort();
      document.body.replaceWith(body);
      kept.forEach((c) => body.appendChild(c));
      document.title = doc.title || document.title;
      for (const p of pending) { const x = document.createElement("script"); x.textContent = p.text; p.mark.replaceWith(x); }
      if (window.__cmEditor && window.__cmEditor.toast && opts.message) window.__cmEditor.toast(opts.message);
    } catch (err) {
      location.href = url;
    } finally {
      swapping = false;
    }
  }
  window.addEventListener("popstate", () => {
    if (STACK && BRIDGE && !location.pathname.startsWith(`${BASE}/${BRIDGE.page}/`)) softLoad(location.pathname + location.search);
  }, ON);
  function goStack(delta) {
    if (!STACK) return;
    const next = STACK.items[STACK.index + delta];
    if (next) softLoad(stackHref(next), { push: true }); else toast(delta < 0 ? "This is the first MR of the stack." : "This is the last MR of the stack.");
  }
  function stateChips(parent, item) {
    const chip = (cls, text, title) => { const c = el("span", "chip " + cls, text); if (title) c.title = title; parent.appendChild(c); };
    if (item.draft) chip("draft", "draft");
    chip(item.state === "merged" ? "ok" : item.state === "opened" ? "open" : "muted", item.state || "?");
    if (item.pipeline) chip(item.pipeline === "success" ? "ok" : item.pipeline === "failed" ? "bad" : "muted", "CI " + item.pipeline);
    if (item.open_threads) chip("warn", `${item.open_threads} open thread${item.open_threads === 1 ? "" : "s"}`);
    if (item.ready === false) chip("pending", "map being written");
    if (item.risk && item.risk.pending) chip("pending", "risk \u2026", "The risk check is still running. Its result appears here when it is done.");
    else if (item.risk) {
      const level = String(item.risk.level || "unknown").toLowerCase();
      const tip = [item.risk.attention, item.risk.jev ? `TypeSafe Jev: ${item.risk.jev}` : "", item.risk.reason].filter(Boolean).join("\n");
      chip(level === "low" ? "ok" : level === "medium" ? "warn" : "bad", `risk ${level}`, tip);
    }
  }
  function sameRisk(a, b) { return JSON.stringify(a || null) === JSON.stringify(b || null); }
  // Live stack: ask the server every few seconds while maps or risk checks are still running, and
  // every ten seconds after that. The bar marks MRs as their maps and risk land. When this page's
  // map is ready or re-rendered, the page swaps itself in place.
  function pollStack() {
    if (!STACK || !BRIDGE) return;
    let version = null;
    const busy = () => STACK.items.some((i) => i.ready === false || (i.risk && i.risk.pending));
    const later = (ms) => { if (!LIFE.signal.aborted) setTimeout(tick, ms); };
    const tick = () => {
      if (LIFE.signal.aborted) return;
      api("/api/stack").then((data) => {
        if (LIFE.signal.aborted) return;
        const byDir = new Map(data.items.map((i) => [i.dir, i]));
        let changed = false, landed = 0, risked = [];
        STACK.items.forEach((it) => {
          const now = byDir.get(it.dir);
          if (!now) return;
          if (now.ready !== it.ready) { it.ready = now.ready; changed = true; if (now.ready) landed++; }
          if (now.summary && now.summary !== it.summary) { it.summary = now.summary; changed = true; }
          if (!sameRisk(now.risk, it.risk)) { it.risk = now.risk; changed = true; if (now.risk && !now.risk.pending) risked.push(`!${it.iid} ${now.risk.level}`); }
        });
        const mine = STACK.items[STACK.index], mineNow = byDir.get(mine.dir);
        if (DATA.pending && mine.ready) { softLoad(location.pathname + location.search, { message: "This MR's map is ready." }); return; }
        if (mineNow && mine.ready) {
          if (version === null) version = mineNow.version;
          else if (mineNow.version !== version) { softLoad(location.pathname + location.search + location.hash, { message: "This map was updated." }); return; }
        }
        if (changed) {
          const ready = STACK.items.filter((i) => i.ready !== false).length;
          if (risked.length) toast(`Risk: ${risked.join(", ")}`);
          else if (landed) toast(`${ready} of ${STACK.items.length} maps ready.`);
          const bar = document.querySelector(".cm-stack"); if (bar) bar.remove();
          setupStack();
        }
        later(busy() ? 3000 : 10000);
      }).catch(() => later(6000));
    };
    later(DATA.pending ? 1500 : 200);
  }
  function showPending() {
    if (!DATA.pending) return;
    const box = el("div", "cm-pending");
    box.appendChild(el("div", "t", "This MR's map is still being written."));
    box.appendChild(el("div", "s", BRIDGE ? "It appears here by itself when it is ready. Use ‹ › or the MR list to read the others meanwhile." : "Render the stack again when it is ready, or serve the folder so pages fill in by themselves."));
    code.replaceChildren(box);
    const graphWrap = document.querySelector(".graph-wrap"); if (graphWrap) graphWrap.appendChild(box.cloneNode(true));
  }
  function setupStack() {
    if (!STACK) return;
    const item = STACK.items[STACK.index], n = STACK.items.length;
    const bar = el("nav", "cm-stack"); bar.setAttribute("aria-label", "MR stack");
    bar.appendChild(el("span", "label", "Stack"));
    bar.appendChild(el("span", "name", STACK.title));
    const prev = el("button", "nav", "\u2039"); prev.title = "Previous MR (<)"; prev.disabled = STACK.index === 0; prev.onclick = () => goStack(-1);
    const next = el("button", "nav", "\u203a"); next.title = "Next MR (>)"; next.disabled = STACK.index === n - 1; next.onclick = () => goStack(1);
    bar.appendChild(prev);
    bar.appendChild(el("span", "pos", `MR ${STACK.index + 1} of ${n}`));
    bar.appendChild(next);
    const link = el("a", "iid", "!" + item.iid); link.href = item.url || "#"; link.target = "_blank"; link.rel = "noopener"; link.title = "Open on GitLab";
    bar.appendChild(link);
    bar.appendChild(el("span", "title", item.title));
    const parentItem = STACK.items[STACK.index - 1];
    if (item.parent && parentItem && item.parent !== parentItem.iid) bar.appendChild(el("span", "chip muted", `stacked on !${item.parent}`));
    stateChips(bar, item);
    bar.appendChild(el("span", "spacer"));
    const all = el("button", "all", `All ${n} MRs \u25be`); bar.appendChild(all);
    let list = null;
    all.onclick = (e) => {
      e.stopPropagation();
      if (list) { list.remove(); list = null; return; }
      list = el("div", "cm-stacklist");
      STACK.items.forEach((it, i) => {
        const row = el("a", "row" + (i === STACK.index ? " on" : "")); row.href = stackHref(it);
        row.onclick = (ev) => {
          if (ev.button !== 0 || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
          ev.preventDefault(); if (list) { list.remove(); list = null; } softLoad(row.href, { push: true });
        };
        row.appendChild(el("span", "num", String(i + 1)));
        row.appendChild(el("span", "iid", "!" + it.iid));
        const text = el("span", "text");
        text.appendChild(el("span", "t", it.title));
        if (it.summary) text.appendChild(el("span", "s", it.summary));
        if (it.risk && it.risk.reason) text.appendChild(el("span", "s", `Risk: ${it.risk.reason}`));
        if (it.parent && STACK.items[i - 1] && it.parent !== STACK.items[i - 1].iid) text.appendChild(el("span", "s", `stacked on !${it.parent}`));
        if (it.ready === false) row.classList.add("pending");
        row.appendChild(text);
        row.appendChild(el("code", "head", it.head || ""));
        const chips = el("span", "chips"); stateChips(chips, it); row.appendChild(chips);
        list.appendChild(row);
      });
      document.body.appendChild(list);
      const r = all.getBoundingClientRect();
      list.style.top = r.bottom / scale + 6 + "px";
      list.style.left = Math.max(12, Math.min(viewport().w - 720, r.right / scale - 700)) + "px";
      setTimeout(() => document.addEventListener("click", function off(ev) {
        if (list && !list.contains(ev.target)) { list.remove(); list = null; }
        document.removeEventListener("click", off);
      }), 0);
    };
    const app = document.querySelector(".app");
    app.insertBefore(bar, document.getElementById("main"));
    app.style.gridTemplateRows = "auto auto 1fr";
    document.title = `!${item.iid} \u00b7 ${DATA.title}`;
  }
  document.addEventListener("keydown", (e) => {
    if (!STACK || e.metaKey || e.ctrlKey || e.altKey) return;
    const t = e.target;
    if (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable || overlay) return;
    if (e.key === "<" || e.key === ">") { e.preventDefault(); e.stopImmediatePropagation(); goStack(e.key === "<" ? -1 : 1); }
  }, { capture: true, signal: LIFE.signal });

  setupStack();
  setupPrefs();
  showPending();
  pollStack();
  window.__cmEditor = { openReference, toast };
  // The first file was drawn before this script ran, so sync the cursor with it now.
  if (state.file) onDrawn();
})();
