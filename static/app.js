"use strict";

// =====================================================================
// Small helpers
// =====================================================================
const $ = (s) => document.querySelector(s);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function fmtTime(sec) {
  if (!isFinite(sec) || sec <= 0) return "0:00";
  sec = Math.floor(sec);
  const h = Math.floor(sec / 3600), m = Math.floor((sec % 3600) / 60), s = sec % 60;
  return h ? `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}` : `${m}:${String(s).padStart(2, "0")}`;
}
function fmtSize(bytes) {
  const u = ["B", "KB", "MB", "GB", "TB"];
  let v = bytes, i = 0;
  while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
  return `${v.toFixed(v < 10 && i ? 1 : 0)} ${u[i]}`;
}

async function handle(r) {
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error((data && data.error) || `${r.status} ${r.statusText}`);
  return data;
}
/** Thrown when the page can't reach the server at all (as opposed to the server reporting an error). */
class ConnectionLost extends Error {
  constructor() {
    super("The page lost its connection to the MusicSync server.");
    this.connectionLost = true;
  }
}
const netFetch = (url, opts) => fetch(url, opts).catch(() => { throw new ConnectionLost(); });

const api = {
  get: (url) => netFetch(url).then(handle),
  send: (url, body, method = "POST") => netFetch(url, {
    method,
    headers: { "Content-Type": "application/json", "X-MusicSync": "1" },
    body: JSON.stringify(body ?? {}),
  }).then(handle),
};

async function serverAlive() {
  for (let i = 0; i < 5; i++) {               // give a briefly busy server a few seconds
    try { await api.get("/api/ping"); return true; } catch { await sleep(1000); }
  }
  return false;
}

const SERVER_DOWN_HELP =
  "The MusicSync server isn't answering.\n\n" +
  "Look for the MusicSync icon in the system tray, next to the clock " +
  "(it may be under the ^ arrow). If it's gone, start MusicSync again from the Start menu " +
  "(or with start.bat, if you run it from its folder).\n\n" +
  "If this keeps happening, the log file may say why (tray icon > Show log file).\n\n" +
  "Security software can also block or stop programs that delete files on USB drives. " +
  "If you use any, check whether it reported MusicSync.exe (or pythonw.exe).";

// =====================================================================
// Status bar: progress while something runs, otherwise the latest activity.
// Hover (or click) for recent history, which the server keeps.
// =====================================================================
const activityLog = [];          // newest last
let activitySeq = 0, serverClockOffset = 0, transientUntil = 0;

/** Short-lived progress text ("Reading tags… 120 of 4,000"). Not kept in the history. */
function setStatus(text) {
  transientUntil = Date.now() + (state && state.busy ? 1e9 : 8000);
  $("#statusText").textContent = text;
  $("#statusText").classList.add("transient");
  $("#activityDot").className = "lvl" + (state && state.busy ? " busy" : "");
  $("#activityWhen").textContent = "";
}

/** Records something worth keeping in the history (also written to musicsync.log). */
function note(message, level = "info") {
  api.send("/api/activity", { message, level }).then(pollActivity).catch(() => {
    // Server unreachable: keep it locally so it still shows.
    activityLog.push({ seq: 0, time: Date.now() / 1000, level, message });
    renderActivity(true);
  });
}

function timeAgo(sec) {
  const s = Math.max(0, Date.now() / 1000 - serverClockOffset - sec);
  if (s < 10) return "just now";
  if (s < 60) return `${Math.floor(s)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(sec * 1000).toLocaleDateString();
}

function renderActivity(fresh) {
  const latest = activityLog[activityLog.length - 1];
  if (latest && (fresh || Date.now() > transientUntil) && !state.busy) {
    transientUntil = 0;
    const text = $("#statusText");
    text.textContent = latest.message;
    text.classList.remove("transient");
    $("#activityDot").className = `lvl ${latest.level}`;
    $("#activityWhen").textContent = timeAgo(latest.time);
    $("#activityBtn").title = latest.message;
  }
  if (!$("#activityPanel").hidden) renderActivityList();
}

function renderActivityList() {
  const items = activityLog.slice(-30).reverse();
  $("#activityList").innerHTML = items.length
    ? items.map((a) => {
        const d = new Date((a.time + serverClockOffset) * 1000);
        return `<li><span class="lvl ${a.level}" title="${a.level}"></span>` +
          `<time datetime="${d.toISOString()}" title="${d.toLocaleString()}">${d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" })}</time>` +
          `<span>${esc(a.message)}</span></li>`;
      }).join("")
    : `<li class="empty">Nothing yet.</li>`;
}

async function pollActivity() {
  try {
    const res = await api.get(`/api/activity?since=${activitySeq}`);
    serverClockOffset = Date.now() / 1000 - res.now;   // so "2 min ago" is right even if clocks differ
    if (res.latest < activitySeq) activityLog.length = 0;  // server restarted
    const fresh = res.items.length > 0;
    activityLog.push(...res.items);
    if (activityLog.length > 200) activityLog.splice(0, activityLog.length - 200);
    activitySeq = res.latest;
    renderActivity(fresh);
  } catch { /* server away: the next poll tries again */ }
}
setInterval(pollActivity, 3000);
setInterval(() => renderActivity(false), 15000);   // keeps "2 min ago" current

// Click the status bar to open the history; click it again, click anywhere else or press Esc to close.
(() => {
  const box = $("#activity"), btn = $("#activityBtn"), panel = $("#activityPanel");
  const show = (open) => {
    panel.hidden = !open;
    btn.setAttribute("aria-expanded", String(open));
    btn.setAttribute("aria-label", open ? "Hide recent activity" : "Show recent activity");
    if (open) renderActivityList();
  };
  btn.addEventListener("click", () => show(panel.hidden));
  document.addEventListener("click", (e) => { if (!panel.hidden && !box.contains(e.target)) show(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !panel.hidden) show(false); });
})();

// =====================================================================
// State
// =====================================================================
const state = {
  tracks: [],
  byId: new Map(),          // song id (stable, from the library index) -> song
  tracksVersion: -1,
  playErrors: new Map(),    // song id -> why it couldn't be played
  canConvert: false,        // the server has FFmpeg to convert formats the browser can't play
  convertIds: new Set(),    // songs found to need converting even though the format looked playable
  playingConverted: null,
  view: [],                 // filtered + sorted list shown in the grid
  sortKey: null, sortDir: 1,
  filter: "",
  sel: new Set(),           // highlighted rows (ids)
  anchor: null, focus: null,
  device: null,             // connected device { folder, space }
  savedDevice: null,        // remembered device folder, even when unplugged
  busy: false,
  viewMode: loadPref("musicsync.view", "library") === "device" ? "device" : "library",
  others: [],               // device files that aren't in the music folders (negative ids)
  othersById: new Map(),
};

const STATUS = {
  none: { label: "", rank: 0 },
  copy: { label: "To copy", rank: 2 },
  on: { label: "On device", rank: 1 },
  remove: { label: "To remove", rank: 3 },
  rename: { label: "To rename", rank: 1.5 },
  update: { label: "To update", rank: 2.5 },
  other: { label: "Not in library", rank: 4 },
};
const byId = (id) => state.byId.get(id) || state.othersById.get(id);

/** "On the device as Other/Folder/song.mp3" when it was found away from its usual path. */
function deviceWhere(t) {
  if (!t.deviceRel || !t.deviceRel.length) return "";
  return t.deviceRel.length === 1
    ? `On the device as ${t.deviceRel[0]} (moved or renamed there)`
    : `On the device ${t.deviceRel.length} times: ${t.deviceRel.join(", ")}`;
}

function statusOf(t) {
  if (t.other) return "other";
  if (!state.device) return "none";
  if (t.selected && t.onDevice) return t.update ? "update" : t.rename ? "rename" : "on";
  if (t.selected) return "copy";
  if (t.onDevice) return "remove";
  return "none";
}

const byStr = (f) => (t) => (f(t) || "").toLowerCase();
/** The file's path, with its music folder's name in front when several folders are listed. */
const shownRel = (t) => t.folder ? `${t.folder} › ${t.rel}` : t.rel;
const fileType = (t) => (t.rel.match(/\.([^.\\/]+)$/) || [, ""])[1].toUpperCase();
const COLS = [
  { key: "selected", label: "Sync", cls: "c-check", sort: (t) => (t.selected ? 0 : 1) },
  { key: "status", label: "Status", sort: (t) => STATUS[statusOf(t)].rank || 9 },
  { key: "title", label: "Title", cls: "c-title", text: (t) => t.title, sort: byStr((t) => t.title) },
  { key: "artist", label: "Artist", text: (t) => t.artist, sort: byStr((t) => t.artist) },
  { key: "album", label: "Album", text: (t) => t.album, sort: byStr((t) => t.album) },
  { key: "genre", label: "Genre", text: (t) => t.genre, sort: byStr((t) => t.genre) },
  { key: "year", label: "Year", num: true, text: (t) => t.year || "", sort: (t) => t.year },
  { key: "track", label: "#", num: true, text: (t) => t.track || "", sort: (t) => t.track },
  { key: "duration", label: "Length", num: true, text: (t) => fmtTime(t.duration), sort: (t) => t.duration },
  { key: "bitrate", label: "Bitrate", num: true, text: (t) => (t.bitrate ? `${t.bitrate} kbps` : ""), sort: (t) => t.bitrate },
  { key: "type", label: "Type", text: (t) => fileType(t), sort: (t) => fileType(t) },
  { key: "size", label: "Size", num: true, text: (t) => fmtSize(t.size), sort: (t) => t.size },
  { key: "rel", label: "File", text: shownRel, sort: byStr(shownRel) },
];

// =====================================================================
// Grid (virtualised: only visible rows are in the page)
// =====================================================================
const grid = $("#grid"), gridHead = $("#gridHead"), gridBody = $("#gridBody");
const ROW = 30;

function renderHead() {
  gridHead.innerHTML = COLS.map((c) => {
    const arrow = state.sortKey === c.key ? `<span class="arrow">${state.sortDir > 0 ? "▲" : "▼"}</span>` : "";
    return `<div class="${c.num ? "num" : ""}" data-key="${c.key}" title="Sort by ${esc(c.label)}">${esc(c.label)}${arrow}</div>`;
  }).join("");
}

function applyView() {
  const q = state.filter.trim().toLowerCase();
  // "On device": the songs on the device, plus device files that aren't in the music folders.
  const base = state.viewMode === "device"
    ? (state.device ? state.tracks.filter((t) => t.onDevice).concat(state.others) : [])
    : state.tracks;
  let v = q
    ? base.filter((t) => [t.title, t.artist, t.album, t.genre, shownRel(t)].some((s) => (s || "").toLowerCase().includes(q)))
    : base.slice();
  const col = COLS.find((c) => c.key === state.sortKey);
  if (col) {
    const dir = state.sortDir;
    v = v.map((t) => [col.sort(t), t]).sort((a, b) => (a[0] < b[0] ? -dir : a[0] > b[0] ? dir : a[1].id - b[1].id)).map((p) => p[1]);
  }
  state.view = v;
  gridBody.style.height = `${v.length * ROW}px`;
  updateEmpty();
  render();
}

function updateEmpty() {
  const deviceView = state.viewMode === "device";
  const empty = deviceView ? state.view.length === 0 && !state.filter.trim() : state.tracks.length === 0;
  $("#empty").hidden = !empty || state.busy;
  $("#emptyText").textContent = !deviceView ? "Choose your music folder to see your songs."
    : !state.device ? "No device connected. Choose one above to see what's on it."
    : "There's no music on the device yet. Tick songs in Library and sync them.";
  $("#emptyBrowse").hidden = deviceView;
}

// ---------------------------------------------------------------
// Library / On device switch
// ---------------------------------------------------------------
async function loadOthers() {
  if (!state.device) { state.others = []; state.othersById = new Map(); return; }
  try {
    const { tracks } = await api.get("/api/device/others");
    for (const t of tracks) t.other = true;
    state.others = tracks;
    state.othersById = new Map(tracks.map((t) => [t.id, t]));
  } catch { /* keep the last list */ }
}

function labelViewSwitch() {
  const lib = state.viewMode === "library";
  $("#viewLibrary").setAttribute("aria-pressed", String(lib));
  $("#viewDevice").setAttribute("aria-pressed", String(!lib));
  const n = state.device ? state.tracks.filter((t) => t.onDevice).length + state.others.length : 0;
  $("#viewDevice").textContent = state.device ? `On device (${n.toLocaleString()})` : "On device";
  document.body.classList.toggle("device-view", !lib);
}

async function setViewMode(mode) {
  if (mode === state.viewMode) return;
  state.viewMode = mode;
  savePref("musicsync.view", mode);
  if (mode === "device") await loadOthers();
  labelViewSwitch();
  grid.scrollTop = 0;
  applyView();
}
$("#viewLibrary").addEventListener("click", () => setViewMode("library"));
$("#viewDevice").addEventListener("click", () => setViewMode("device"));

/** After the device or what's on it changes: refresh the "On device" list and count. */
let deviceViewQueued = false, othersStale = false;
function deviceChanged({ reloadOthers = false } = {}) {
  if (reloadOthers) othersStale = true;          // kept even when a refresh is already queued
  if (deviceViewQueued) return;
  deviceViewQueued = true;
  requestAnimationFrame(async () => {
    deviceViewQueued = false;
    if (othersStale) { othersStale = false; await loadOthers(); }
    labelViewSwitch();
    if (state.viewMode === "device") applyView();
  });
}

let renderQueued = false;
function queueRender() {
  if (renderQueued) return;
  renderQueued = true;
  requestAnimationFrame(() => { renderQueued = false; render(); });
}

const ERR_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3 2 21h20z"/><path d="M12 10v5M12 18h.01" class="mark"/></svg>';

/** Updates highlight classes on the rows already on screen, without redrawing them. Redrawing
 *  on every click replaced the row under the mouse, which stopped double-click from working. */
function refreshRowClasses() {
  const playingId = player.current ? player.current.id : -1;
  for (const row of gridBody.children) {
    const id = +row.dataset.id;
    row.classList.toggle("is-sel", state.sel.has(id));
    row.classList.toggle("is-focus", state.focus === id);
    row.classList.toggle("is-playing", id === playingId);
  }
}

function render() {
  const top = grid.scrollTop;
  const start = Math.max(0, Math.floor(top / ROW) - 10);
  const end = Math.min(state.view.length, Math.ceil((top + grid.clientHeight) / ROW) + 10);
  const playingId = player.current ? player.current.id : -1;
  let html = "";
  for (let i = start; i < end; i++) {
    const t = state.view[i];
    const st = statusOf(t);
    const cls = ["row"];
    if (state.sel.has(t.id)) cls.push("is-sel");
    if (state.focus === t.id) cls.push("is-focus");
    if (t.id === playingId) cls.push("is-playing");
    html += `<div class="${cls.join(" ")}" data-id="${t.id}" style="top:${i * ROW}px">`;
    for (const c of COLS) {
      if (c.key === "selected") {
        html += t.other
          ? `<div class="c-check"><input type="checkbox" class="chk" disabled title="Not in your music folders, so MusicSync leaves it alone" aria-label="${esc(t.title)} isn't in your music folders"></div>`
          : `<div class="c-check"><input type="checkbox" class="chk" ${t.selected ? "checked" : ""} aria-label="Keep ${esc(t.title)} on the device"></div>`;
      } else if (c.key === "status") {
        // Found somewhere other than its usual path on the device (moved or renamed there)?
        const away = !t.other && !t.rename && t.onDevice && t.deviceRel && t.deviceRel.length;
        const tip = away ? esc(deviceWhere(t)) : "";
        html += `<div class="st-${st}${away ? " moved" : ""}"${tip ? ` title="${tip}"` : ""}>${STATUS[st].label}${away ? '<span class="moved-mark" aria-hidden="true">*</span>' : ""}</div>`;
      } else if (c.key === "title" && state.playErrors.has(t.id)) {
        const why = esc("Can't play: " + state.playErrors.get(t.id));
        const text = esc(c.text(t));
        html += `<div class="c-title has-error" title="${why}"><span class="err-icon" role="img" aria-label="${why}">${ERR_ICON}</span>${text}</div>`;
      } else {
        const text = esc(c.text(t));
        html += `<div class="${c.num ? "num" : ""} ${c.cls || ""}" title="${text}">${text}</div>`;
      }
    }
    html += "</div>";
  }
  gridBody.innerHTML = html;
}

function trackFromEvent(e) {
  const row = e.target.closest(".row");
  return row ? byId(+row.dataset.id) : null;
}

function indexInView(id) { return state.view.findIndex((t) => t.id === id); }

function selectRange(fromId, toId) {
  const a = indexInView(fromId), b = indexInView(toId);
  if (a < 0 || b < 0) return;
  state.sel.clear();
  for (let i = Math.min(a, b); i <= Math.max(a, b); i++) state.sel.add(state.view[i].id);
}

function ensureVisible(index) {
  const headH = gridHead.offsetHeight;
  const rowTop = index * ROW, rowBottom = rowTop + ROW;
  const viewTop = grid.scrollTop, viewBottom = viewTop + grid.clientHeight - headH;
  if (rowTop < viewTop) grid.scrollTop = rowTop;
  else if (rowBottom > viewBottom) grid.scrollTop = rowBottom - (grid.clientHeight - headH);
}

function setChecked(ids, value) {
  const changed = ids.filter((id) => byId(id) && !byId(id).other && !!byId(id).selected !== value);
  for (const id of changed) byId(id).selected = value;
  updateSummary();
  render();
  if (changed.length) {
    // Saved in the library index, so ticks survive restarts.
    api.send("/api/selection", { ids: changed, selected: value })
      .catch((err) => note("Couldn't save your ticks: " + err.message, "error"));
    scheduleAutoSync();
  }
}

gridHead.addEventListener("click", (e) => {
  const cell = e.target.closest("[data-key]");
  if (!cell) return;
  const key = cell.dataset.key;
  if (state.sortKey === key) state.sortDir = -state.sortDir;
  else { state.sortKey = key; state.sortDir = 1; }
  renderHead();
  applyView();
});

grid.addEventListener("scroll", queueRender);
window.addEventListener("resize", queueRender);

gridBody.addEventListener("click", (e) => {
  const t = trackFromEvent(e);
  if (!t) return;
  if (e.target.classList.contains("chk")) {
    // Ticking a highlighted row ticks every highlighted row.
    const ids = state.sel.has(t.id) && state.sel.size > 1 ? [...state.sel] : [t.id];
    setChecked(ids, e.target.checked);
    return;
  }
  if (e.shiftKey && state.anchor != null) selectRange(state.anchor, t.id);
  else if (e.ctrlKey || e.metaKey) {
    state.sel.has(t.id) ? state.sel.delete(t.id) : state.sel.add(t.id);
    state.anchor = t.id;
  } else {
    state.sel = new Set([t.id]);
    state.anchor = t.id;
  }
  state.focus = t.id;
  refreshRowClasses();
  grid.focus({ preventScroll: true });

  // Double-click detection that doesn't depend on the row element staying the same.
  const now = performance.now();
  const plain = !e.shiftKey && !e.ctrlKey && !e.metaKey;
  if (plain && lastClick.id === t.id && now - lastClick.time < 450) {
    lastClick = { id: null, time: 0 };
    playFromView(t);
  } else {
    lastClick = { id: t.id, time: now };
  }
});
let lastClick = { id: null, time: 0 };

grid.addEventListener("keydown", (e) => {
  if (e.target !== grid && !e.target.classList.contains("chk")) return;
  const n = state.view.length;
  if (!n) return;
  let idx = state.focus != null ? indexInView(state.focus) : -1;

  const move = (to) => {
    to = Math.max(0, Math.min(n - 1, to));
    const id = state.view[to].id;
    if (e.shiftKey && state.anchor != null) selectRange(state.anchor, id);
    else { state.sel = new Set([id]); state.anchor = id; }
    state.focus = id;
    ensureVisible(to);
    render();
    e.preventDefault();
  };
  const page = Math.max(1, Math.floor(grid.clientHeight / ROW) - 2);

  switch (e.key) {
    case "ArrowDown": move(idx + 1); break;
    case "ArrowUp": move(idx < 0 ? 0 : idx - 1); break;
    case "PageDown": move(idx + page); break;
    case "PageUp": move(idx - page); break;
    case "Home": move(0); break;
    case "End": move(n - 1); break;
    case " ": {
      e.preventDefault();
      const ids = state.sel.size ? [...state.sel] : (state.focus != null ? [state.focus] : []);
      if (!ids.length) return;
      // If any highlighted song is unticked, tick them all; otherwise untick them all.
      setChecked(ids, ids.some((id) => !byId(id).selected));
      break;
    }
    case "Enter":
      if (state.focus != null && byId(state.focus)) { playFromView(byId(state.focus)); e.preventDefault(); }
      break;
    case "a":
      if (e.ctrlKey || e.metaKey) {
        state.sel = new Set(state.view.map((t) => t.id));
        render();
        e.preventDefault();
      }
      break;
  }
});

// ---------- Context menu ----------
const ctx = $("#ctx");
gridBody.addEventListener("contextmenu", (e) => {
  const t = trackFromEvent(e);
  if (!t) return;
  e.preventDefault();
  if (!state.sel.has(t.id)) { state.sel = new Set([t.id]); state.anchor = t.id; }
  state.focus = t.id;
  render();
  ctx.hidden = false;
  const w = ctx.offsetWidth, h = ctx.offsetHeight;
  ctx.style.left = `${Math.min(e.clientX, innerWidth - w - 8)}px`;
  ctx.style.top = `${Math.min(e.clientY, innerHeight - h - 8)}px`;
});
document.addEventListener("click", (e) => { if (!ctx.contains(e.target)) ctx.hidden = true; });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") ctx.hidden = true; });
ctx.addEventListener("click", async (e) => {
  const act = e.target.closest("button")?.dataset.act;
  if (!act) return;
  ctx.hidden = true;
  const ids = [...state.sel];
  if (act === "play" && byId(state.focus)) playFromView(byId(state.focus));
  if (act === "check") setChecked(ids, true);
  if (act === "uncheck") setChecked(ids, false);
  if (act === "reveal" && state.focus != null) {
    try { await api.send("/api/reveal", { id: state.focus }); } catch (err) { note("Couldn't open the folder: " + err.message, "error"); }
  }
});

$("#filter").addEventListener("input", (e) => { state.filter = e.target.value; applyView(); });

// =====================================================================
// Summary / device info
// =====================================================================
function updateSummary() {
  let checked = 0, copy = 0, remove = 0, bytes = 0, rename = 0, update = 0;
  for (const t of state.tracks) {
    if (t.selected) checked++;
    const st = statusOf(t);
    if (st === "copy") { copy++; bytes += t.size; }
    else if (st === "remove") remove++;
    else if (st === "rename") rename++;
    else if (st === "update") update++;
  }
  const playlists = !!(state.device && state.devicePending && state.devicePending.playlists);
  const extra = [rename && `${rename.toLocaleString()} to rename`, update && `${update.toLocaleString()} to update`,
    playlists && "playlists to update"].filter(Boolean);
  $("#syncSummary").textContent = state.device
    ? `${copy.toLocaleString()} to copy (${fmtSize(bytes)}), ${remove.toLocaleString()} to remove` +
      (extra.length ? `, ${extra.join(", ")}` : "")
    : `${checked.toLocaleString()} checked`;
  state.otherPending = rename + update + (playlists ? 1 : 0);
  $("#syncBtn").disabled = state.busy || !state.device || (copy === 0 && remove === 0 && !state.otherPending);
  $("#deviceSettingsBtn").disabled = state.busy || !state.device;
  $("#dupesBtn").disabled = state.busy || !state.device;
  deviceChanged();
}

function updateDeviceInfo() {
  const d = state.device;
  const el = $("#deviceInfo");
  if (!d) {
    el.textContent = state.savedDevice
      ? `${state.savedDevice} isn't connected. Plug the drive in and it reconnects automatically.`
      : "No device chosen";
    el.title = state.savedDevice || "";
    return;
  }
  el.textContent = d.space
    ? `Copying to ${d.folder}  (${fmtSize(d.space.free)} free of ${fmtSize(d.space.total)})`
    : `Copying to ${d.folder}`;
  el.title = d.folder;
}

// =====================================================================
// Busy state and background jobs
// =====================================================================
function setBusy(busy) {
  state.busy = busy;
  for (const el of document.querySelectorAll("#libraryBar button:not(.seg button), #libraryBar input[type=checkbox], #deviceBar button, #deviceBar select")) {
    el.disabled = busy;
  }
  $("#busy").hidden = !busy;
  updateEmpty();
  if (busy) $("#progress").removeAttribute("value");
  updateSummary();
}

/** Polls the server until the current job ends. onEvent receives sync changes as they happen. */
async function watchJob(onEvent) {
  setBusy(true);
  let since = 0;
  try {
    let misses = 0;
    for (;;) {
      let j;
      try {
        j = await api.get(`/api/job?since=${since}`);
        misses = 0;
      } catch (err) {
        if (!err.connectionLost || ++misses > 10) throw err;   // ride out short hiccups
        setStatus("Waiting for the MusicSync server…");
        await sleep(1000);
        continue;
      }
      if (!j) return null;
      if (j.tracksVersion != null && j.tracksVersion !== state.tracksVersion) await loadTracks();
      if (j.total) { $("#progress").max = j.total; $("#progress").value = j.done; }
      setStatus(j.total && j.running ? `[${j.done.toLocaleString()}/${j.total.toLocaleString()}] ${j.message}` : j.message);
      if (onEvent && j.events.length) { j.events.forEach(onEvent); queueRender(); updateSummary(); }
      since = j.eventCount;
      if (!j.running) return j;
      await sleep(300);
    }
  } finally {
    setBusy(false);
    pollActivity();
  }
}

$("#cancelBtn").addEventListener("click", () => api.send("/api/job/cancel").catch(() => {}));

// =====================================================================
// Library
// =====================================================================
async function loadTracks() {
  const { tracks, version, devicePending } = await api.get("/api/tracks");
  state.tracksVersion = version;
  state.devicePending = devicePending;
  for (const t of tracks) t.selected = !!t.selected;   // saved ticks come from the library index
  state.tracks = tracks;
  state.byId = new Map(tracks.map((t) => [t.id, t]));
  // Ids are stable between rescans, so playback and highlights carry over.
  if (player.current && !byId(player.current.id)) player.stop();
  state.sel = new Set([...state.sel].filter((id) => state.byId.has(id)));
  if (!state.byId.has(state.focus)) state.focus = null;
  if (!state.byId.has(state.anchor)) state.anchor = null;
  applyView();
  updateSummary();
  autoSyncForPending();
}

// ---------------------------------------------------------------
// Music folders: several can be listed (say, the finished subfolders of a
// big folder, leaving out one where new downloads still need tagging).
// ---------------------------------------------------------------
state.folders = [];
state.missingFolders = new Set();
const folderName = (f) => f.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || f;

function renderFolders() {
  const ul = $("#libraryFolders");
  ul.replaceChildren();
  if (!state.folders.length) {
    ul.innerHTML = `<li class="folders-empty">No folder chosen</li>`;
  }
  for (const f of state.folders) {
    const li = document.createElement("li");
    const missing = state.missingFolders.has(f.toLowerCase());
    li.className = "folder-chip" + (missing ? " missing" : "");
    li.title = missing ? `${f}\nCan't be reached right now (drive unplugged?).` : f;
    li.innerHTML = `<span class="folder-path"><bdi>${esc(f)}</bdi></span>
      <button class="remove" aria-label="Remove ${esc(f)} from the list" title="Remove from the list">×</button>`;
    li.querySelector("button").addEventListener("click", () => removeFolder(f));
    ul.append(li);
  }
  $("#browseLibrary").textContent = state.folders.length ? "Add folder…" : "Choose folder…";
}

async function scanLibrary(folders = state.folders) {
  try {
    const res = await api.send("/api/library", { folders, recursive: $("#recursive").checked });
    state.folders = res.folders;
    state.missingFolders.clear();
    renderFolders();
    if (res.warning) { await message("Device cleared", res.warning); clearDeviceUi(); }
    await finishScan();
    refreshFolderState();
  } catch (err) {
    message("Couldn't use that folder", err.message);
  }
}

async function refreshFolderState() {
  try {
    const s = await api.get("/api/state");
    state.folders = s.libraries || [];
    state.missingFolders = new Set((s.missingLibraries || []).map((f) => f.toLowerCase()));
    renderFolders();
  } catch { /* the list stays as it was */ }
}

async function removeFolder(folder) {
  const ok = await message("Remove this folder from the list?",
    `${folder}\n\nIts songs leave the list (the files themselves aren't touched). ` +
    `Songs from it that are already on the device stay there: syncing never deletes songs it ` +
    `no longer lists. To take them off the device, untick them and sync before removing the folder.` +
    `\n\nIts ticks are remembered if you add it again.`,
    { okLabel: "Remove", cancel: true });
  if (!ok) return;
  scanLibrary(state.folders.filter((f) => f !== folder));
}

async function finishScan() {
  const job = await watchJob();      // reloads the list itself as the server updates it
  if (job && job.errors.length) message("Scan stopped", job.errors.join("\n"));
}

$("#browseLibrary").addEventListener("click", async () => {
  const start = state.folders.length ? state.folders[state.folders.length - 1] : "";
  const title = state.folders.length ? "Add a music folder" : "Choose your music folder";
  const folder = await pickFolder(title, start, { mustExist: true });
  if (folder) scanLibrary([...state.folders, folder]);
});
$("#emptyBrowse").addEventListener("click", () => $("#browseLibrary").click());
$("#rescan").addEventListener("click", () => {
  if (state.folders.length) scanLibrary(); else $("#browseLibrary").click();
});

// =====================================================================
// Device
// =====================================================================
const samePath = (a, b) => !!a && !!b &&
  a.replace(/[\\/]+$/, "").toLowerCase() === b.replace(/[\\/]+$/, "").toLowerCase();

async function refreshDrives() {
  const sel = $("#driveSelect");
  if (document.activeElement === sel) return null;   // don't rebuild while the list is open
  let res;
  try { res = await api.get("/api/drives"); }
  catch (err) { setStatus("Couldn't list drives: " + err.message); return null; }

  const current = state.device ? state.device.folder : null;
  const options = res.drives.map((d) => ({
    value: d.musicPath,
    label: `${d.musicPath}   (${d.label}, ${fmtSize(d.free)} free)`,
    selected: samePath(current, d.musicPath),
  }));
  // A folder picked with "Choose folder…" gets its own entry so the list shows what's mapped.
  if (current && !options.some((o) => o.selected)) {
    const drive = res.drives.find((d) => current.toLowerCase().startsWith(d.root.toLowerCase()));
    const space = state.device.space ? `${fmtSize(state.device.space.free)} free` : "";
    const info = [drive && drive.label, space].filter(Boolean).join(", ");
    options.unshift({ value: current, label: info ? `${current}   (${info})` : current, selected: true });
  }
  const placeholder = current ? "" : (res.drives.length ? "Choose a drive…" : "No drives found");
  sel.innerHTML = (placeholder ? `<option value="">${placeholder}</option>` : "") +
    options.map((o) => `<option value="${esc(o.value)}" ${o.selected ? "selected" : ""}>${esc(o.label)}</option>`).join("");
  sel.title = current || "";
  return res;
}

/** Notices a device being unplugged, or the remembered one being plugged back in. */
async function checkDeviceConnection() {
  if (state.busy) return;
  const res = await refreshDrives();
  if (!res) return;
  const unplugged = state.device && res.deviceAvailable === false;
  const pluggedBackIn = !state.device && state.savedDevice && res.savedAvailable;
  if (!unplugged && !pluggedBackIn) return;
  try {
    applyDevice(await api.send("/api/device/refresh"));
    refreshDrives();
    if (pluggedBackIn && state.device) scheduleAutoSync(2000);   // apply ticks made while it was unplugged
  } catch { /* busy or server away: try again on the next check */ }
}
setInterval(checkDeviceConnection, 4000);

/** Applies a device response from the server: which songs are on it and which are ticked. */
function applyDevice(res) {
  state.device = res.device;
  if ("savedDevice" in res) state.savedDevice = res.savedDevice;
  const on = new Set(res.onDevice);
  const ticked = res.selected ? new Set(res.selected) : null;
  const where = res.deviceRel || {};
  const renames = new Set(res.rename || []), updates = new Set(res.update || []);
  for (const t of state.tracks) {
    t.onDevice = on.has(t.id);
    t.deviceRel = where[t.id] || null;
    t.rename = renames.has(t.id);
    t.update = updates.has(t.id);
    if (ticked) t.selected = ticked.has(t.id);
  }
  if ("pending" in res) state.devicePending = res.pending;
  updateDeviceInfo();
  updateSummary();
  render();
  deviceChanged({ reloadOthers: true });
  autoSyncForPending();
}

function clearDeviceUi() {
  state.device = null;
  for (const t of state.tracks) t.onDevice = false;
  updateDeviceInfo(); updateSummary(); render(); refreshDrives();
  deviceChanged({ reloadOthers: true });
}

async function setDevice(folder) {
  const hadDevice = !!state.device;
  setStatus("Checking which songs are on the device…");
  try {
    const res = await api.send("/api/device", { folder });
    applyDevice(res);
  } catch (err) {
    await message("Can't use that folder", err.message);
  }
  refreshDrives();
}

$("#driveSelect").addEventListener("change", (e) => { if (e.target.value) setDevice(e.target.value); });
$("#browseDevice").addEventListener("click", async () => {
  const folder = await pickFolder("Choose the folder on your device to copy songs into",
    state.device ? state.device.folder : "", { mustExist: false });
  if (folder) setDevice(folder);
});
$("#refreshDevice").addEventListener("click", async () => {
  if (!state.device && !state.savedDevice) { refreshDrives(); return; }
  const wasConnected = !!state.device;
  try {
    applyDevice(await api.send("/api/device/refresh"));
    if (!state.device) setStatus(`${state.savedDevice} isn't connected.`);
  } catch (err) { setStatus("Couldn't read the device: " + err.message); }
  refreshDrives();
});

$("#syncBtn").addEventListener("click", async () => {
  const copy = state.tracks.filter((t) => statusOf(t) === "copy").map((t) => t.id);
  const remove = state.tracks.filter((t) => statusOf(t) === "remove").map((t) => t.id);
  if (!copy.length && !remove.length && !state.otherPending) return;

  if (remove.length) {
    const ok = await message("Confirm sync",
      `${remove.length.toLocaleString()} unchecked song(s) will be deleted from\n${state.device.folder}\n\nYour original files are not touched.`,
      { okLabel: "Sync", cancel: true });
    if (!ok) return;
  }
  holdRemovals = false;
  cancelAutoSync();
  await runSync(copy, remove);
});

// =====================================================================
// Auto-sync: a moment after ticks change, copy the newly ticked songs and
// remove the unticked ones, so the device always matches the Sync column.
// =====================================================================
const AUTO_SYNC_DELAY = 5000;           // time to change your mind: a tick undone within it never copies
const AUTO_SYNC_ASK_OVER = 25;          // more removals than this at once: ask first
let autoSyncTimer = 0, autoSyncPending = false, holdRemovals = false;

function scheduleAutoSync(delay = AUTO_SYNC_DELAY) {
  if (!$("#autoSync").checked || !state.device) return;
  autoSyncPending = true;
  if (delay >= AUTO_SYNC_DELAY && !state.busy) setStatus(`Auto-sync in ${Math.round(delay / 1000)} seconds…`);
  clearTimeout(autoSyncTimer);
  autoSyncTimer = setTimeout(runAutoSync, delay);
}
function cancelAutoSync() { autoSyncPending = false; clearTimeout(autoSyncTimer); }

async function runAutoSync() {
  if (!autoSyncPending || !$("#autoSync").checked || !state.device) return;
  if (state.busy) { autoSyncTimer = setTimeout(runAutoSync, 1000); return; }   // after the current task
  autoSyncPending = false;
  const copy = state.tracks.filter((t) => statusOf(t) === "copy").map((t) => t.id);
  let remove = state.tracks.filter((t) => statusOf(t) === "remove").map((t) => t.id);
  if (remove.length <= AUTO_SYNC_ASK_OVER) holdRemovals = false;
  if (remove.length > AUTO_SYNC_ASK_OVER && !holdRemovals) {
    const ok = await message("Remove songs from the device?",
      `Auto-sync is about to delete ${remove.length.toLocaleString()} unticked songs from\n${state.device.folder}\n\n` +
      "Your original files are not touched.", { okLabel: "Remove them", cancel: true });
    if (!ok) {
      holdRemovals = true;
      note(`Auto-sync is holding back ${remove.length.toLocaleString()} removals. ` +
        "Press Sync to device when you want them removed.", "warning");
    }
  }
  if (holdRemovals) remove = [];
  if (!copy.length && !remove.length && !state.otherPending) return;
  await runSync(copy, remove, { auto: true });
}

/** Renames, updated songs and playlists also wait for a sync: auto-sync does them too. Once per
    change, so something that keeps failing (a read-only card, say) isn't retried in a loop. */
let lastPendingTried = "";
function autoSyncForPending() {
  const p = state.devicePending;
  if (!state.device || !p) return;
  const key = `${state.device.folder}|${p.renames}|${p.updates}|${p.playlists}|${state.tracksVersion}`;
  if (!(p.renames || p.updates || p.playlists)) { lastPendingTried = ""; return; }
  if (key === lastPendingTried) return;
  lastPendingTried = key;
  scheduleAutoSync();
}

$("#autoSync").checked = loadPref("musicsync.autosync", "on") === "on";
$("#autoSync").addEventListener("change", () => {
  savePref("musicsync.autosync", $("#autoSync").checked ? "on" : "off");
  note(`Auto-sync turned ${$("#autoSync").checked ? "on" : "off"}.`);
  if ($("#autoSync").checked) scheduleAutoSync(300); else cancelAutoSync();
});

/** Sends a sync to the server and follows it to the end. Used by Sync and by Detect Duplicates. */
async function runSync(copy, remove, { auto = false } = {}) {
  const requestedAt = Date.now() / 1000 - 2;
  try {
    await api.send("/api/sync", { copy, remove });
  } catch (err) {
    if (!err.connectionLost) {
      // Auto-sync reports problems in the activity feed instead of interrupting you.
      if (auto) note(`Auto-sync couldn't run: ${err.message}`, "error"); else message("Can't sync", err.message);
      return;
    }
    // The reply got lost. Find out whether the server is up and the sync started anyway.
    setStatus("Lost touch with the server, checking…");
    if (!(await serverAlive())) { message("Can't sync", SERVER_DOWN_HELP); return; }
    let started = false;
    try {
      const j = await api.get("/api/job?since=0");
      started = !!(j && j.kind === "sync" && j.started >= requestedAt);
    } catch { /* treat as not started */ }
    if (!started) {
      message("Can't sync", "The sync request didn't reach the server. Press Sync to device to try again.");
      return;
    }
  }
  let job;
  try {
    job = await watchJob(([id, onDevice]) => { const t = byId(id); if (t) { t.onDevice = onDevice; t.deviceRel = null; } });
  } catch (err) {
    await message("Sync interrupted", err.connectionLost ? SERVER_DOWN_HELP : err.message);
    // Re-read the device so the list shows what actually happened.
    try { applyDevice(await api.send("/api/device/refresh")); } catch { /* server still down */ }
    return;
  }
  try { applyDevice(await api.get("/api/device/status")); } catch { /* ignore */ }
  updateDeviceInfo(); updateSummary(); render(); refreshDrives();
  if (job && job.errors.length && !auto) {   // auto: already reported in the activity feed
    const list = job.errors.slice(0, 15).join("\n") + (job.errors.length > 15 ? `\n…and ${job.errors.length - 15} more.` : "");
    message("Some files couldn't be synced", list);
  } else if (job && job.cancelled) {
    pollActivity();
  }
  return job;
}

// =====================================================================
// Duplicates on the device
// =====================================================================

/** Strips copy markers such as "(1)", "[2]", "- Copy", "copy (3)" from the end of a title or file name. */
const COPY_MARKER = /(?:\s*(?:[-_]\s*)?(?:\(\s*\d{1,2}\s*\)|\[\s*\d{1,2}\s*\]|\(\s*copy(?:\s*\d{1,2})?\s*\)|copy(?:\s*\(\s*\d{1,2}\s*\)|\s+\d{1,2})?))+$/i;
function cleanTitle(text) {
  let t = String(text || "").trim();
  for (let prev = ""; prev !== t; ) { prev = t; t = t.replace(COPY_MARKER, "").trim(); }
  return t.replace(/\s+/g, " ").toLowerCase();
}
const fileOf = (rel) => rel.split(/[\\/]/).pop();
const folderOf = (rel) => { const p = rel.split(/[\\/]/); p.pop(); return p.join("\\") || "(top folder)"; };
const typeOf = (rel) => { const m = rel.match(/\.([^.\\/]+)$/); return m ? m[1].toUpperCase() : "?"; };
const LOSSLESS = new Set(["FLAC", "WAV", "AIF", "AIFF", "ALAC"]);
const isLossless = (t) => LOSSLESS.has(typeOf(t.rel));
const hasCopyMarker = (rel) => COPY_MARKER.test(fileOf(rel).replace(/\.[^.]+$/, ""));

/** Groups songs on the device that share a song title (copy markers ignored) and artist. */
function findDuplicates() {
  const groups = new Map();
  for (const t of state.tracks) {
    if (!t.onDevice || !t.artist.trim()) continue;   // songs without an artist can't be compared
    const title = cleanTitle(t.title);
    if (!title) continue;
    const key = `${title}\u0000${t.artist.trim().toLowerCase()}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(t);
  }
  return [...groups.values()]
    .filter((g) => g.length > 1)
    // Best copy first: lossless, then highest bitrate, then a name without "(1)"/"copy", then biggest file.
    .map((g) => g.sort((a, b) => (isLossless(b) - isLossless(a)) || (b.bitrate - a.bitrate)
      || (hasCopyMarker(a.rel) - hasCopyMarker(b.rel))
      || (b.size - a.size) || a.rel.localeCompare(b.rel)))
    .sort((a, b) => a[0].artist.localeCompare(b[0].artist) || a[0].title.localeCompare(b[0].title));
}

/** Shows the duplicate groups. Resolves with the ids picked for removal, or null if cancelled. */
function chooseDuplicates(groups) {
  const dlg = $("#dupes"), list = $("#dupesList"), ok = $("#dupesOk");
  const total = groups.reduce((n, g) => n + g.length, 0);
  $("#dupesIntro").textContent =
    `Found ${groups.length.toLocaleString()} song(s) with more than one copy on the device (${total.toLocaleString()} files). ` +
    "Ticked files will be deleted from the device and unticked for syncing. " +
    "The best copy of each song (lossless first, then highest bitrate) is left unticked; change the ticks to keep a different version.";

  const head = `<div class="dupe-cols dupe-colhead">
      <span>Remove</span><span>File name</span><span>Type</span><span class="num">Length</span>
      <span class="num">Bitrate</span><span class="num">Size</span><span>Album</span></div>`;
  list.innerHTML = groups.map((g) => {
    const lengths = new Set(g.map((t) => Math.round(t.duration)));
    const rows = g.map((t, i) => `
      <label class="dupe-cols dupe-row">
        <input type="checkbox" data-id="${t.id}" ${i > 0 ? "checked" : ""} aria-label="Remove ${esc(fileOf(t.rel))}">
        <span class="dupe-file" title="${esc(t.rel)}">${esc(fileOf(t.rel))}<small>${esc(folderOf(t.rel))}</small></span>
        <span><span class="type-chip">${esc(typeOf(t.rel))}</span></span>
        <span class="num">${fmtTime(t.duration)}</span>
        <span class="num">${t.bitrate ? `${t.bitrate} kbps` : "–"}</span>
        <span class="num">${fmtSize(t.size)}</span>
        <span class="dupe-album" title="${esc(t.album)}">${esc(t.album || "–")}</span>
      </label>`).join("");
    const note = lengths.size > 1 && Math.max(...lengths) - Math.min(...lengths) > 5
      ? `<span class="dupe-note">Lengths differ; these may be different versions (live, remix, edit).</span>` : "";
    const named = g.find((t) => !COPY_MARKER.test(t.title.trim())) || g[0];
    const shownTitle = named.title.trim().replace(COPY_MARKER, "").trim() || named.title;
    return `<li class="dupe-group"><div class="dupe-head">${esc(named.artist)} – ${esc(shownTitle)}${note}</div>${head}${rows}</li>`;
  }).join("");

  const picked = () => [...list.querySelectorAll("input:checked")].map((c) => +c.dataset.id);
  const update = () => {
    const n = picked().length;
    ok.textContent = n ? `Remove ${n.toLocaleString()} from device` : "Remove from device";
    ok.disabled = n === 0;
    for (const li of list.children) {
      const boxes = li.querySelectorAll("input");
      li.classList.toggle("all-picked", [...boxes].every((b) => b.checked));
    }
  };
  list.onchange = update;
  update();

  dlg.returnValue = "";
  dlg.showModal();
  return new Promise((resolve) => dlg.addEventListener("close",
    () => resolve(dlg.returnValue === "ok" ? picked() : null), { once: true }));
}

$("#dupesBtn").addEventListener("click", async () => {
  if (!state.device) return;
  const groups = findDuplicates();
  if (!groups.length) {
    const onDevice = state.tracks.filter((t) => t.onDevice).length;
    message("No duplicates found",
      `None of the ${onDevice.toLocaleString()} song(s) on the device share both a song title and an artist.`);
    return;
  }
  const ids = await chooseDuplicates(groups);
  if (!ids || !ids.length) return;
  setChecked(ids, false);            // so the next sync doesn't copy them back
  cancelAutoSync();
  await runSync([], ids);
});

// =====================================================================
// Player
// =====================================================================
class Player {
  constructor(audio) {
    this.audio = audio;
    this.shuffle = false;          // random order
    this.repeat = "off";           // "off" or "on" (start the list over at the end)
    this.source = []; this.order = []; this.index = -1;
    this.pass = 1;                 // which time through the list (auto-advance on)
        this.failures = 0;
    this.current = null; this.state = "stopped";
    this.onchange = () => {}; this.onerror = async () => "skip"; this.onplaying = () => {};
    this.resolve = async (track) => `/api/audio/${track.id}`;
    this.loadToken = 0;

    audio.addEventListener("ended", () => this.onEnded());
    audio.addEventListener("playing", () => { this.failures = 0; if (this.current) this.onplaying(this.current); });
    audio.addEventListener("error", async () => {
      const track = this.current, token = this.loadToken;
      if (!track || !audio.getAttribute("src")) return;
      const action = await this.onerror(track, audio.error, null);
      if (this.current !== track || this.loadToken !== token) return;   // user moved on meanwhile
      if (action === "retry") { this.load(track); return; }            // e.g. try a converted copy
      this.skipFailed();
    });
  }

  setShuffle(on) {
    this.shuffle = on;
    if (this.source.length) this.buildOrder(this.current);
  }
  setRepeat(mode) { this.repeat = mode; this.pass = 1; }

  play(list, start) {
    if (!list.length) return;
    this.source = list.slice();
    this.buildOrder(start || (this.shuffle ? null : this.source[0]));
    this.pass = 1; this.failures = 0;
    this.playIndex();
  }

  /** Puts `first` at the front when shuffling, otherwise keeps list order. */
  buildOrder(first) {
    if (this.shuffle) {
      const a = this.source.slice();
      for (let i = a.length - 1; i > 0; i--) {         // Fisher–Yates shuffle
        const j = Math.floor(Math.random() * (i + 1));
        [a[i], a[j]] = [a[j], a[i]];
      }
      if (first) { const k = a.indexOf(first); if (k >= 0) { a.splice(k, 1); a.unshift(first); } }
      this.order = a; this.index = 0;
    } else {
      this.order = this.source.slice();
      this.index = first ? Math.max(0, this.order.indexOf(first)) : 0;
    }
  }

  /** A song finished on its own: go on to the next one; at the end, stop or start over (repeat). */
  onEnded() {
    const n = this.order.length;
    if (!n || !this.current) { this.stop(); return; }
    if (this.index < n - 1) { this.index++; this.playIndex(); return; }
    if (this.repeat === "off") { this.stop(); return; }
    this.pass++;
    this.startNewPass();
  }

  startNewPass() {
    if (this.shuffle) {
      const last = this.current;
      this.buildOrder(null);
      // Don't play the same song twice in a row across a reshuffle.
      if (this.order.length > 1 && this.order[0] === last) [this.order[0], this.order[1]] = [this.order[1], this.order[0]];
    }
    this.index = 0;
    this.playIndex();
  }

  playIndex() {
    this.current = this.order[this.index];
    this.state = "playing";
    this.onchange();
    this.load(this.current);
  }

  /** Works out where to load the song from (the original, or a converted copy), then plays it. */
  /** Loads a song paused at `position` seconds (used to pick up where you left off). */
  restore(source, order, index, position) {
    this.source = source; this.order = order; this.index = index;
    this.pass = 1; this.failures = 0;
    this.current = order[index];
    this.state = "paused";
    this.onchange();
    this.load(this.current, position);
  }

  async load(track, startAt = 0) {
    const token = ++this.loadToken;
    let url;
    try {
      url = await this.resolve(track);
    } catch (err) {
      if (this.loadToken !== token) return;
      await this.onerror(track, null, err.message);
      if (this.loadToken === token) this.skipFailed();
      return;
    }
    if (this.loadToken !== token || this.current !== track) return;
    if (startAt > 0) {
      this.audio.addEventListener("loadedmetadata", () => {
        if (this.loadToken === token) this.audio.currentTime = Math.min(startAt, Math.max(0, this.audio.duration - 1));
      }, { once: true });
    }
    this.audio.src = url;
    if (this.state === "playing") this.audio.play().catch(() => {});
  }

  skipFailed() {
    if (++this.failures >= Math.max(1, this.order.length)) { this.stop(); return; }
    this.next();
  }

  pause() { if (this.state !== "playing") return; this.audio.pause(); this.state = "paused"; this.onchange(); }
  resume() { if (this.state !== "paused") return; this.audio.play().catch(() => {}); this.state = "playing"; this.onchange(); }

  stop() {
    this.loadToken++;
    this.current = null;
    this.audio.pause();
    this.audio.removeAttribute("src");
    this.audio.load();
    this.state = "stopped";
    this.onchange();
  }

  /** Next button: always moves on, wrapping (and reshuffling) at the end. */
  next() {
    const n = this.order.length;
    if (!n) return;
    if (this.index < n - 1) { this.index++; this.playIndex(); }
    else this.startNewPass();
  }

  previous() {
    const n = this.order.length;
    if (!n) return;
    if (this.state !== "stopped" && this.audio.currentTime > 3) { this.audio.currentTime = 0; return; }
    this.index = (this.index - 1 + n) % n;
    this.playIndex();
  }
}

const audio = $("#audio");
const player = new Player(audio);
const PLAY_ICON = '<path d="M8 5v14l11-7z"/>';
const PAUSE_ICON = '<path d="M7 5h4v14H7zM13 5h4v14h-4z"/>';

function playFromView(start) {
  if (!state.view.length) return;
  player.play(state.view, start || null);   // current sort + filter order is the play order
}

/** Works out why a song wouldn't play, and marks it in the list with that reason. */
async function explainPlayError(track, mediaError) {
  const code = mediaError ? mediaError.code : 0;
  const detail = mediaError && mediaError.message ? mediaError.message : "";
  let chk = null;
  try { chk = await api.get(`/api/check/${track.id}`); } catch { /* server unreachable */ }
  const ext = (chk && chk.ext) || ("." + track.rel.split(".").pop().toLowerCase());
  let reason;
  if (!chk) reason = "Couldn't reach the MusicSync server to load the file.";
  else if (!chk.exists) reason = "File not found. It may have been moved, renamed or deleted. Rescan the library to update the list.";
  else if (!chk.readable) reason = `Couldn't read the file${chk.error ? ` (${chk.error})` : ""}. The drive may be busy, failing or disconnected.`;
  else if (chk.size === 0) reason = "The file is empty (0 bytes).";
  else if (chk.mime && audio.canPlayType(chk.mime) === "") reason = state.canConvert
    ? `This browser can't play ${ext} files, and converting it didn't work.`
    : `This browser can't play ${ext} files, and FFmpeg isn't installed to convert them (see the README).`;
  else if (!chk.parses) reason = "The file looks damaged: its audio data couldn't be read.";
  else if (code === MediaError.MEDIA_ERR_DECODE) reason = "The file is damaged, or its audio uses a codec this browser can't decode.";
  else if (code === MediaError.MEDIA_ERR_SRC_NOT_SUPPORTED) reason = `The audio inside this ${ext} file uses a codec this browser doesn't support.`;
  else if (code === MediaError.MEDIA_ERR_NETWORK) reason = "The file stopped loading part way (drive or connection error).";
  else reason = "The file couldn't be played.";
  if (detail) reason += ` (Browser: ${detail})`;
  state.playErrors.set(track.id, reason);
  render();
  note(`Couldn't play “${track.title}”: ${reason}`, "error");
}
// ---------- Converting formats the browser can't play ----------
const MIME_BY_EXT = {
  mp3: "audio/mpeg", m4a: "audio/mp4", aac: "audio/aac", wav: "audio/wav", flac: "audio/flac",
  ogg: "audio/ogg", opus: "audio/ogg; codecs=opus", wma: "audio/x-ms-wma", aif: "audio/aiff", aiff: "audio/aiff",
  ape: "audio/x-ape", wv: "audio/x-wavpack", mpc: "audio/x-musepack", tta: "audio/x-tta", dsf: "audio/x-dsf",
};
const extOf = (t) => (t.rel.match(/\.([^.\\/]+)$/) || [, ""])[1].toLowerCase();
const needsConversion = (t) =>
  state.convertIds.has(t.id) || audio.canPlayType(MIME_BY_EXT[extOf(t)] || "audio/x-unknown") === "";
const converting = new Map();     // id -> promise, so a song is only converted once at a time

function convertTrack(t) {
  if (!converting.has(t.id)) {
    const p = api.send(`/api/convert/${t.id}`).finally(() => converting.delete(t.id));
    converting.set(t.id, p);
  }
  return converting.get(t.id);
}

player.resolve = async (t) => {
  if (!state.canConvert || !needsConversion(t)) { state.playingConverted = null; return `/api/audio/${t.id}`; }
  setStatus(`Converting “${t.title}” (${extOf(t).toUpperCase()}) so this browser can play it…`);
  let res;
  try { res = await convertTrack(t); }
  catch (err) { throw new Error(`Couldn't convert it for playback: ${err.message}`); }
  state.playingConverted = { id: t.id, from: extOf(t).toUpperCase(), to: res.format };
  renderActivity(true);
  return `/api/converted/${t.id}`;
};

player.onerror = async (track, mediaError, convertReason) => {
  if (convertReason) {
    state.playErrors.set(track.id, convertReason);
    render();
    note(`Couldn't play “${track.title}”: ${convertReason}`, "error");
    return "skip";
  }
  // The browser couldn't play the original. If the file itself is fine, try a converted copy once.
  if (state.canConvert && !state.convertIds.has(track.id)) {
    let chk = null;
    try { chk = await api.get(`/api/check/${track.id}`); } catch { /* fall through */ }
    if (chk && chk.exists && chk.readable && chk.size > 0) {
      state.convertIds.add(track.id);
      return "retry";
    }
  }
  await explainPlayError(track, mediaError);
  return "skip";
};

player.onplaying = (track) => {
  if (state.playErrors.delete(track.id)) render();   // it plays now (e.g. the file was fixed)
  updateNowSub();
  // Convert the next song ahead of time so it starts without a wait.
  if (state.canConvert && player.order.length > 1) {
    const next = player.order[(player.index + 1) % player.order.length];
    if (next && next !== track && needsConversion(next)) convertTrack(next).catch(() => {});
  }
};

function updateNowSub() {
  const t = player.current;
  if (!t) return;
  const base = [t.artist, t.album].filter(Boolean).join(", ") || t.rel;
  const c = state.playingConverted;
  $("#nowSub").textContent = c && c.id === t.id ? `${base}  ·  converted from ${c.from} for playback` : base;
}
player.onchange = () => {
  const t = player.current;
  const playing = player.state === "playing";
  $("#playIcon").innerHTML = playing ? PAUSE_ICON : PLAY_ICON;
  $("#playBtn").setAttribute("aria-label", playing ? "Pause" : "Play");
  if (t) {
    $("#nowTitle").textContent = (player.state === "paused" ? "Paused: " : "") + t.title;
    updateNowSub();
    document.title = `${t.title} – MusicSync`;
    const i = indexInView(t.id);
    if (i >= 0) ensureVisible(i);
  } else {
    $("#nowTitle").textContent = "Not playing";
    $("#nowSub").textContent = "Double-click a song to play it";
    document.title = "MusicSync";
    $("#seek").value = 0; $("#seek").style.setProperty("--pct", "0%"); $("#elapsed").textContent = "0:00"; $("#total").textContent = "0:00";
  }
  if ("mediaSession" in navigator) {
    navigator.mediaSession.metadata = t ? new MediaMetadata({ title: t.title, artist: t.artist, album: t.album }) : null;
    navigator.mediaSession.playbackState = playing ? "playing" : t ? "paused" : "none";
  }
  render();
};

$("#playBtn").addEventListener("click", () => {
  if (player.state === "playing") player.pause();
  else if (player.state === "paused") player.resume();
  else playFromView(byId(state.focus) || null);
});
$("#nextBtn").addEventListener("click", () => player.next());
$("#prevBtn").addEventListener("click", () => player.previous());

if ("mediaSession" in navigator) {   // keyboard media keys
  navigator.mediaSession.setActionHandler("play", () => $("#playBtn").click());
  navigator.mediaSession.setActionHandler("pause", () => player.pause());
  navigator.mediaSession.setActionHandler("stop", () => player.stop());
  navigator.mediaSession.setActionHandler("nexttrack", () => player.next());
  navigator.mediaSession.setActionHandler("previoustrack", () => player.previous());
}

const volume = $("#volume"), seek = $("#seek");

{ // Save on every song change, and clear the saved spot when playback stops.
  const before = player.onchange;
  player.onchange = () => { before(); savePlayback(); };
}

// ---------- Where you left off ----------
// Saved on the server every few seconds while playing, and on pause, seek, song change and
// closing the page, so the next visit can pick up at the same song and position.
let lastSavedAt = 0, playbackRestored = false;

function playbackSnapshot() {
  const t = player.current;
  if (!t) return {};
  return {
    track: t.id, position: audio.currentTime || 0, index: player.index,
    order: player.order.map((x) => x.id), source: player.source.map((x) => x.id),
    shuffle: player.shuffle, repeat: player.repeat,
    playing: player.state === "playing",          // automatic updates wait while you're listening
  };
}
function savePlayback({ leaving = false } = {}) {
  if (!playbackRestored) return;                 // don't overwrite the saved spot before it's been offered
  lastSavedAt = Date.now();
  fetch("/api/playback", {
    method: "POST", keepalive: leaving,           // keepalive: still sent while the page is closing
    headers: { "Content-Type": "application/json", "X-MusicSync": "1" },
    body: JSON.stringify(playbackSnapshot()),
  }).catch(() => { /* server away: the next save will try again */ });
}
audio.addEventListener("timeupdate", () => { if (player.state === "playing" && Date.now() - lastSavedAt > 5000) savePlayback(); });
audio.addEventListener("pause", () => savePlayback());
audio.addEventListener("seeked", () => savePlayback());
addEventListener("pagehide", () => savePlayback({ leaving: true }));
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") savePlayback({ leaving: true }); });

/** After the library loads: put the last song back, paused at the saved position. */
async function restorePlayback() {
  if (playbackRestored) return;
  let saved = null;
  try { saved = await api.get("/api/playback"); } catch { /* nothing saved */ }
  playbackRestored = true;
  if (!saved || player.current) return;
  const toTracks = (ids) => ids.map(byId).filter(Boolean);
  const track = byId(saved.track);
  if (!track) return;                            // the song is gone from the library
  let order = toTracks(saved.order), source = toTracks(saved.source);
  let index = order.indexOf(track);
  if (index < 0) { order = state.view.slice(); index = Math.max(0, order.indexOf(track)); }
  if (!source.length) source = order.slice();
  player.setShuffle(saved.shuffle); player.setRepeat(saved.repeat);
  savePref("musicsync.shuffle", saved.shuffle ? "on" : "off"); savePref("musicsync.repeat", saved.repeat);
  renderModes();
  player.restore(source, order, index, saved.position || 0);
  const i = indexInView(track.id);
  if (i >= 0) { state.focus = state.anchor = track.id; state.sel = new Set([track.id]); ensureVisible(i); render(); }
  setStatus(`Picked up where you left off: “${track.title}” at ${fmtTime(saved.position || 0)}. Press play to continue.`);
}

// ---------- Play mode toggles ----------
function loadPref(key, fallback) { try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; } }
function savePref(key, value) { try { localStorage.setItem(key, value); } catch { /* private mode */ } }

player.setShuffle(loadPref("musicsync.shuffle", "off") === "on");
// Repeat is on (loop the whole list) or off. Older versions saved "once"/"forever".
player.setRepeat(loadPref("musicsync.repeat", "off") === "off" ? "off" : "on");

function renderModes() {
  const set = (btn, pressed, label) => {
    btn.setAttribute("aria-pressed", String(pressed));
    btn.title = label;
    btn.setAttribute("aria-label", label);
  };
  set($("#shuffleBtn"), player.shuffle,
    player.shuffle ? "Shuffle on: random order, reshuffled each time round" : "Shuffle off: plays in list order");
  set($("#repeatBtn"), player.repeat !== "off",
    player.repeat !== "off" ? "Repeat on: starts over at the end of the list" : "Repeat off: stops at the end of the list");
}

$("#shuffleBtn").addEventListener("click", () => {
  player.setShuffle(!player.shuffle);
  savePref("musicsync.shuffle", player.shuffle ? "on" : "off");
  renderModes();
});
$("#repeatBtn").addEventListener("click", () => {
  player.setRepeat(player.repeat === "off" ? "on" : "off");
  savePref("musicsync.repeat", player.repeat);
  renderModes();
});
renderModes();

// ---------- Light / dark ----------
const MOON = '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>';
const SUN = '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>';
const darkQuery = matchMedia("(prefers-color-scheme: dark)");
const isDark = () => (document.documentElement.dataset.theme || (darkQuery.matches ? "dark" : "light")) === "dark";
function renderTheme() {
  const dark = isDark();
  $("#themeIcon").innerHTML = dark ? SUN : MOON;
  const label = dark ? "Switch to light mode" : "Switch to dark mode";
  $("#themeBtn").title = label;
  $("#themeBtn").setAttribute("aria-label", label);
}
$("#themeBtn").addEventListener("click", () => {
  const next = isDark() ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  savePref("musicsync.theme", next);
  renderTheme();
});
darkQuery.addEventListener("change", renderTheme);
renderTheme();

volume.value = loadPref("musicsync.volume", "0.7");
audio.volume = +volume.value;
volume.addEventListener("input", () => { audio.volume = +volume.value; savePref("musicsync.volume", volume.value); });

let seeking = false;
/** The played part of the seek bar is drawn as the orangenta energy bar. */
function paintSeek() {
  const max = +seek.max || 0;
  seek.style.setProperty("--pct", max ? `${Math.min(100, (+seek.value / max) * 100)}%` : "0%");
}
seek.addEventListener("input", () => { seeking = true; $("#elapsed").textContent = fmtTime(+seek.value); paintSeek(); });
seek.addEventListener("change", () => { if (player.current) audio.currentTime = +seek.value; seeking = false; });
audio.addEventListener("loadedmetadata", () => {
  seek.max = isFinite(audio.duration) ? audio.duration : (player.current?.duration || 0);
  $("#total").textContent = fmtTime(+seek.max);
});
audio.addEventListener("timeupdate", () => {
  if (seeking || !player.current) return;
  seek.value = audio.currentTime;
  paintSeek();
  $("#elapsed").textContent = fmtTime(audio.currentTime);
});

// =====================================================================
// Dialogs
// =====================================================================
function message(title, body, { okLabel = "OK", cancel = false } = {}) {
  const dlg = $("#msg");
  $("#msgTitle").textContent = title;
  $("#msgBody").textContent = body;
  $("#msgOk").textContent = okLabel;
  $("#msgCancel").hidden = !cancel;
  dlg.returnValue = "";
  dlg.showModal();
  return new Promise((resolve) => dlg.addEventListener("close", () => resolve(dlg.returnValue === "ok"), { once: true }));
}

function pickFolder(title, start, { mustExist }) {
  const dlg = $("#picker"), list = $("#pickerList"), input = $("#pickerPath"), hint = $("#pickerHint");
  let parent = null;
  $("#pickerTitle").textContent = title;
  hint.textContent = mustExist ? "" : "You can type a folder that doesn't exist yet; it's created when you sync.";

  async function go(path) {
    try {
      const res = await api.get(`/api/browse?path=${encodeURIComponent(path || "")}`);
      input.value = res.path;
      parent = res.parent;
      $("#pickerUp").disabled = parent == null;
      $("#pickerOk").disabled = !res.path;
      list.innerHTML = res.dirs.length
        ? res.dirs.map((d) => `<li tabindex="0" data-path="${esc(d.path)}">${esc(d.name)}</li>`).join("")
        : `<li class="none">No folders inside</li>`;
      list.scrollTop = 0;
    } catch (err) {
      hint.textContent = err.message;
      $("#pickerOk").disabled = mustExist;
    }
  }

  list.onclick = (e) => { const li = e.target.closest("li[data-path]"); if (li) go(li.dataset.path); };
  list.onkeydown = (e) => { if (e.key === "Enter") { const li = e.target.closest("li[data-path]"); if (li) { e.preventDefault(); go(li.dataset.path); } } };
  $("#pickerUp").onclick = () => { if (parent != null) go(parent); };
  $("#pickerGo").onclick = () => go(input.value);
  input.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); go(input.value); } };
  input.oninput = () => { $("#pickerOk").disabled = !input.value.trim(); };

  dlg.returnValue = "";
  dlg.showModal();
  go(start);
  return new Promise((resolve) => dlg.addEventListener("close",
    () => resolve(dlg.returnValue === "ok" && input.value.trim() ? input.value.trim() : null), { once: true }));
}

// =====================================================================
// Start-up
// =====================================================================
(async function init() {
  renderHead();
  applyView();
  try {
    pollActivity();
    const s = await api.get("/api/state");
    state.canConvert = !!s.canConvert;
    $("#recursive").checked = s.recursive;
    state.folders = s.libraries || [];
    state.missingFolders = new Set((s.missingLibraries || []).map((f) => f.toLowerCase()));
    renderFolders();
    state.device = s.device;
    state.savedDevice = s.savedDevice;
    updateDeviceInfo();
    await refreshDrives();

    if (s.job && s.job.running) await finishScan();       // the server is reading the last library
    else if (s.trackCount) await loadTracks();
    else setStatus("Choose a music folder to begin.");
    if (state.tracks.length) await restorePlayback(); else playbackRestored = true;

    if (state.device || state.savedDevice) {
      applyDevice(await api.send("/api/device/refresh"));
      await refreshDrives();
      if (state.device) scheduleAutoSync(2500);
    }
  } catch (err) {
    setStatus("Can't reach MusicSync. Start it again from the Start menu (or start.bat).");
  }
})();

// =====================================================================
// About and updates (the version number at the bottom right)
// =====================================================================
const updates = { info: null, loadedVersion: null };

/** Release notes are Markdown: show headings, bullets, **bold** and `code`; everything else as text. */
function notesHtml(md) {
  const inline = (s) => esc(s)
    .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?![*\w])/g, "$1<em>$2</em>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
  let html = "", list = 0;
  const close = (to) => { while (list > to) { html += "</ul>"; list--; } };
  for (const raw of md.replace(/\r/g, "").split("\n")) {
    const line = raw.replace(/\s+$/, "");
    const h = line.match(/^#{1,6}\s+(.*)/);
    const li = line.match(/^(\s*)[-*]\s+(.*)/);
    if (h) { close(0); html += `<h3>${inline(h[1])}</h3>`; }
    else if (li) {
      const depth = Math.min(3, Math.floor(li[1].length / 2) + 1);
      while (list < depth) { html += "<ul>"; list++; }
      close(depth);
      html += `<li>${inline(li[2])}</li>`;
    } else if (/^\s+\S/.test(line) && list) {
      html = html.replace(/<\/li>$/, ` ${inline(line.trim())}</li>`);   // a bullet's next line
    } else if (line.trim()) { close(0); html += `<p>${inline(line)}</p>`; }
    else close(0);
  }
  close(0);
  return html;
}

function showUpdateInfo(u) {
  updates.info = u;
  const btn = $("#versionBtn");
  btn.textContent = `v${u.current}`;
  btn.classList.toggle("has-update", !!u.available);
  btn.title = u.available ? `MusicSync ${u.available.version} is available` : "About MusicSync and updates";
  $("#aboutTitle").textContent = `MusicSync ${u.current}`;
  $("#aboutRepo").textContent = u.source || "";
  $("#updateAutoCheck").checked = u.autoCheck;
  $("#updateAutoInstall").checked = u.autoInstall;
  $("#updateAutoInstallRow").hidden = !u.canInstall;
  $("#updateAutoCheck").disabled = $("#updateCheckBtn").disabled = !u.repo || u.state !== "idle";
  // The wording comes from MusicSync itself, so it matches the tray icon's "Check for updates".
  let text = u.summary || "";
  if (u.state === "installing") text += " This page reloads by itself.";
  $("#updateText").textContent = text;
  const prog = $("#updateProgress");
  prog.hidden = u.state !== "downloading";
  prog.value = u.progress || 0;
  const notes = $("#updateNotes");
  notes.hidden = !(u.available && u.available.notes);
  if (u.available) notes.innerHTML = notesHtml(u.available.notes || "");
  const rel = $("#updateRelease");
  rel.hidden = !u.available;
  if (u.available) rel.href = u.available.url;
  const install = $("#updateInstallBtn");
  install.hidden = !(u.available && u.canInstall);
  install.disabled = u.state !== "idle";
  if (u.available) install.textContent = `Install ${u.available.version}`;
  $("#updateHint").textContent = u.canInstall
    ? "Installing needs administrator permission, because MusicSync is in Program Files. Your settings, ticks and music aren't touched."
    : (u.available ? "This copy runs from source: download the new version from the release page, or update your copy of the repo." : "");
}

async function refreshUpdates() {
  try { showUpdateInfo(await api.get("/api/update")); } catch { /* server busy or restarting */ }
}

/** While an update installs, MusicSync goes away and comes back as the new version: reload then. */
async function waitForNewVersion() {
  const from = updates.loadedVersion;
  const until = Date.now() + 10 * 60 * 1000;
  while (Date.now() < until) {
    await new Promise((r) => setTimeout(r, 2000));
    try {
      const p = await api.get("/api/ping");
      if (p.version && p.version !== from) { location.reload(); return; }
      const u = await api.get("/api/update");
      if (u.state === "idle" && !u.available) break;
      showUpdateInfo(u);
      if (u.state === "idle" && u.error) return;          // it didn't start: the dialog says why
    } catch { /* restarting */ }
  }
}

$("#versionBtn").addEventListener("click", () => { refreshUpdates(); $("#about").showModal(); });
$("#updateCheckBtn").addEventListener("click", async () => {
  showUpdateInfo({ ...updates.info, state: "checking", summary: "Checking for updates…" });
  try { showUpdateInfo(await api.send("/api/update/check")); } catch (err) { message("Couldn't check for updates", err.message); }
});
for (const [id, key] of [["#updateAutoCheck", "autoCheck"], ["#updateAutoInstall", "autoInstall"]]) {
  $(id).addEventListener("change", async (e) => {
    try { showUpdateInfo(await api.send("/api/update/settings", { [key]: e.target.checked })); }
    catch (err) { message("Couldn't save that", err.message); }
  });
}
$("#updateInstallBtn").addEventListener("click", async () => {
  const u = updates.info;
  if (!u || !u.available) return;
  if (state.busy) { message("Wait a moment", "Let the current task finish, then install the update."); return; }
  try {
    await api.send("/api/update/install");
    showUpdateInfo({ ...u, state: "downloading", progress: 0, summary: `Downloading MusicSync ${u.available.version}… 0%` });
    player.pause();
    const poll = setInterval(refreshUpdates, 700);
    await waitForNewVersion();
    clearInterval(poll);
  } catch (err) {
    message("Couldn't install the update", err.message);
  }
});

(async () => {
  try {
    const u = await api.get("/api/update");
    updates.loadedVersion = u.current;
    showUpdateInfo(u);
  } catch { /* shown on the next try */ }
  setInterval(() => { if (!$("#about").open) refreshUpdates(); }, 10 * 60 * 1000);
})();

// =====================================================================
// Device settings: how songs are named on this device, and its playlists.
// Saved on the device itself (in a hidden .musicsync folder), so they go
// wherever the device goes. Nothing moves until the next sync.
// =====================================================================
const PLAYER_PRESETS = {
  sandisk: { folder: "", ext: ".m3u", sep: "\\", bom: false,
    hint: "Playlists go next to the songs, which is where the Clip Sport looks for them. On the player, open them in Music or Card mode (Folder mode doesn't show playlists)." },
  surfans: { folder: "\\playlist_data", ext: ".m3u", sep: "\\", bom: false,
    hint: "Playlists go in a playlist_data folder at the top of the card, with paths like ..\\Music\\Song.mp3, so the device folder should be the card's Music folder. On the player: My music › My song list › Load playlist." },
  g3: { folder: "", ext: ".m3u", sep: "/", bom: false,
    hint: "Playlists go next to the songs. On the player: Playlist tab › Import playlist, then pick the playlist file. Run Music scan after syncing, and import again after a sync changes a playlist." },
  custom: { hint: "Choose where playlists go and how their paths are written. Your player's manual usually says." },
};

function devsetRead() {
  const preset = $("#plPreset").value;
  const custom = { folder: $("#plFolder").value.trim(), ext: $("#plExt").value, sep: $("#plSep").value, bom: $("#plBom").checked };
  const p = preset === "custom" ? custom : { ...custom, ...PLAYER_PRESETS[preset] };
  return {
    layout: (document.querySelector("#devset input[name=layout]:checked") || {}).value || "folders",
    playlists: {
      enabled: $("#plOn").checked, genre: $("#plGenre").checked, artist: $("#plArtist").checked, album: $("#plAlbum").checked,
      folder: p.folder, ext: p.ext, sep: p.sep, bom: p.bom, preset, minSongs: Math.max(1, +$("#plMin").value || 1),
    },
  };
}

function devsetShowOptions() {
  const on = $("#plOn").checked;
  $("#plOpts").classList.toggle("off", !on);
  for (const el of $("#plOpts").querySelectorAll("input, select")) el.disabled = !on;
  const preset = $("#plPreset").value;
  $("#plPresetHint").textContent = PLAYER_PRESETS[preset].hint;
  $("#plCustom").hidden = preset !== "custom";
}

let devsetPreviewTimer = 0;
function devsetPreview() {
  clearTimeout(devsetPreviewTimer);
  devsetPreviewTimer = setTimeout(async () => {
    const box = $("#devsetPreview");
    try {
      const p = await api.send("/api/device/preview", { settings: devsetRead() });
      const rows = [];
      if (p.song) rows.push(["A song", p.song]);
      if (p.playlist) rows.push([`Playlist (${p.count.toLocaleString()} in all)`, p.playlist], ["…which lists it as", p.line || ""]);
      else if ($("#plOn").checked) rows.push(["Playlists", "None yet: tick some songs first."]);
      box.innerHTML = rows.map(([k, v]) => `<div><span>${esc(k)}</span><code>${esc(v)}</code></div>`).join("");
    } catch { box.textContent = ""; }
  }, 150);
}

$("#deviceSettingsBtn").addEventListener("click", () => {
  if (!state.device) return;
  const s = state.device.settings || { layout: "folders", playlists: {} };
  const p = s.playlists || {};
  for (const r of document.querySelectorAll("#devset input[name=layout]")) r.checked = r.value === s.layout;
  $("#plOn").checked = !!p.enabled;
  $("#plGenre").checked = p.genre !== false; $("#plArtist").checked = p.artist !== false; $("#plAlbum").checked = p.album !== false;
  // Which player preset matches the saved settings (else "Other player" with the details).
  const preset = p.preset && PLAYER_PRESETS[p.preset] ? p.preset
    : (Object.keys(PLAYER_PRESETS).find((k) => k !== "custom" && ["folder", "ext", "sep", "bom"].every((f) => PLAYER_PRESETS[k][f] === p[f])) || (p.enabled ? "custom" : "sandisk"));
  $("#plPreset").value = preset;
  $("#plFolder").value = p.folder || ""; $("#plExt").value = p.ext || ".m3u"; $("#plSep").value = p.sep || "\\"; $("#plBom").checked = !!p.bom;
  $("#plMin").value = p.minSongs || 1;
  $("#devsetFor").textContent = `For ${state.device.folder}. These are saved on the device, so they go wherever it goes.`;
  devsetShowOptions();
  devsetPreview();
  $("#devset").showModal();
});
$("#devset").addEventListener("change", () => { devsetShowOptions(); devsetPreview(); });
$("#devset").addEventListener("input", (e) => { if (e.target.matches("#plFolder, #plMin")) devsetPreview(); });

$("#devset").addEventListener("close", async () => {
  if ($("#devset").returnValue !== "default") return;
  const settings = devsetRead();
  if (settings.playlists.enabled && !settings.playlists.genre && !settings.playlists.artist && !settings.playlists.album) {
    settings.playlists.enabled = false;
  }
  let res;
  try { res = await api.send("/api/device/settings", { settings }); }
  catch (err) { message("Couldn't save the device settings", err.message); return; }
  applyDevice(res);
  const p = res.pending || {};
  const work = [p.renames && `rename or move ${p.renames.toLocaleString()} song(s)`, p.updates && `update ${p.updates.toLocaleString()} song(s)`,
    p.playlists && "update the playlists"].filter(Boolean);
  if (!work.length) { note("Device settings saved."); return; }
  if ($("#autoSync").checked) { note(`Device settings saved. Auto-sync will ${work.join(", ")}.`); return; }
  const now = await message("Device settings saved",
    `The next sync will ${work.join(", ")} on ${state.device.folder}. Renaming is quick: nothing is copied again.\n\nSync now?`,
    { okLabel: "Sync now", cancel: true });
  if (now) $("#syncBtn").click();
});
