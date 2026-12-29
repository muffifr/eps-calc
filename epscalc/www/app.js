/* EPS Calc (phone). The numbers all come from eps_room_calculator.py (the laptop file), run by Pyodide. */
"use strict";
let py, API, D;                      // Pyodide, phone_api, defaults from Python
let S = {};                          // current room: {fields, doors, windows, job:{transport, margin}, pdf:{...}}
let store;                           // rates file, laptop eps_rates.json format 7
let jobs = [];                       // saved jobs
let R = null, C = null;              // last calc and cost results
let rateSig = "";
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const A = window.Android || null;    // the phone's file bridge (absent in a desktop browser)
const DESK = new URLSearchParams(location.search).has("desk");   // the laptop: EPS Calc.pyw serves these screens
if (DESK) document.body.classList.add("desk");
/* where things are kept: the phone's own storage, or files next to EPS Calc.pyw on the laptop */
const LS = DESK ? {
  m: {}, n: Date.now() * 1000,   // save numbers keep rising across reloads (the program ignores older ones)
  getItem(k) { return k in this.m ? this.m[k] : null; },
  setItem(k, v) { v = String(v); if (this.m[k] === v) return; this.m[k] = v; this.send(k, v); },
  removeItem(k) { if (!(k in this.m)) return; delete this.m[k]; this.send(k, ""); },
  send(k, v) {
    const url = `/api/data/${k}?n=${++this.n}`;
    fetch(url, { method: "POST", body: v, keepalive: v.length < 60000 })
      .then(r => { if (!r.ok) r.text().then(t => toast(t, 5000)); })
      .catch(() => { if (!navigator.sendBeacon(url, v)) toast("Could not save: is AAES still running?", 5000); });
  },
} : localStorage;
const UPDATE_URL = "https://github.com/muffifr/eps-calc/releases/latest/download/version.json";
let SET = { update_url: UPDATE_URL, check_on_start: true, minis: true };   // update settings (saved as eps_settings)
let START_PID = null;
const vtuple = v => (String(v || "0").match(/\d+/g) || ["0"]).slice(0, 4).map(Number);
const newer = (a, b) => { const x = vtuple(a), y = vtuple(b); for (let i = 0; i < Math.max(x.length, y.length); i++) {
  if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); } return false; };
function deskApi() {                 // the same calls as phone_api in Pyodide, run by the laptop's own Python
  const call = (fn, a) => {
    const x = new XMLHttpRequest();
    x.open("POST", "/api/call/" + fn, false);
    try { x.send(JSON.stringify(a)); } catch (e) { throw new Error("\nAAES has stopped. Close this window and open AAES (EPS Calc.pyw) again."); }
    if (x.status !== 200) throw new Error("\n" + (x.responseText || "AAES has stopped. Close this window and open AAES (EPS Calc.pyw) again."));
    return JSON.parse(x.responseText);
  };
  return new Proxy({}, { get: (_, fn) => (...a) => call(fn, a) });
}

function toast(msg, ms = 2600) {
  const t = $("#toast"); t.textContent = msg; t.classList.remove("hide");
  clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.add("hide"), ms);
}
function sheet(html) { $("#sheetBody").innerHTML = html; $("#sheet").classList.remove("hide"); }
function closeSheet() { $("#sheet").classList.add("hide"); }
$("#sheet").addEventListener("click", e => { if (e.target.id === "sheet") closeSheet(); });
function ask(title, html, okText, onOk) {
  sheet(`<h3 style="margin:0 0 10px">${esc(title)}</h3>${html}
    <div class="btns"><button class="btn alt" id="askNo">Cancel</button><button class="btn" id="askOk">${esc(okText)}</button></div>`);
  $("#askNo").onclick = closeSheet;
  $("#askOk").onclick = () => { if (onOk() !== false) closeSheet(); };
}

/* ---------- saving on the phone ---------- */
function persist() {
  LS.setItem("eps_store", JSON.stringify(store));
  LS.setItem("eps_current", JSON.stringify(S));
  LS.setItem("eps_jobs", JSON.stringify(jobs));
}
let saveT;
function persistSoon() { clearTimeout(saveT); saveT = setTimeout(persist, 400); }

/* ---------- start ---------- */
async function start() {
  if (DESK) return startDesk();
  try {
    const files = ["eps_room_calculator.py", "phone_api.py", "phone_canvas.py", "tkinter/__init__.py", "tkinter/ttk.py",
                   "tkinter/filedialog.py", "tkinter/messagebox.py", "tkinter/font.py"];
    const texts = Promise.all(files.map(f => fetch("py/" + f).then(r => r.text())));   // fetched while Python loads
    py = await loadPyodide({ indexURL: "pyodide/" });
    $("#splashMsg").textContent = "Loading the room calculator…";
    py.FS.mkdirTree("/home/pyodide/tkinter");
    const txt = await texts;
    files.forEach((f, i) => py.FS.writeFile("/home/pyodide/" + f, txt[i]));
    const key = await pycKey(txt), had = await pycRestore(key);
    API = py.pyimport("phone_api");
    if (!had) setTimeout(() => pycSave(key), 3000);   // compiled files kept for the next start
    D = JSON.parse(API.defaults());
  } catch (e) {
    $("#splashMsg").innerHTML = "Could not start the calculator.<br><small>" + esc(e) +
      "</small><br><br>Please update <b>Android System WebView</b> from the Play Store and open the app again.";
    return;
  }
  opened();
}
/* Phone start: Python compiles the calculator files on every start (about a second on a phone). After the
   first start the compiled files are kept (IndexedDB) and used again while the files are exactly the same:
   the key is a hash of every file, so an update compiles once more and never runs old code. */
const PYC_MODS = ["eps_room_calculator", "phone_api", "phone_canvas"];
async function pycKey(texts) {
  try {
    const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(texts.join("\u0000")));
    return [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, "0")).join("");
  } catch (e) { return null; }
}
function pycDb() {
  return new Promise((ok, bad) => {
    const r = indexedDB.open("eps_pyc", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("c");
    r.onsuccess = () => ok(r.result); r.onerror = () => bad(r.error);
  });
}
async function pycRestore(key) {
  if (!key) return false;
  try {
    const db = await pycDb();
    const got = await new Promise(ok => { const q = db.transaction("c").objectStore("c").get("pyc"); q.onsuccess = () => ok(q.result); q.onerror = () => ok(null); });
    if (!got || got.key !== key) return false;
    const tag = py.runPython("import sys; sys.implementation.cache_tag");
    if (got.tag !== tag) return false;
    py.FS.mkdirTree("/home/pyodide/__pycache__");
    for (const m of PYC_MODS) py.FS.writeFile(`/home/pyodide/__pycache__/${m}.${tag}.pyc`, got.files[m]);
    return true;
  } catch (e) { return false; }
}
async function pycSave(key) {
  if (!key) return;
  try {
    py.runPython(`
import py_compile, importlib.util
for m in ${JSON.stringify(PYC_MODS)}:
    src = "/home/pyodide/" + m + ".py"
    py_compile.compile(src, cfile=importlib.util.cache_from_source(src), doraise=True,
                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
`);
    const tag = py.runPython("import sys; sys.implementation.cache_tag"), files = {};
    for (const m of PYC_MODS) files[m] = py.FS.readFile(`/home/pyodide/__pycache__/${m}.${tag}.pyc`);
    const db = await pycDb();
    db.transaction("c", "readwrite").objectStore("c").put({ key, tag, files }, "pyc");
  } catch (e) { }
}
function heartbeat() {          // every 30 s; every second while the program cannot be reached
  let lost = false;
  const beat = async () => {
    try {
      const p = await (await fetch("/api/ping", { cache: "no-store" })).json();
      if (START_PID && p.pid !== START_PID) { location.reload(); return; }   // restarted (update): load the new screens
      if (lost) { lost = false; $("#offBar").classList.add("hide"); }
    } catch (e) {
      if (!lost) { lost = true; setTimeout(() => { if (lost) $("#offBar").classList.remove("hide"); }, 4000); }
    }
    setTimeout(beat, lost ? 1000 : 30000);
  };
  setTimeout(beat, 30000);
}
function opened() {
  try { store = JSON.parse(API.normalise_store(LS.getItem("eps_store") || "{}")); }
  catch (e) { store = JSON.parse(API.normalise_store("{}")); }
  try { jobs = JSON.parse(LS.getItem("eps_jobs") || "[]"); } catch (e) { jobs = []; }
  try { S = JSON.parse(LS.getItem("eps_current") || "null"); } catch (e) { S = null; }
  if (!S || !S.fields) S = sample();
  try { SET = { ...SET, ...JSON.parse(LS.getItem("eps_settings") || "{}") }; } catch (e) { /* defaults */ }
  if (!SET.update_url) SET.update_url = UPDATE_URL;
  applyTheme();
  try { SYNC = { ...SYNC, ...JSON.parse(LS.getItem("eps_sync") || "{}") }; } catch (e) { /* defaults */ }
  if (!SYNC.device) SYNC.device = DESK ? "Laptop" : "Phone";
  fixS();
  buildRoom();
  recalc();
  $("#splash").classList.add("hide");
  if (SET.check_on_start && (DESK || (A && A.checkUpdate))) setTimeout(() => checkUpdate(true), 1500);
  if (syncOn()) setTimeout(() => { pricesPull(false); invPush(); }, 800);
}
const DISCLAIMER = "<b>Please note:</b> this tool only works out what the user has entered. It is not certified by an engineer for structural strength. " +
  "Following the proposed drawings is at the user's discretion.";
window.addEventListener("load", () => kbarInit());
function saveSet() { LS.setItem("eps_settings", JSON.stringify(SET)); }
/* Appearance: Auto follows the phone / Windows dark setting; drawings and PDFs stay white */
function sysDark() {
  try { if (!DESK && A && A.isNight) return !!A.isNight(); } catch (e) { /* older app */ }
  return !!(window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches);
}
const THEMES = ["Auto", "Light", "Dark"];
const themeBtn = document.getElementById("themeBtn");
if (themeBtn) themeBtn.onclick = () => { SET.theme = THEMES[(THEMES.indexOf(SET.theme || "Auto") + 1) % 3]; saveSet(); applyTheme(); };
function applyTheme() {
  const t = SET.theme || "Auto", dark = t === "Dark" || (t === "Auto" && sysDark());
  document.documentElement.classList.toggle("dark", dark);
  const m = document.querySelector('meta[name="theme-color"]'); if (m) m.content = dark ? "#123f5c" : "#1b5e86";
  try { if (A && A.setDark) A.setDark(dark); } catch (e) { /* older app */ }
  const b = document.getElementById("themeBtn");
  if (b) { b.textContent = { Auto: "\u25D0 Auto", Light: "\u2600 Light", Dark: "\u263E Dark" }[t] || t;
           b.title = `Appearance: ${t}. Click for ${THEMES[(THEMES.indexOf(t) + 1) % 3]}.`; }
}
if (window.matchMedia) matchMedia("(prefers-color-scheme: dark)").addEventListener?.("change", () => applyTheme());
document.addEventListener("visibilitychange", () => { if (!document.hidden) applyTheme(); });
async function startDesk() {
  $("#splashMsg").textContent = "Loading the room calculator…";
  try {
    const d = await (await fetch("/api/data", { cache: "no-store" })).json();
    for (const [k, v] of Object.entries(d)) if (v !== null) LS.m[k] = v;
    API = deskApi();
    D = JSON.parse(API.defaults());
  } catch (e) {
    $("#splashMsg").innerHTML = "Could not start the calculator.<br><small>" + esc(String(e).trim().split("\n").pop()) +
      "</small><br><br>Close this window and double-click <b>EPS Calc</b> again.";
    return;
  }
  document.title = "AAES " + D.version;
  opened();
  try { START_PID = (await (await fetch("/api/ping", { cache: "no-store" })).json()).pid; } catch (e) { /* later */ }
  heartbeat();
  addEventListener("pagehide", () => { persist(); navigator.sendBeacon("/api/bye", "1"); });
}
function sample() {
  return { fields: { ...D.fields }, doors: D.doors.map(r => [...r]), windows: D.windows.map(r => [...r]),
           job: { transport: "", margin: String(D.margin) }, pdf: {} };
}
function fixS() {
  S.fields = { ...D.fields, ...S.fields };
  S.job = { transport: "", margin: String(D.margin), ...(S.job || {}) };
  const t = new Date();
  S.pdf = { quote: true, materials: true, drawings: true, to: "", att: "", project: "", date: "", sub: "Supply and installation, complete as below",
            rate: "", heading: "", extra: [["", "", ""], ["", "", ""], ["", "", ""]], off: {}, room_line: true, ...(S.pdf || {}) };
  S.doors = S.doors || []; S.windows = S.windows || [];
}

/* ---------- tabs ---------- */
document.querySelectorAll("#tabs button").forEach(b => b.onclick = () => showTab(b.dataset.t));
function showTab(t) {
  if (t === "inv") invoiceSheet();
  if (t === "upd") updatesView($("#tab-upd"));
  document.querySelectorAll("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.t === t));
  document.querySelectorAll(".tab").forEach(s => s.classList.toggle("on", s.id === "tab-" + t));
  document.body.classList.toggle("drawing", t === "draw");
  if (t === "draw") drawPage();
}

/* ---------- Room tab ---------- */
const LEN = "text", NUM = "decimal";
function fIn(key, label, mode = LEN, hint = "", list = null) {
  const dl = list ? `<datalist id="dl-${key}">${list.map(v => `<option value="${esc(v)}">`).join("")}</datalist>` : "";
  return `<div class="f"><label for="f-${key}">${label}</label><input id="f-${key}" data-k="${key}" inputmode="${mode}"
    autocomplete="off" ${list ? `list="dl-${key}"` : ""} value="${esc(S.fields[key])}">${dl}</div>` +
    (hint ? `<div class="hint" id="h-${key}">${hint}</div>` : "");
}
function fCombo(key, label, opts, mode, ph) {   // drop-down list with "Other (type)" for your own size, like the laptop
  const v = String(S.fields[key] ?? ""), other = !opts.includes(v);
  return `<div class="f"><label for="f-${key}">${label}</label><select id="f-${key}" data-combo="${key}">${
    opts.map(o => `<option${!other && o === v ? " selected" : ""}>${esc(o)}</option>`).join("")}
    <option value="__other"${other ? " selected" : ""}>Other (type)…</option></select></div>
    <div class="f${other ? "" : " hide"}" id="o-${key}"><label>Your own</label><input data-k="${key}" inputmode="${mode}"
    autocomplete="off" placeholder="${ph}" value="${esc(other ? v : "")}"></div>`;
}
function fMm(key, label, hint = "") {           // pipe wall thickness: 1, 1.5, 2 mm or your own
  const v = String(S.fields[key] ?? "").trim(), n = parseFloat(v), std = [1, 1.5, 2], other = !(std.includes(n) && /^[\d.]+\s*(mm)?$/.test(v));
  return `<div class="f"><label for="f-${key}">${label}</label><select id="f-${key}" data-combo="${key}">${
    std.map(x => `<option value="${x}"${!other && x === n ? " selected" : ""}>${x} mm</option>`).join("")}
    <option value="__other"${other ? " selected" : ""}>Other…</option></select></div>
    <div class="f${other ? "" : " hide"}" id="o-${key}"><label>Your own (mm)</label><input data-k="${key}" inputmode="decimal"
    autocomplete="off" placeholder="e.g. 1.2" value="${esc(other ? v : "")}"></div>` + (hint ? `<div class="hint" id="h-${key}">${hint}</div>` : "");
}
function fSel(key, label, opts) {
  return `<div class="f"><label for="f-${key}">${label}</label><select id="f-${key}" data-k="${key}">${
    opts.map(o => `<option${o === S.fields[key] ? " selected" : ""}>${esc(o)}</option>`).join("")}</select></div>`;
}
function fChk(key, label) {
  return `<label class="chk"><input type="checkbox" data-k="${key}" ${S.fields[key] ? "checked" : ""}>${label}</label>`;
}
const DRY = () => String(S.fields && S.fields.job_kind || "").startsWith("Drywall");
function jobVis() {                       // drywall: only the job type and drywall sections
  const t = $("#tab-room"); if (t) t.classList.toggle("dry", DRY());
}
function restVis() {                      // "carries the truss" boxes only for a front or back brick wall
  const box = $("#restBox"); if (!box) return;
  const brick = k => String(S.fields["w_" + k] || "").startsWith("Existing");
  let any = false;
  for (const k of ["front", "back"]) {
    const el = box.querySelector(`[data-k="rest_${k}"]`); if (!el) continue;
    el.closest("label").classList.toggle("hide", !brick(k)); any = any || brick(k);
  }
  box.classList.toggle("hide", !any);
}
function buildRoom() {
  const W = D.wall_types;
  $("#tab-room").innerHTML = `${DESK ? "" : `<label class="chk minisw"><input type="checkbox" id="miniOn" ${SET.minis ? "checked" : ""}>Drawing at the top (follows the section you are in)</label><div class="cmini pinmini" data-mini="pin"></div>`}<div class="rin"><div class="rcol">
  <div class="card" data-card="job"><h3>Job type</h3>${fSel("job_kind", "This job is", D.job_kinds || ["EPS panel room", "Drywall"])}<div class="hint">Drywall: C channels 16 in apart (an 8' x 4' sheet rests on 4), U channel top and bottom.</div></div>
  <div class="card" data-card="dw"><h3>Drywall</h3>
    ${fIn("dw_walls", "Wall lengths (ft)", LEN, "One length per wall, comma separated. Examples: 12, 10 &nbsp; 8'6, 14")}
    ${fIn("dw_h", "Wall height", LEN, "Examples: 8 &nbsp; 9'6")}
    ${fSel("dw_sides", "Boarded", D.dw_sides || ["Both sides", "One side"])}
    ${fIn("dw_board", "Board (name on the Rates page)", "text", "8' x 4' sheet. Default: Gypsum Board 8x4")}
  </div>
  <div class="card" data-card="size"><h3>Size and roof</h3>${MINI("size")}
    ${fIn("span", "Span (ft)")}${fIn("length", "Length (ft)")}
    ${fSel("roof", "Roof type", ["Gable", "Single slope"])}
    ${fSel("ss_truss", "Single-slope truss", D.ss_types)}<div class="hint">Auto: one tube up to 15 ft, two tubes beyond. Triangle: like half a gable truss.</div>
    ${fSel("high", "High side (single slope)", ["Back", "Front"])}<div class="hint">Which long wall is the tall one. The roof falls to the other side.</div>
    ${fIn("eave", "Eave height", LEN, "Column height. Examples: 9.25 &nbsp; 9'3 &nbsp; 9'-3\"")}
    ${fIn("ridge", "Ridge height (blank = auto)")}<div class="hint blue" id="ridgeHint"></div>
    ${fIn("overhang", "Overhang (blank = auto)", LEN, "Blank = auto: 1 ft if length x span is over 500 sq ft, else 6 in")}
    ${fIn("roof_len", "Roof sheet length (blank = auto)", LEN, "Blank = auto: slope length + overhang at each eave, rounded up to the next inch")}
  </div>
  <div class="card" data-card="panels"><h3>Panels</h3>${MINI("panels")}
    ${fIn("thick", "Wall panel thickness (in)", NUM, "Default 2 in (blank = 2). U channel is as wide as the panel, C channel is 1 in wider")}
    ${fIn("thick_p", "Partition thickness (in)", NUM, "Blank = same as the walls")}
    ${fIn("thick_r", "Roof panel thickness (in)", NUM, "Blank = same as the walls")}
    ${fSel("vert", "Wall vertical channel", ["C channel", "U channel"])}
    ${fSel("win_type", "Window frame channel", ["C channel", "U channel"])}
  </div>
  <div class="card" data-card="steel"><h3>Steel</h3>${MINI("steel")}
    ${fCombo("truss_tube", "Truss tube (deep x wide, in)", ["Auto", ...D.tube_sizes], LEN, "e.g. 4x2")}
    ${fCombo("truss_mm", "Truss tube wall (mm)", ["Auto", "1.5", "2"], NUM, "e.g. 1.6")}<div class="hint blue" id="trussHint"></div>
    ${fSel("purlin_type", "Purlin type", ["Tube", "C channel"])}
    ${fCombo("purlin_tube", "Purlin tube (deep x wide, in)", D.tube_sizes, LEN, "e.g. 4x2")}
    ${fCombo("purlin_ch", "Purlin C channel web (in)", D.pc_webs || ["3", "4", "5", "6"], NUM, "e.g. 8")}<div class="hint">C channel purlin: lips 0.5, flanges 2, web as chosen (3 in = 0.5+2+3+2+0.5 in). Priced as the wall C channel of that size. Tube wall (mm) is for tube purlins only.</div>
    ${fIn("joint", "Truss joint at column (in)", NUM, "Gable and triangle trusses: the top tube's lowest inches merged into the bottom tube at the column. 0 = sits on it. Blank = 1.")}
    ${fMm("col_mm", "Column pipe wall")}
    ${fMm("purlin_mm", "Purlin tube wall")}
    ${fMm("brace_mm", "Brace tube wall", "Braces of gable, triangle and two-tube trusses. Brace size = truss tube width.")}
  </div></div><div class="rcol">
  <div class="card" data-card="walls"><h3>Walls (front is the bottom of the plan)</h3>${MINI("walls")}
    ${fSel("w_front", "Front wall", W)}${fSel("w_back", "Back wall", W)}${fSel("w_left", "Left wall", W)}${fSel("w_right", "Right wall", W)}
    <div id="restBox">${fChk("rest_front", "Front brick wall carries the truss (no columns)")}${fChk("rest_back", "Back brick wall carries the truss (no columns)")}<div class="hint">For an existing brick wall: the truss ends rest on the wall, so that side gets no columns. A corner column stays where a panel wall meets it.</div></div>
    ${fIn("bays", "Bay lengths along length", LEN, "Comma separated. Blank = equal bays of 15 ft or less")}
    ${fIn("parts", "Partition positions (ft)", LEN, "Distance from the left end. Comma separated. Blank = none")}
  </div>
  <div class="card" data-card="doors"><h3>Doors</h3>${MINI("doors")}<div id="doors"></div>
    <button class="btn alt sm" id="addDoor">+ Add door</button></div>
  <div class="card" data-card="wins"><h3>Windows</h3>${MINI("wins")}<div id="wins"></div>
    <button class="btn alt sm" id="addWin">+ Add window</button></div>
  <div class="card" data-card="opts"><h3>Options</h3>${MINI("opts")}
    ${fSel("purlin", "Purlins", ["Full length", "Truss to truss"])}
    ${fChk("extra_eave", "Purlins at the roof edges (instead of wall U channel)")}
    ${fChk("gutter", "Rain gutter required")}
    ${fChk("carry", "Reuse wall panel offcuts (store)")}
    ${fSel("margin", "Screw / anchor / cap margin", ["5%", "3%"])}
    ${fIn("spare", "Spare wall panels", NUM)}
  </div>
  <div class="btns phoneonly"><button class="btn red" id="clearAll">Clear all</button></div></div></div>
  ${DESK ? `<div class="rside"><div class="card dmini"><div class="dmbar"><button class="dbtn sm" id="mPrev" title="Previous drawing">&#9664;</button>
    <div id="mTitle"></div><button class="dbtn sm" id="mNext" title="Next drawing">&#9654;</button>
    <button class="dbtn sm" id="mPin" title="Keep this drawing (stop following the box you are in)">&#128204;</button>
    <button class="btn alt sm" id="mBig">Bigger view</button></div><div id="mpic"></div></div>
    <div class="card mlive"><div class="mlh"><h3>Materials (live)</h3><button class="btn alt sm" id="mAll">Full list</button></div><div id="rmat"></div></div></div>` : ""}`;
  $("#tab-room").querySelectorAll("[data-combo]").forEach(el => el.addEventListener("change", () => {
    const k = el.dataset.combo, box = $("#o-" + k), inp = box.querySelector("input");
    if (el.value === "__other") {
      box.classList.remove("hide"); inp.focus();
      if (inp.value.trim()) S.fields[k] = inp.value; else return;
    } else { box.classList.add("hide"); inp.value = ""; S.fields[k] = el.value; }
    recalcSoon();
  }));
  $("#tab-room").querySelectorAll("[data-k]").forEach(el => {
    const ev = el.type === "checkbox" || el.tagName === "SELECT" ? "change" : "input";
    el.addEventListener(ev, () => { S.fields[el.dataset.k] = el.type === "checkbox" ? el.checked : el.value; restVis(); jobVis(); recalcSoon(); });
  });
  restVis(); jobVis();
  $("#addDoor").onclick = () => { S.doors.push([...D.new_door]); drawOpenings(); recalcSoon(); };
  $("#addWin").onclick = () => { S.windows.push([...D.new_window]); drawOpenings(); recalcSoon(); };
  $("#clearAll").onclick = clearAll;
  if (DESK) {
    $("#mPrev").onclick = () => { dPage = (dPage + NPAGES - 1) % NPAGES; FOC = null; drawSide(); };
    $("#mNext").onclick = () => { dPage = (dPage + 1) % NPAGES; FOC = null; drawSide(); };
    $("#mPin").onclick = () => { PIN = !PIN; $("#mPin").classList.toggle("on", PIN); drawSide(); };
    $("#mPin").classList.toggle("on", PIN);
    $("#mBig").onclick = () => showTab("draw");
    $("#mpic").onclick = () => showTab("draw");
    $("#mAll").onclick = () => showTab("mat");
  }
  $("#tab-room").addEventListener("focusin", e => followFocus(e.target));
  $("#tab-room").addEventListener("change", e => { if (e.target.dataset.o) followFocus(e.target); });
  if (!DESK) {
    $("#miniOn").onchange = e => { SET.minis = e.target.checked; saveSet(); drawMinis(); };
    $("#tab-room").addEventListener("click", e => {
      const m = e.target.closest(".cmini");
      if (m && m.dataset.page !== undefined) { dPage = +m.dataset.page; showTab("draw"); }
    });
    let st = null;                          // scrolling: the pinned drawing follows the section just under it
    $("#tab-room").onscroll = () => { clearTimeout(st); st = setTimeout(() => {
      const pin = $(".pinmini"); if (!pin || pin.classList.contains("off")) return;
      const y = pin.getBoundingClientRect().bottom + 12, ae = document.activeElement;
      if (ae && ae.closest && ae.closest("#tab-room [data-card]")) {            // typing: keep the section of the box you are in while it is on screen
        const r = ae.getBoundingClientRect(); if (r.bottom > y && r.top < innerHeight) return;
      }
      const c = [...document.querySelectorAll("#tab-room [data-card]")].find(x => x.getBoundingClientRect().bottom > y + 40);
      if (c && c.dataset.card !== PINCARD) { PINCARD = c.dataset.card; drawMinis(); }
    }, 120); };
  }
  drawOpenings();
}
// ---- the small drawing that follows the box you are working in
let FOC = null, PIN = false;
const CARDFOC = {};                      // phone: what each section's small drawing shows now
const T = (page, view, hl, label) => ({ page, view, hl, label });
const FIELD_FOC = {
  span: T(0, "room", null, "Floor plan"), length: T(0, "room", null, "Floor plan"),
  roof: T(3, "section", null, "Cross section"), ss_truss: T(3, "section", null, "Cross section"),
  high: T(3, "section", null, "Cross section"), eave: T(3, "section", null, "Cross section"),
  ridge: T(3, "section", null, "Cross section"), overhang: T(1, null, null, "Roof framing"),
  roof_len: T(2, null, null, "Roof panels"), thick_r: T(2, null, null, "Roof panels"),
  thick: T(4, null, null, "Long walls"), vert: T(4, null, null, "Long walls"), win_type: T(4, null, null, "Long walls"),
  thick_p: T(5, null, null, "End walls and partitions"),
  truss_tube: T(3, "joint", null, "Truss joint at the column"), truss_mm: T(3, "joint", null, "Truss joint at the column"),
  joint: T(3, "joint", null, "Truss joint at the column"), col_mm: T(3, "joint", null, "Truss joint at the column"),
  brace_mm: T(3, "truss", null, "Truss"),
  purlin_type: T(3, "joint", null, "Purlin at the column joint"), purlin_ch: T(3, "joint", null, "Purlin at the column joint"),
  purlin_tube: T(1, null, null, "Roof framing"), purlin_mm: T(1, null, null, "Roof framing"),
  purlin: T(1, null, null, "Roof framing"), extra_eave: T(1, null, null, "Roof framing"),
  rest_front: T(3, "section", null, "Cross section"), rest_back: T(3, "section", null, "Cross section"),
  bays: T(1, null, null, "Roof framing (columns)"), parts: T(0, "room", null, "Floor plan"),
};
for (const w of ["front", "back", "left", "right"])
  FIELD_FOC["w_" + w] = T(0, "room", "wall:" + w, `Floor plan, ${w} wall`);
const CARD_DEF = { size: "roof", panels: "thick", steel: "joint", walls: "span", opts: "purlin" };
function openingFoc(kind, i) {            // a door or window row: its wall, zoomed, the opening outlined
  const row = S[kind][i]; if (!row) return null;
  const wall = row[kind === "doors" ? 3 : 2], long = wall === "front" || wall === "back";
  const tag = (kind === "doors" ? "door:" : "win:") + (i + 1);
  const t = T(long ? 4 : 5, "wall:" + wall, tag, `${wall[0].toUpperCase() + wall.slice(1)} wall, ${kind === "doors" ? "door" : "window"} ${i + 1}`);
  t.plan = { tag, kind, i, name: (kind === "doors" ? "D" : "W") + (i + 1) };
  return t;
}
function planFoc(t) {                      // the floor plan, whole room, with this door/window outlined and its distance from the corner
  const row = S[t.plan.kind][t.plan.i] || [], wall = row[t.plan.kind === "doors" ? 3 : 2], pos = row[t.plan.kind === "doors" ? 4 : 3];
  const m = pageOf(0)[2] || {}, room = m.room, w = m["wall:" + wall], h = m[t.plan.tag];
  const p = T(0, null, t.plan.tag, `Floor plan, ${t.plan.name}`);
  if (!room) return p;
  p.vr = [room[0] - 14, room[1] - 14, room[2] + 14, room[3] + 14];
  if (!w || !h) return p;
  const v = String(pos || "").trim(), lab = (/^[0-9.]+$/.test(v) ? v + " ft" : v) + " to centre";
  const horiz = wall === "front" || wall === "back", c = "#e67e22";
  let x0, y0, x1, y1, tx, ty, anc = "middle";
  if (horiz) {
    const wc = (w[1] + w[3]) / 2, y = wall === "front" ? Math.min(wc - 26, h[1] - 12) : Math.max(wc + 26, h[3] + 12);   // inside the room, past the door swing
    x0 = w[0]; x1 = (h[0] + h[2]) / 2; y0 = y1 = y; tx = (x0 + x1) / 2; ty = y + (wall === "front" ? -6 : 16);
  } else {
    const wc = (w[0] + w[2]) / 2, x = wall === "left" ? Math.max(wc + 26, h[2] + 12) : Math.min(wc - 26, h[0] - 12);
    y0 = w[3]; y1 = (h[1] + h[3]) / 2; x0 = x1 = x; tx = x + (wall === "left" ? 8 : -8); ty = (y0 + y1) / 2 + 4; anc = wall === "left" ? "start" : "end";
  }
  const tick = (x, y) => horiz ? `<line x1="${x}" y1="${y - 6}" x2="${x}" y2="${y + 6}" stroke="${c}" stroke-width="2"/>` : `<line x1="${x - 6}" y1="${y}" x2="${x + 6}" y2="${y}" stroke="${c}" stroke-width="2"/>`;
  p.extra = `<line x1="${x0}" y1="${y0}" x2="${x1}" y2="${y1}" stroke="${c}" stroke-width="2"/>${tick(x0, y0)}${tick(x1, y1)}` +
    `<text x="${tx}" y="${ty}" text-anchor="${anc}" font-family="Segoe UI, Arial" font-size="13" font-weight="700" fill="${c}" paint-order="stroke" stroke="#fff" stroke-width="4">${esc(lab)}</text>`;
  return p;
}
function focOf(el) {
  if (DRY()) return null;
  if (el.dataset.o) return openingFoc(el.dataset.o, +el.dataset.i);
  const k = el.dataset.k || el.dataset.combo || (el.closest("[id^=o-]") || {}).id?.slice(2);
  return FIELD_FOC[k] || null;
}
function cardFoc(card) {
  if (DRY()) return T(0, null, null, "Drywall walls");
  if (CARDFOC[card]) return CARDFOC[card];
  if (card === "doors") return S.doors.length ? openingFoc("doors", 0) : T(4, null, null, "Long walls");
  if (card === "wins") return S.windows.length ? openingFoc("windows", 0) : T(4, null, null, "Long walls");
  return FIELD_FOC[CARD_DEF[card]];
}
function followFocus(el) {
  const t = focOf(el); if (!t) return;
  if (DESK) { if (PIN) return; FOC = t; dPage = t.page; drawSide(); return; }
  const card = el.closest("[data-card]"); if (!card) return;
  CARDFOC[card.dataset.card] = t; PINCARD = card.dataset.card; drawMinis();
}
function MINI(card) { return ""; }         // v24.0.9: one drawing pinned at the top of the phone Room tab instead of one per section
let PINCARD = "size";                         // phone: the section the pinned drawing shows
function pageOf(i) { if (!dCache[i]) dCache[i] = JSON.parse(API.drawing(i)); return dCache[i]; }
function focusSvg(t, aspect) {             // the drawing, zoomed to t.view (kept at the box's shape), t.hl outlined
  const [name, svg, marks] = pageOf(t.page);
  const m = (marks || {}), v = t.vr || (t.view && m[t.view]), h = t.hl && m[t.hl];
  let out = t.extra ? svg.replace("</svg>", t.extra + "</svg>") : svg;
  if (h) out = out.replace("</svg>", `<rect x="${h[0] - 4}" y="${h[1] - 4}" width="${h[2] - h[0] + 8}" height="${h[3] - h[1] + 8}" rx="5" fill="#f39c1222" stroke="#e67e22" stroke-width="3"/></svg>`);
  if (v) {
    let [x0, y0, x1, y1] = v;
    if (h) { x0 = Math.min(x0, h[0] - 8); y0 = Math.min(y0, h[1] - 8); x1 = Math.max(x1, h[2] + 8); y1 = Math.max(y1, h[3] + 8); }
    const cut = `M-9999 -9999H19999V19999H-9999Z M${x0 - 6} ${y0 - 6}V${y1 + 6}H${x1 + 6}V${y0 - 6}Z`;
    out = out.replace("</svg>", `<path d="${cut}" fill="#ffffff" fill-rule="evenodd"/></svg>`);
    let w = x1 - x0, hh = y1 - y0;
    if (w / hh < aspect) { const nw = hh * aspect; x0 -= (nw - w) / 2; w = nw; } else { const nh = w / aspect; y0 -= (nh - hh) / 2; hh = nh; }
    out = out.replace(/viewBox="[^"]*"/, `viewBox="${x0.toFixed(1)} ${y0.toFixed(1)} ${w.toFixed(1)} ${hh.toFixed(1)}"`);
  }
  return [name, out, !!(v || h)];
}
function drawMinis(only) {                 // phone: a small drawing at the top of each section
  if (DESK) return;
  document.querySelectorAll(".cmini").forEach(el => {
    const card = el.dataset.mini === "pin" ? PINCARD : el.dataset.mini;
    if (only && card !== only) return;
    if (!SET.minis || !R || !R.ok) { el.innerHTML = ""; el.classList.add("off"); return; }
    el.classList.remove("off");
    const t = cardFoc(card); if (!t) { el.innerHTML = ""; return; }
    el.dataset.page = t.page;
    if (t.plan) {                          // doors / windows: the plan above the wall elevation
      el.classList.add("two"); const a = (el.clientWidth || 360) / 150, p = planFoc(t);
      el.innerHTML = `<div class="half">${focusSvg(p, a)[1]}<div class="cmt">${esc(p.label)}</div></div>` +
        `<div class="half">${focusSvg(t, a)[1]}<div class="cmt">${esc(t.label)}</div></div>`;
      return;
    }
    el.classList.remove("two");
    const [name, svg] = focusSvg(t, (el.clientWidth || 360) / Math.max(60, (el.clientHeight || 190) - 20));
    el.innerHTML = svg + `<div class="cmt">${esc(t.label)}</div>`;
  });
}
let miniTimer = null;
function drawMinisSoon() { clearTimeout(miniTimer); miniTimer = setTimeout(() => drawMinis(), 350); }
function clearAll() {
  ask("Clear all", `<p>Clear all entered sizes and dimensions?${DESK ? " (Undo can bring them back.)" : ""}</p>`, "Clear", () => {
    for (const k of SIZE_KEYS) S.fields[k] = "";
    S.fields.thick = "2";                 // panel thickness goes back to the default, 2 in
    S.doors = []; S.windows = []; buildRoom(); recalc(); showTab("room");
  });
}
const SIZE_KEYS = ["span", "length", "eave", "ridge", "overhang", "roof_len", "bays", "parts", "thick", "thick_p", "thick_r", "spare"];
function emptyJob() {                     // New job: no sizes, no doors or windows, no quoted figures (saved rates stay)
  const s = sample();
  for (const k of SIZE_KEYS) s.fields[k] = "";
  s.fields.thick = "2";
  s.doors = []; s.windows = [];
  return s;
}
function drawSide() {                    // laptop Room page: the drawing and the materials beside the boxes
  if (!DESK || !$("#mpic")) return;
  if (!R.ok) {
    $("#mTitle").textContent = "Drawing"; $("#mpic").innerHTML = `<div class="err" style="margin:8px">${esc(R.error)}</div>`;
    $("#rmat").innerHTML = ""; return;
  }
  const pic = $("#mpic"), t = FOC && FOC.page === dPage ? FOC : null;
  pic.classList.toggle("two", !!(t && t.plan));
  if (t && t.plan) {                       // doors / windows: the plan above the wall elevation
    const a = (pic.clientWidth || 420) / ((pic.clientHeight || 400) / 2 - 22), p = planFoc(t);
    $("#mTitle").innerHTML = `${esc(t.label)}<small>Floor plan and wall elevation, ${dPage + 1} of ${NPAGES}${PIN ? " · pinned" : ""}</small>`;
    pic.innerHTML = `<div class="half">${focusSvg(p, a)[1]}<div class="cmt">${esc(p.label)}</div></div>` +
      `<div class="half">${focusSvg(t, a)[1]}<div class="cmt">${esc(t.label)}</div></div>`;
  } else {
  const [name, svg, zoomed] = t ? focusSvg(t, (pic.clientWidth || 420) / (pic.clientHeight || 300)) : [...pageOf(dPage).slice(0, 2), false];
  $("#mTitle").innerHTML = `${esc(t ? t.label : name)}<small>${t && zoomed ? name + " (zoomed), " : ""}${dPage + 1} of ${NPAGES}${PIN ? " · pinned" : ""}</small>`;
  pic.innerHTML = svg;
  }
  const warn = R.notes.filter(n => n.startsWith("WARNING"));
  $("#rmat").innerHTML = (warn.length ? `<div class="notes">${warn.map(n => `<p class="w">${esc(n)}</p>`).join("")}</div>` : "") +
    `<div class="ml">${R.rows.map(([k, it, q]) => `<div class="r ${k}"><div class="it">${esc(it)}</div><div class="q">${esc(q)}</div></div>`).join("")}</div>`;
}
function drawOpenings() {
  const walls = ["front", "back", "left", "right"];
  const sel = (arr, i, j, opts) => `<select data-o="${arr}" data-i="${i}" data-j="${j}">${
    opts.map(o => `<option${o === S[arr][i][j] ? " selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
  const inp = (arr, i, j) => `<input data-o="${arr}" data-i="${i}" data-j="${j}" inputmode="text" value="${esc(S[arr][i][j])}">`;
  const mini = (lab, html, cls = "") => `<div class="mini ${cls}"><label>${lab}</label>${html}</div>`;
  $("#doors").innerHTML = S.doors.map((d, i) => `<div class="oc"><div class="h">Door ${i + 1}<button class="x" data-del="doors" data-i="${i}">✕</button></div>
    <div class="row3">${mini("W (ft)", inp("doors", i, 0))}${mini("H (ft)", inp("doors", i, 1))}${mini("Type", sel("doors", i, 2, D.door_types), "span2")}
    ${mini("Wall", sel("doors", i, 3, walls))}${mini("Centre from left (ft)", inp("doors", i, 4))}${mini("Hinge", sel("doors", i, 5, D.hinges))}
    ${mini("Opens", sel("doors", i, 6, D.swings))}</div></div>`).join("") || `<div class="hint">No doors.</div>`;
  S.windows.forEach(w => { while (w.length < 6) w.push(w.length === 4 ? "3" : "Window frame"); });  // older saves
  $("#wins").innerHTML = S.windows.map((w, i) => `<div class="oc"><div class="h">Window ${i + 1}<button class="x" data-del="windows" data-i="${i}">✕</button></div>
    <div class="row3">${mini("W (ft)", inp("windows", i, 0))}${mini("H (ft)", inp("windows", i, 1))}${mini("Wall", sel("windows", i, 2, walls))}
    ${mini("Centre from left (ft)", inp("windows", i, 3))}${mini("Sill (ft)", inp("windows", i, 4))}${mini("Type", sel("windows", i, 5, D.win_types || ["Window frame"]), "span2")}</div></div>`).join("") || `<div class="hint">No windows.</div>`;
  document.querySelectorAll("[data-o]").forEach(el => el.addEventListener(el.tagName === "SELECT" ? "change" : "input", () => {
    S[el.dataset.o][+el.dataset.i][+el.dataset.j] = el.value; recalcSoon();
  }));
  document.querySelectorAll("[data-del]").forEach(b => b.onclick = () => {
    S[b.dataset.del].splice(+b.dataset.i, 1); drawOpenings(); recalcSoon();
  });
}

/* ---------- calculating ---------- */
let calcT;
function recalcSoon() {
  if (typingBox()) { PEND.calc = true; return; }               // phone: wait until you leave the box
  clearTimeout(calcT); calcT = setTimeout(() => { calcT = null; recalc(); }, 300);
}
/* phone (24.2.0): what you type is used when you leave the box (Enter, ✓ on the bar, or tap elsewhere) */
const PEND = { calc: false, cost: false };
function typingBox() {
  const a = document.activeElement;
  return !DESK && !!a && a.tagName === "INPUT" && a.type !== "checkbox" && !!a.closest("main");
}
function flushPend() {                                         // run the waiting update now
  const c = PEND.calc, k = PEND.cost; PEND.calc = PEND.cost = false;
  if (c) { clearTimeout(calcT); calcT = null; recalc(); } else if (k) recost(false);
}
function recalc() {
  R = JSON.parse(API.calc(JSON.stringify({ fields: S.fields, doors: S.doors, windows: S.windows, area_mode: store.quote_cfg.area_mode })));
  NPAGES = R.ok && R.npages ? R.npages : 6; dPage %= NPAGES;
  const au = R.ok && R.auto || {};
  $("#ridgeHint").textContent = R.ok ? R.hint : "";
  $("#trussHint").textContent = R.ok ? R.thint : "";
  $("#f-ridge").placeholder = au.ridge || "";
  $("#f-overhang").placeholder = au.overhang || "";
  $("#f-roof_len").placeholder = !String(S.fields.roof_len || "").trim() ? au.roof_len || "" : "";
  $("#sum").textContent = R.ok ? `${R.name.replace("EPS room ", "")} · ${R.area.toLocaleString("en-US", { maximumFractionDigits: 2 })} sq ft` : (DRY() ? "Drywall not complete" : "Room not complete");
  drawMaterials();
  dCache = {};
  if (document.body.classList.contains("drawing")) drawPage();
  drawSide();
  drawMinisSoon();
  record();
  recost(true);
  drawPdf();
  persistSoon();
}
function drawMaterials() {
  const el = $("#tab-mat");
  if (!R.ok) { el.innerHTML = `<div class="err">${esc(R.error)}</div>`; return; }
  const notes = R.notes.map(n => `<p class="${n.startsWith("WARNING") ? "w" : ""}">${esc(n)}</p>`);
  const warn = notes.filter(n => n.includes('class="w"')), rest = notes.filter(n => !n.includes('class="w"'));
  el.innerHTML = (DESK ? `<div class="btns mbtn"><button class="btn alt sm" id="copyList">Copy list</button>
    <button class="btn alt sm" id="saveCsv">Save list as CSV</button><span class="hint">With rates and amounts, as on the Rates page. Copy pastes into Excel.</span></div>` : "") +
    (warn.length ? `<div class="notes">${warn.join("")}</div>` : "") +
    `<div class="ml">${R.rows.map(([k, it, q, how]) => `<div class="r ${k}"><div class="it">${esc(it)}<span class="how">${esc(how)}</span></div><div class="q">${esc(q)}</div></div>`).join("")}</div>
    <div class="notes" style="margin-top:10px">${rest.join("")}</div>`;
  if (DESK) { $("#copyList").onclick = copyList; $("#saveCsv").onclick = saveCsv; }
}
function copyList() {
  const text = C.csv.map(r => r.join("\t")).join("\n");
  navigator.clipboard.writeText(text).then(() => toast("Copied " + C.csv.length + " lines: paste into Excel"),
                                           () => toast("Could not copy"));
}
function saveCsv() {
  const q = v => { v = String(v); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };
  const text = "\ufeff" + [["Items", "UoM", "Qty", "Rate", "Amount", "Made from"], ...C.csv].map(r => r.map(q).join(",")).join("\r\n") + "\r\n";
  sendFile(R.name + " materials.csv", "text/csv", () => utf8b64(text), false);
}

/* ---------- Rates and Quote ---------- */
function recost(rebuild) {
  C = JSON.parse(API.cost(JSON.stringify({ store, job: S.job })));
  const sig = JSON.stringify([C.rows.map(r => r.name + r.qtyt), store.custom.length, store.misc.length, R && R.ok, S.job.qtype, (S.job.mat_items || []).length]);
  if (rebuild || sig !== rateSig) { rateSig = sig; drawRates(); drawQuote(); }
  else fillCosts();
}
function drawRates() {
  const el = $("#tab-rates");
  if (!R.ok) { el.innerHTML = `<div class="err">Enter the room details first.</div>`; return; }
  el.innerHTML = `<div class="card"><div class="f"><label>M.S. tube rate per kg</label><input class="y" id="kg" inputmode="decimal" value="${esc(store.kg_rate)}"></div>
    <div class="hint">Pipes: grey = rate per ft from the weight (rounded up to the next 10). Type your own rate in the box to use it instead; clear it to go back. Transport is typed for each job.</div></div>
    ${C.rows.map((r, i) => `<div class="rt"><div class="n">${esc(r.name)}${r.job ? " <small>(this job)</small>" : ""}</div>
      <div class="l"><span class="qty">${esc(r.qtyt)} ${esc(r.uom)}</span>
      ${r.pipe ? `<span class="grey" id="g${i}">${esc(r.grey)}</span><input class="y" data-pipe="${esc(r.name)}" inputmode="decimal" placeholder="own" value="${esc(r.own)}">`
               : `<input class="${r.job ? "b" : "y"}" data-rate="${esc(r.name)}" data-job="${r.job ? 1 : ""}" inputmode="decimal" value="${esc(r.rate)}">`}
      <span class="amt" id="a${i}">${esc(r.amt)}</span></div><div class="how" id="w${i}">${esc(r.how)}</div></div>`).join("")}
    <div class="card"><h3>Items added by hand</h3>${store.custom.map((c, i) => `<div class="oc"><div class="row2">
      <div class="mini" style="grid-column:1/3"><label>Name</label><input data-c="${i}" data-f="name" value="${esc(c.name)}"></div>
      <div class="mini"><label>UoM</label><input data-c="${i}" data-f="uom" value="${esc(c.uom)}"></div>
      <div class="mini"><label>Qty</label><input data-c="${i}" data-f="qty" inputmode="decimal" value="${esc(c.qty)}"></div>
      <div class="mini"><label>Rate</label><input class="y" data-c="${i}" data-f="rate" inputmode="decimal" value="${esc(c.rate)}"></div>
      <div class="mini"><label>Amount</label><div style="display:flex;gap:8px;align-items:center"><b id="ca${i}" style="flex:1">${esc(C.custom[i])}</b>
      <button class="x" data-cdel="${i}">✕</button></div></div></div></div>`).join("")}
      <button class="btn alt sm" id="addCustom">+ Add item</button></div>
    <div class="tot" id="rtot">${esc(C.total)}</div>`;
  el.insertAdjacentHTML("afterbegin", lockBar());
  $("#kg").oninput = e => { store.kg_rate = e.target.value; changed(); };
  el.querySelectorAll("[data-pipe]").forEach(i => i.oninput = () => {
    if (i.value.trim()) store.pipe_rates[i.dataset.pipe] = i.value; else delete store.pipe_rates[i.dataset.pipe];
    changed();
  });
  el.querySelectorAll("[data-rate]").forEach(i => i.oninput = () => {
    if (i.dataset.job) S.job.transport = i.value; else store.rates[i.dataset.rate] = i.value;
    changed();
  });
  el.querySelectorAll("[data-c]").forEach(i => i.oninput = () => { store.custom[+i.dataset.c][i.dataset.f] = i.value; changed(); });
  el.querySelectorAll("[data-cdel]").forEach(b => b.onclick = () => { store.custom.splice(+b.dataset.cdel, 1); recost(true); persistSoon(); });
  $("#addCustom").onclick = () => { store.custom.push({ name: "", uom: "units", qty: "1", rate: "" }); recost(true); persistSoon(); };
  lockPrices(el);
}
function changed() { persistSoon(); if (typingBox()) { PEND.cost = true; return; } recost(false); }
function fillCosts() {
  C.rows.forEach((r, i) => {
    const a = $("#a" + i), w = $("#w" + i), g = $("#g" + i);
    if (a) a.textContent = r.amt; if (w) w.textContent = r.how; if (g) g.textContent = r.grey;
  });
  C.custom.forEach((v, i) => { const b = $("#ca" + i); if (b) b.textContent = v; });
  if ($("#rtot")) $("#rtot").textContent = C.total;
  fillQuote();
}
const QTYPE_NAMES = { both: "Full job", mat: "Material only", lab: "Fabrication only" };
const QTYPE_HINT = { both: "Everything, as before: all materials, tubes, labour and misc items, priced per sq ft.",
  mat: "Material only: a list of items with qty and rate. Pick them from this room or from your product list.",
  lab: "Fabrication only: fabrication, transport and the misc items per sq ft. Materials by the client." };
const QTYPE_SUB = { both: "Supply and installation, complete as below", mat: "Supply of materials as below (M.S. structure and labour not included)",
  lab: "Installation (labour) as below, materials by the client" };
const LABOUR_ROWS = ["Fabrication Charges", "Transport"];
const matItems = () => (S.job.mat_items = S.job.mat_items || []);
function itemsCard() {
  const it = matItems(), room = !!(R && R.ok);
  return `<div class="card" id="qitems"><h3>Items</h3><div class="hint">Grey = automatic (the room's qty, your saved price). Type to change it for this job.</div>
    ${it.map((x, i) => `<div class="oc it"><div class="h"><span>${esc(x.name || "(no name)")} <small class="tag">${x.src === "room" ? "ROOM" : "LIST"}</small></span>
      <span class="hb">${moveBtns("imv", i, it.length)}<button class="x" data-idel="${i}">✕</button></span></div>
      <div class="ig"><div class="mini"><label>UoM</label><input data-it="${i}" data-f="uom" list="uomList" value="${esc(x.uom || "")}"></div>
      <div class="mini"><label>Qty</label><input data-it="${i}" data-f="qty" inputmode="decimal" value="${esc(x.qty || "")}"></div>
      <div class="mini"><label>Rate</label><input data-it="${i}" data-f="rate" inputmode="decimal" value="${esc(x.rate || "")}"></div>
      <b class="iamt" id="ia${i}"></b></div><div class="miss" id="ig${i}"></div></div>`).join("")}
    <datalist id="uomList">${UOMS.map(u => `<option value="${esc(u)}">`).join("")}</datalist>
    <div class="btns"><button class="btn alt sm" id="addRoomIt"${room ? "" : " disabled"}>+ From this room</button><button class="btn alt sm" id="addListIt">+ From product list</button></div>
    ${room ? "" : `<div class="hint">Enter the room details to pick items from the room.</div>`}
    <div class="q b"><span>Total</span><span id="q-items"></span></div><div class="miss" id="qmiss"></div></div>`;
}
function itemsWire(el) {
  const it = matItems(), redraw = () => { persistSoon(); const y = el.scrollTop; recost(true); drawPdf(); el.scrollTop = y; };
  el.querySelectorAll("[data-it]").forEach(i => i.oninput = () => { it[+i.dataset.it][i.dataset.f] = i.value; changed(); });
  el.querySelectorAll("[data-idel]").forEach(b => b.onclick = () => { it.splice(+b.dataset.idel, 1); redraw(); });
  el.querySelectorAll("[data-imv]").forEach(b => b.onclick = () => {
    const [i, d] = b.dataset.imv.split(",").map(Number), j = i + d;
    if (j >= 0 && j < it.length) { [it[i], it[j]] = [it[j], it[i]]; redraw(); }
  });
  $("#addRoomIt").onclick = () => roomPicker(redraw);
  $("#addListIt").onclick = () => productPicker(redraw);
}
function roomPicker(done) {                // tick the room's materials to quote; tubes and labour start unticked
  const it = matItems(), have = new Set(it.map(x => x.name)), first = !it.some(x => x.src === "room");
  const on = r => have.has(r.name) || (first && !r.pipe && !LABOUR_ROWS.includes(r.name));
  sheet(`<h3 style="margin:0 0 4px">Items from this room</h3><div class="hint">Tubes and labour start unticked. Untick to take an item out.</div>
    ${C.rows.map((r, i) => `<label class="chk"><input type="checkbox" data-rp="${i}"${on(r) ? " checked" : ""}>${esc(r.name)} — ${esc(r.qtyt)} ${esc(r.uom)}</label>`).join("")}
    <div class="btns"><button class="btn alt" id="rpNo">Cancel</button><button class="btn" id="rpOk">Done</button></div>`);
  $("#rpNo").onclick = closeSheet;
  $("#rpOk").onclick = () => {
    const pick = new Set([...document.querySelectorAll("[data-rp]")].filter(c => c.checked).map(c => C.rows[+c.dataset.rp].name));
    const roomNames = new Set(C.rows.map(r => r.name));
    S.job.mat_items = it.filter(x => !roomNames.has(x.name) || pick.has(x.name));
    for (const r of C.rows) if (pick.has(r.name) && !have.has(r.name)) S.job.mat_items.push({ name: r.name, uom: "", qty: "", rate: "", src: "room" });
    closeSheet(); done();
  };
}
function productPicker(done) {             // the Rates-tab items with their saved prices, or a new name
  sheet(`<h3 style="margin:0 0 6px">Product list</h3><input id="ppQ" placeholder="Search or type a new item" autocomplete="off" style="width:100%">
    <div id="ppL"></div><div class="btns"><button class="btn alt" id="ppNo">Close</button></div>`);
  const add = (name, uom) => {
    matItems().push({ name, uom: uom || "", qty: "", rate: "", src: "list" });
    closeSheet(); done();
    const q = document.querySelector(`[data-it="${matItems().length - 1}"][data-f="qty"]`); if (q) q.focus();
  };
  const list = () => {
    const t = $("#ppQ").value.trim(), lo = t.toLowerCase();
    const ps = C.products.filter(p => !lo || p.name.toLowerCase().includes(lo));
    $("#ppL").innerHTML = ps.map((p, i) => `<div class="prow" data-pp="${i}"><span>${esc(p.name)}</span><small>${p.rate ? esc(p.rate) + (p.uom ? " / " + esc(p.uom) : "") : "no price yet"}</small></div>`).join("") +
      (t && !C.products.some(p => p.name.toLowerCase() === lo) ? `<div class="prow new" id="ppNew"><span>＋ New item: "${esc(t)}"</span></div>` : "");
    $("#ppL").querySelectorAll("[data-pp]").forEach(d => d.onclick = () => add(ps[+d.dataset.pp].name, ps[+d.dataset.pp].uom));
    const n = $("#ppNew"); if (n) n.onclick = () => add(t, "");
  };
  $("#ppQ").oninput = list; $("#ppNo").onclick = closeSheet; list();
}
function fillItems() {
  const q = C.quote;
  (q.items || []).forEach((x, i) => {
    const a = $("#ia" + i); if (!a) return;
    a.textContent = x.amt || "—";
    const qb = document.querySelector(`[data-it="${i}"][data-f="qty"]`), rb = document.querySelector(`[data-it="${i}"][data-f="rate"]`),
      ub = document.querySelector(`[data-it="${i}"][data-f="uom"]`);
    if (qb) qb.placeholder = x.qty_auto ? x.qty_t || "qty" : "";
    if (rb) rb.placeholder = x.rate_auto ? x.rate_t : "price?";
    if (ub) ub.placeholder = x.uom || "";
    $("#ig" + i).textContent = x.gone ? "Not in the room now (qty 0). Type a qty or remove it." : "";
  });
  if ($("#q-items")) $("#q-items").textContent = q.items_total;
  $("#qmiss").textContent = C.missing.length ? `No rate yet for ${C.missing.length} item(s), counted as 0: ${C.missing.join(", ")}` : "";
}
function drawQuote() {
  const el = $("#tab-quote");
  const ln = (k, t, cls = "") => `<div class="q ${cls}"><span>${t}<small id="qh-${k}"></small></span><span id="q-${k}"></span></div>`;
  const qt = S.job.qtype || "both";
  const head = `<div class="card"><h3>Quotation type</h3><div class="seg" id="qtype">${Object.entries(QTYPE_NAMES).map(([k, v]) =>
      `<button data-qt="${k}" class="${k === qt ? "on" : ""}">${v}</button>`).join("")}</div>
    <div class="hint" id="qthint">${esc(QTYPE_HINT[qt])}</div></div>`;
  const wireType = () => el.querySelectorAll("[data-qt]").forEach(b => b.onclick = () => {
    const k = b.dataset.qt;
    if (Object.values(QTYPE_SUB).includes(S.pdf.sub)) S.pdf.sub = QTYPE_SUB[k];      // the PDF sub-line follows, unless you typed your own
    S.job.qtype = k; persistSoon(); recost(true); drawPdf();
  });
  if (qt === "mat") {                       // material quotation: the item list (works without a room too)
    el.innerHTML = head + itemsCard(); wireType(); itemsWire(el); fillItems(); return;
  }
  if (!R.ok) { el.innerHTML = head + `<div class="err"><b>Room details missing.</b> The costs and the rate per sq ft on this tab come from the room. Fill in the Room tab first. A quotation made only of extra lines can still be made on the PDF tab, or choose Material only.</div>`; wireType(); return; }
  el.innerHTML = `<div class="hint" style="margin-bottom:8px">Internal only: never printed for the customer.</div>
  ${head}
  <div class="card"><h3>1. Costs from the Rates tab</h3>${ln("panel", "Wall panels")}${ln("roof", "Roof panels")}${ln("tubes", "M.S. tubes")}
    ${ln("labour", "Labour: fabrication, transport")}${ln("other", "Everything else")}${ln("mat", "Total", "b")}<div class="miss" id="qmiss"></div></div>
  <div class="card" id="qmisc"><h3>2. Misc items (labour), per sq ft</h3><div class="hint">Amount = rate per sq ft x the area chosen in 4 (floor or projected). Names and rates are saved.</div>
    ${store.misc.map((m, i) => `<div class="oc"><div class="row2"><div class="mini" style="grid-column:1/3"><label>Name</label><input data-m="${i}" data-f="name" value="${esc(m.name)}"></div>
      <div class="mini"><label>Rate per sq ft</label><input class="y" data-m="${i}" data-f="rate" inputmode="decimal" value="${esc(m.rate)}"></div>
      <div class="mini"><label>Amount</label><div style="display:flex;gap:8px;align-items:center"><b id="ma${i}" style="flex:1"></b><button class="x" data-mdel="${i}">✕</button></div></div></div></div>`).join("")}
    <button class="btn alt sm" id="addMisc">+ Add misc item</button>${ln("misc", "Misc total", "b")}</div>
  <div class="card"><h3>3. Total cost and profit</h3>${ln("cost", "Total cost (materials + misc)", "b")}
    <div class="f"><label>Profit margin (% of total cost)<small class="hint" style="display:block">default ${D.margin}%, this job only</small></label><input class="b" id="margin" inputmode="decimal" value="${esc(S.job.margin)}"></div>
    ${ln("profit", "Profit")}${ln("price", "Quoted price (cost + profit)", "b")}</div>
  <div class="card"><h3>4. Rate for the customer</h3><div class="hint">Rate = quoted price / area, rounded up to the nearest ${D.round_to}. Projected area = roof plan, overhang included. The area choice is for the quotation only; materials do not change.</div>
    <div class="f"><label>Area for the rate</label><select id="amode">${Object.entries(D.area_modes).map(([k, v]) =>
      `<option value="${k}"${k === (store.quote_cfg.area_mode || "floor") ? " selected" : ""}>${esc(v)}</option>`).join("")}</select></div>
    ${ln("area", "Area (sq ft)")}${ln("exact", "Rate per sq ft before rounding")}
    ${ln("rate", `Rate per sq ft (rounded up to ${D.round_to})`, "big")}${ln("est", "Estimated total (area x rate)", "big")}</div>`;
  $("#amode").onchange = e => { store.quote_cfg.area_mode = e.target.value; persistSoon(); recalc(); };
  el.querySelectorAll("[data-m]").forEach(i => i.oninput = () => { store.misc[+i.dataset.m][i.dataset.f] = i.value; changed(); });
  el.querySelectorAll("[data-mdel]").forEach(b => b.onclick = () => { store.misc.splice(+b.dataset.mdel, 1); recost(true); persistSoon(); });
  $("#addMisc").onclick = () => { store.misc.push({ name: "", rate: "" }); recost(true); persistSoon(); };
  $("#margin").oninput = e => { S.job.margin = e.target.value; changed(); };
  wireType();
  lockPrices(el);
  fillQuote();
}
function fillQuote() {
  if ($("#qitems")) return fillItems();
  const q = C.quote, set = (k, v, h = "") => { const a = $("#q-" + k); if (a) { a.textContent = v; $("#qh-" + k).textContent = h; } };
  if (!$("#q-panel")) return;
  for (const k of ["panel", "roof", "tubes", "labour", "other"]) {
    const off = !q.inc.includes(k), a = $("#q-" + k);
    set(k, off ? "not included" : q[k], off && q[k] !== "0" ? ` (${q[k]} on the Rates tab)` : "");
    a.parentElement.classList.toggle("qoff", off);
  }
  set("mat", q.mat);
  $("#qmisc").classList.toggle("qoff", !q.inc.includes("misc"));
  set("misc", q.misc, `${store.misc.length} item(s) x ${q.area} sq ft`); set("cost", q.cost);
  set("profit", q.profit, `${q.margin}% of ${q.cost}`); set("price", q.price);
  set("area", q.area, q.size); set("exact", q.exact); set("rate", q.rate);
  set("est", q.est, q.round_diff ? `${q.round_diff} against the quoted price, from rounding` : "");
  C.misc.forEach((v, i) => { const b = $("#ma" + i); if (b) b.textContent = v; });
  $("#qmiss").textContent = C.missing.length ? `No rate yet for ${C.missing.length} item(s), counted as 0: ${C.missing.join(", ")}` : "";
  const pr = $("#p-rate"); if (pr) pr.placeholder = q.rate;
}

/* ---------- terms: a saved list per quotation type, untick for this quotation, or add one for this quotation only ---------- */
let TEDIT = -1;                          // the saved term being edited
function termsList() {
  const cfg = store.quote_cfg, k = S.job.qtype || "both";
  cfg.terms_by = cfg.terms_by || { both: [], mat: [], lab: [] };
  return (cfg.terms_by[k] = cfg.terms_by[k] || []);
}
function termsSaved() {                  // keep the old payment notes = the Full job list (older versions read them)
  const cfg = store.quote_cfg; cfg.notes = (cfg.terms_by.both || []).join("\n"); persistSoon();
}
function termsCard() {
  const k = S.job.qtype || "both", L = termsList(), off = S.job.terms_off || [], add = S.job.terms_add || [];
  return `<div class="card" id="tcard"><h3>Terms — ${esc(QTYPE_NAMES[k])}</h3><div class="hint">Saved for ${esc(QTYPE_NAMES[k])} quotations. Untick to leave one out of this quotation.</div>
    ${L.map((t, i) => i === TEDIT ? `<div class="tm"><textarea rows="2" id="tEdit">${esc(t)}</textarea><button class="ed" data-tok="${i}">✓</button></div>`
      : `<div class="tm"><input type="checkbox" data-toff="${i}"${off.includes(t) ? "" : " checked"}><span class="t${off.includes(t) ? " off" : ""}">${esc(t)}</span><button class="ed" data-ted="${i}" title="Change">✎</button><button class="ed" data-tdel="${i}" title="Delete (saved list)">✕</button></div>`).join("")}
    ${L.length ? "" : `<div class="hint">No saved terms for this type yet.</div>`}
    ${add.length ? `<div class="hint" style="margin-top:8px"><b>This quotation only</b></div>` : ""}
    ${add.map((t, i) => `<div class="tm new"><textarea rows="2" data-tadd="${i}" placeholder="Type the term">${esc(t)}</textarea><button class="ed" data-tsave="${i}">Save as default</button><button class="ed" data-tadel="${i}">✕</button></div>`).join("")}
    <div class="btns"><button class="btn alt sm" id="tAddJob">+ Add term for this quotation</button><button class="btn alt sm" id="tAddDef">+ Add default term</button></div></div>`;
}
function termsWire(el) {
  const L = termsList(), redraw = () => { persistSoon(); const y = el.scrollTop; drawPdf(); el.scrollTop = y; };
  S.job.terms_off = S.job.terms_off || []; S.job.terms_add = S.job.terms_add || [];
  const off = S.job.terms_off, add = S.job.terms_add;
  el.querySelectorAll("[data-toff]").forEach(c => c.onchange = () => {
    const t = L[+c.dataset.toff], j = off.indexOf(t);
    if (c.checked && j >= 0) off.splice(j, 1); else if (!c.checked && j < 0) off.push(t);
    redraw();
  });
  el.querySelectorAll("[data-ted]").forEach(b => b.onclick = () => { TEDIT = +b.dataset.ted; redraw(); const e = $("#tEdit"); if (e) e.focus(); });
  el.querySelectorAll("[data-tok]").forEach(b => b.onclick = () => {
    const v = $("#tEdit").value.trim(); if (v) L[TEDIT] = v; else L.splice(TEDIT, 1);
    TEDIT = -1; termsSaved(); redraw();
  });
  el.querySelectorAll("[data-tdel]").forEach(b => b.onclick = () => { L.splice(+b.dataset.tdel, 1); TEDIT = -1; termsSaved(); redraw(); });
  el.querySelectorAll("[data-tadd]").forEach(i => i.oninput = () => { add[+i.dataset.tadd] = i.value; persistSoon(); });
  el.querySelectorAll("[data-tadel]").forEach(b => b.onclick = () => { add.splice(+b.dataset.tadel, 1); redraw(); });
  el.querySelectorAll("[data-tsave]").forEach(b => b.onclick = () => {
    const i = +b.dataset.tsave, v = String(add[i] || "").trim();
    if (!v) return toast("Type the term first");
    L.push(v); add.splice(i, 1); termsSaved(); redraw(); toast("Saved for " + QTYPE_NAMES[S.job.qtype || "both"] + " quotations");
  });
  $("#tAddJob").onclick = () => { add.push(""); redraw(); const t = el.querySelector(`[data-tadd="${add.length - 1}"]`); if (t) t.focus(); };
  $("#tAddDef").onclick = () => { L.push(""); TEDIT = L.length - 1; redraw(); const e = $("#tEdit"); if (e) e.focus(); };
}

/* ---------- PDF tab ---------- */
function drawPdf() {
  const el = $("#tab-pdf"), P = S.pdf, cfg = store.quote_cfg, mat = S.job.qtype === "mat";
  const room = !!(R && R.ok);              // no room: a quotation of typed lines only; line 1, material list and drawings wait for the room
  const off = room ? "" : " disabled";
  const jf = (k, lab, ph = "") => `<div class="f wide"><label>${lab}</label><input data-p="${k}" value="${esc(P[k])}" placeholder="${esc(ph)}"></div>`;
  const cf = (k, lab, mode = "text") => `<div class="f wide"><label>${lab}</label><input class="y" data-cfg="${k}" inputmode="${mode}" value="${esc(cfg[k])}"${k === "prep_name" ? ' placeholder="Ali Abbas"' : ""}></div>`;
  const ct = (k, lab) => `<div class="mini" style="margin:6px 0"><label>${lab}</label><textarea class="y" rows="2" data-cfg="${k}">${esc(cfg[k])}</textarea></div>`;
  const t = new Date(), today = `${t.getDate()}-${t.toLocaleString("en-US", { month: "short" })}-${String(t.getFullYear()).slice(2)}`;
  el.innerHTML = `<div class="card"><h3>What goes into the PDF</h3>
    <label class="chk"><input type="checkbox" id="p-quote" ${P.quote ? "checked" : ""}>Quotation (your letterhead, page 1)</label>
    <label class="chk${off ? " dim" : ""}"><input type="checkbox" id="p-materials" ${P.materials && room ? "checked" : ""}${off}>Material list (installer list, no prices)</label>
    <label class="chk${off ? " dim" : ""}"><input type="checkbox" id="p-drawings" ${P.drawings && room ? "checked" : ""}${off}>Drawings (plan, roof, cross section, walls)</label>
    <div class="hint">Costs, margin, misc items and material rates are never printed.</div></div>
  <div id="qpart">
  ${room ? "" : `<div class="err warnq"><b>Room details missing.</b> The room line (area x rate), material list and drawings are left out. You can still make a quotation from the extra lines below, or fill in the Room tab first.</div>`}
  ${mat ? `<div class="card"><h3>Price</h3><div class="f"><label>Items total<small class="hint" style="display:block">Material only: the items from the Quote tab</small></label><b>${esc(C.quote.items_total || "0")}</b></div>
    <div class="hint">${matItems().length} item(s). Add or change them on the Quote tab.</div></div>` : `<div class="card"><h3>Price</h3>
    <label class="chk${off ? " dim" : ""}"><input type="checkbox" id="p-room" ${P.room_line && room ? "checked" : ""}${off}>Room line on the quotation (line 1: area x rate, with the room points)</label>
    <div class="hint">${room ? "Untick to quote only the extra lines you type below." : "Enter the room details to add the room line."}</div>
    ${room ? `<div id="rpart">
    <div class="f"><label>${esc(C.quote.area_label)} (sq ft)</label><b>${esc(C.quote.area)}</b></div>
    <div class="f"><label>Rate per sq ft<small class="hint" style="display:block">blank = from the Quote tab</small></label><input class="y" id="p-rate" inputmode="decimal" value="${esc(P.rate)}" placeholder="${esc(C.quote.rate)}"></div>
    <div class="f"><label>Estimated total</label><b id="p-est"></b></div></div>` : ""}</div>`}
  <div class="card"><h3>This job</h3>${jf("to", "To")}${jf("att", "Att")}${jf("project", "Project")}${jf("date", "Date", today)}
    ${room ? `<div class="rpart2">${jf("heading", "Line 1 heading", R.heading)}${jf("sub", "Line 1 sub-line")}</div>` : ""}</div>
  ${room ? `<div class="card rpart2"><h3>Room points</h3><div class="hint">Untick to leave a point out. White = worked out for this job; yellow = your spec (saved).</div>
    ${R.points.map(([k, lab, txt, soff]) => `<div class="pt"><label class="chk"><input type="checkbox" data-pon="${k}" ${P.off[k] ? "" : "checked"}>${esc(lab)}</label>
      <textarea rows="2" data-auto="${k}">${esc(txt)}</textarea><textarea class="y" rows="2" data-spec="${k}" placeholder="spec (saved)"${soff ? " disabled" : ""}>${esc(cfg.spec[k] || "")}</textarea>${soff ? `<div class="hint">Spec not used for this job (${k === "doors" ? "no EPS panel door" : "the windows are supplied"}).</div>` : ""}</div>`).join("")}</div>` : ""}
  <div class="card"><h3>Extra priced lines (this job)</h3><div class="hint">Blank sqft = lump sum.</div>
    ${P.extra.map((x, i) => `<div class="oc xl"><div class="h">Line ${i + 1}<span class="hb">${moveBtns("xmv", i, P.extra.length)}<button class="x" data-xdel="${i}">✕</button></span></div><div class="mini"><label>Description</label><input data-x="${i}" data-j="0" value="${esc(x[0])}"></div>
      <div class="row2" style="margin-top:4px"><div class="mini"><label>Sqft</label><input data-x="${i}" data-j="1" inputmode="decimal" value="${esc(x[1])}"></div>
      <div class="mini"><label>Rate</label><input data-x="${i}" data-j="2" inputmode="decimal" value="${esc(x[2])}"></div></div></div>`).join("")}
    <button class="btn alt sm" id="addX">+ Add line</button></div>
  ${termsCard()}
  <div class="card"><h3>Terms for all types (saved)</h3>${ct("validity", "Validity")}${ct("completion", "Completion time")}
    ${ct("exclusions", "Exclusions")}${ct("tax", "Tax / GST")}${ct("bank", "Bank details")}</div>
  <div class="card"><h3>Prepared by and company (saved)</h3>${cf("prep_name", "Name")}${cf("prep_desig", "Designation")}${cf("prep_mob", "Mobile", "tel")}
    ${cf("phone", "Company phone", "tel")}${cf("email", "Company email", "email")}</div>
  </div>
  <div class="btns"><button class="btn" id="viewPdf">Preview</button><button class="btn alt" id="savePdf">Save PDF</button><button class="btn alt" id="sharePdf">${DESK ? "Open (view / print)" : "Share (WhatsApp…)"}</button></div>`;
  const onQ = () => {
    $("#qpart").style.display = P.quote ? "" : "none";
    const r = room && P.room_line !== false && !mat;
    if ($("#rpart")) $("#rpart").style.display = r ? "" : "none";
    el.querySelectorAll(".rpart2").forEach(x => x.style.display = r ? "" : "none");
  };
  termsWire(el);
  if ($("#p-room")) $("#p-room").onchange = e => { P.room_line = e.target.checked; onQ(); persistSoon(); };
  $("#addX").onclick = () => { P.extra.push(["", "", ""]); persistSoon(); const y = $("#tab-pdf").scrollTop; drawPdf(); $("#tab-pdf").scrollTop = y; };
  $("#p-quote").onchange = e => { P.quote = e.target.checked; onQ(); persistSoon(); };
  $("#p-materials").onchange = e => { P.materials = e.target.checked; persistSoon(); };
  $("#p-drawings").onchange = e => { P.drawings = e.target.checked; persistSoon(); };
  if ($("#p-rate")) $("#p-rate").oninput = e => { P.rate = e.target.value; est(); persistSoon(); };
  el.querySelectorAll("[data-p]").forEach(i => i.oninput = () => { P[i.dataset.p] = i.value; persistSoon(); });
  el.querySelectorAll("[data-cfg]").forEach(i => i.oninput = () => { cfg[i.dataset.cfg] = i.value; persistSoon(); });
  el.querySelectorAll("[data-spec]").forEach(i => i.oninput = () => { cfg.spec[i.dataset.spec] = i.value; persistSoon(); });
  el.querySelectorAll("[data-pon]").forEach(i => i.onchange = () => { P.off[i.dataset.pon] = !i.checked; persistSoon(); });
  el.querySelectorAll("[data-x]").forEach(i => i.oninput = () => { P.extra[+i.dataset.x][+i.dataset.j] = i.value; persistSoon(); });
  const xRedraw = () => { persistSoon(); const y = $("#tab-pdf").scrollTop; drawPdf(); $("#tab-pdf").scrollTop = y; };
  el.querySelectorAll("[data-xmv]").forEach(b => b.onclick = () => {
    const [i, d] = b.dataset.xmv.split(",").map(Number), j = i + d;
    if (j < 0 || j >= P.extra.length) return;
    [P.extra[i], P.extra[j]] = [P.extra[j], P.extra[i]]; xRedraw();
  });
  el.querySelectorAll("[data-xdel]").forEach(b => b.onclick = () => { P.extra.splice(+b.dataset.xdel, 1); xRedraw(); });
  $("#viewPdf").onclick = () => makePdf("view");
  $("#savePdf").onclick = () => makePdf(false);
  $("#sharePdf").onclick = () => makePdf(true);
  onQ(); est();
}
function est() {
  if (!R || !R.ok || !C || !C.quote) return;
  const r = parseFloat((S.pdf.rate || "").replace(/,/g, "")) || C.quote.rate_num;
  const e = $("#p-est"); if (e) e.textContent = r ? Math.round(C.quote.area_num * r).toLocaleString("en-US") : "";
}
function makePdf(share) {             // share: true = share / open, false = save, "view" = preview on screen first
  const P = S.pdf, cfg = store.quote_cfg, room = !!(R && R.ok);
  const pts = room ? R.points.map(([k, lab, , soff]) => [k, lab, !P.off[k], $(`[data-auto="${k}"]`).value, soff ? "" : cfg.spec[k] || ""]) : [];
  const name = (P.to.trim() ? P.to.trim().replace(/[\\/:*?"<>|]/g, "") + " - " : "") + (room ? R.name : "Quotation") + ".pdf";
  const build = () => {
    let b64;
    try {
      b64 = API.make_pdf(JSON.stringify({ quote: P.quote, materials: room && P.materials, drawings: room && P.drawings, room_line: room && P.room_line !== false,
        rate: P.rate.trim() || (room ? String(C.quote.rate_num) : ""),
        to: P.to, att: P.att, project: P.project, date: P.date, heading: P.heading.trim() || (room ? R.heading : ""), sub: P.sub,
        points: pts, extra: P.extra, cfg, qtype: S.job.qtype || "both", terms_off: S.job.terms_off || [], terms_add: S.job.terms_add || [] }));
    } catch (e) {
      const m = String(e).trim().split("\n").pop().replace(/^ValueError: /, "");
      toast(m, 4000); return null;
    }
    persist();
    return b64;
  };
  if (share === "view") {
    toast("Making the preview…", 1200);
    setTimeout(() => { const b64 = build(); if (b64) previewPdf(name, b64); }, 30);
    return;
  }
  sendFile(name, "application/pdf", build, share);
}

/* ---------- PDF preview on screen (pdf.js, loaded the first time it is needed) ---------- */
let pdfjsReady = null;
function loadPdfjs() {
  if (!pdfjsReady) pdfjsReady = new Promise((ok, bad) => {
    const sc = document.createElement("script"); sc.src = "pdfjs/pdf.min.js";
    sc.onload = () => { pdfjsLib.GlobalWorkerOptions.workerSrc = "pdfjs/pdf.worker.min.js"; ok(pdfjsLib); };
    sc.onerror = () => { pdfjsReady = null; bad(new Error("The preview viewer did not load.")); };
    document.head.appendChild(sc);
  });
  return pdfjsReady;
}
function closePreview() { const v = $("#pview"); if (v) v.remove(); }
async function previewPdf(name, b64) {
  closePreview();
  const v = document.createElement("div"); v.id = "pview";
  v.innerHTML = `<div class="pvbar"><b>Preview</b><span id="pvInfo"></span><button class="x" id="pvX" title="Close">✕</button></div>
    <div class="pvpages" id="pvPages"><div class="hint">Opening…</div></div>
    <div class="btns pvbtns"><button class="btn" id="pvSave">${DESK ? "Save PDF…" : "Save PDF"}</button><button class="btn alt" id="pvShare">${DESK ? "Print" : "Share"}</button><button class="btn alt" id="pvClose">Close</button></div>`;
  document.body.appendChild(v);
  $("#pvX").onclick = $("#pvClose").onclick = closePreview;
  $("#pvSave").onclick = () => { closePreview(); sendFile(name, "application/pdf", b64, false); };
  $("#pvShare").onclick = () => { if (DESK) return printPdf(b64); closePreview(); sendFile(name, "application/pdf", b64, true); };
  try {
    const lib = await loadPdfjs();
    const bin = atob(b64), u = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
    const doc = await lib.getDocument({ data: u, isEvalSupported: false }).promise;
    const box = $("#pvPages"); if (!box) return;
    box.innerHTML = ""; $("#pvInfo").textContent = ` ${doc.numPages} page${doc.numPages > 1 ? "s" : ""}`;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    for (let n = 1; n <= doc.numPages; n++) {
      if (!$("#pview")) return;                   // closed while drawing
      const pg = await doc.getPage(n), w = Math.min(box.clientWidth - 16, 900);
      const vp0 = pg.getViewport({ scale: 1 }), vp = pg.getViewport({ scale: w / vp0.width * dpr });
      const c = document.createElement("canvas"); c.width = vp.width; c.height = vp.height;
      c.style.width = w + "px"; c.style.height = (vp.height / dpr) + "px";
      box.appendChild(c);
      await pg.render({ canvasContext: c.getContext("2d"), viewport: vp }).promise;
    }
  } catch (e) {
    const box = $("#pvPages"); if (box) box.innerHTML = `<div class="hint red">Could not show the preview (${esc(String(e.message || e))}). Save or share still work.</div>`;
  }
}
function printPdf(b64) {                    // laptop: print straight from the preview
  const f = document.createElement("iframe"); f.style.cssText = "position:fixed;width:0;height:0;border:0";
  f.src = URL.createObjectURL(b64blob(b64, "application/pdf"));
  f.onload = () => { try { f.contentWindow.print(); } catch (e) { deskFile("Quotation.pdf", "application/pdf", () => b64, true); } };
  document.body.appendChild(f);
}

/* ---------- files: save, share, open ---------- */
function b64blob(b64, mime) {
  const bin = atob(b64), u = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  return new Blob([u], { type: mime });
}
/* b64 may be a function that makes the file (returns null if it could not): the laptop asks where first */
function sendFile(name, mime, b64, share) {
  if (DESK) return deskFile(name, mime, typeof b64 === "function" ? b64 : () => b64, share);
  if (typeof b64 === "function") { b64 = b64(); if (!b64) return; }
  if (A) { share ? A.shareFile(name, mime, b64) : A.saveFile(name, mime, b64); return; }
  const bin = atob(b64), u = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([u], { type: mime })); a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  window.lastFile = { name, b64 };
  toast("Saved " + name);
}
async function deskFile(name, mime, make, open) {
  if (open) {                                   // open it in a new window to look at or print
    const w = window.open("", "_blank");
    const b64 = make();
    if (!b64) { if (w) w.close(); return; }
    const url = URL.createObjectURL(b64blob(b64, mime));
    if (w) w.location.href = url; else location.href = url;
    return;
  }
  const ext = "." + name.split(".").pop();
  let h = null;
  if (window.showSaveFilePicker) {
    try {
      h = await showSaveFilePicker({ suggestedName: name.replace(/[\\/:*?"<>|]/g, "-"), id: "eps-" + ext.slice(1),
        types: [{ description: { ".pdf": "PDF", ".csv": "CSV (Excel)", ".json": "Backup" }[ext] || "File", accept: { [mime]: [ext] } }] });
    } catch (e) { if (e.name === "AbortError") return; h = null; }
  }
  await new Promise(r => setTimeout(r, 30));     // let the window repaint before the work starts
  const b64 = make();
  if (!b64) return;
  const blob = b64blob(b64, mime);
  if (h) {
    try { const w = await h.createWritable(); await w.write(blob); await w.close(); toast("Saved " + h.name); return; }
    catch (e) { toast("Could not save " + h.name + ": " + (e.message || e) + ". Is it open in another program?", 6000); return; }
  }
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  toast("Saved " + name + " (Downloads folder)");
}
window.onSaved = (ok, msg) => toast(ok ? "Saved" + (msg ? ": " + msg : "") : (msg || "Not saved"));
window.onPicked = text => restoreFrom(text);
$("#filePick").onchange = async e => { const f = e.target.files[0]; if (f) restoreFrom(await f.text()); e.target.value = ""; };
function utf8b64(s) { return btoa(unescape(encodeURIComponent(s))); }
function restoreFrom(text) {
  let d;
  try { d = JSON.parse(API.normalise_store(text)); } catch (e) { toast("That file is not a rates or backup file."); return; }
  const nj = d.jobs || []; delete d.jobs;
  const nl = d.inv_log || []; delete d.inv_log;
  ask("Restore", `<p>Replace the rates, misc items, added items and quotation settings with the ones in this file?</p>
    ${nj.length ? `<p>${nj.length} saved job(s) in the file will be added to your list.</p>` : ""}
    ${nl.length ? `<p>${nl.length} invoice(s) in the file will be added to the invoice log.</p>` : ""}`, "Restore", () => {
    store = d;
    const have = new Set(jobs.map(j => j.name + j.saved));
    for (const j of nj) if (!have.has(j.name + j.saved)) jobs.push(j);
    if (nl.length) {
      const log = invLog(), seen = new Set(log.map(e => e.no + e.at));
      LS.setItem("eps_inv_log", JSON.stringify(log.concat(nl.filter(e => !seen.has(e.no + e.at)))));
    }
    persist(); recost(true); drawPdf(); toast("Restored");
  });
}

/* ---------- menu: jobs, backup ---------- */
$("#menuBtn").onclick = menu;
function menu() {
  sheet(`<div class="phoneonly"><h3 style="margin:0 0 8px">Invoice</h3>
    <div class="btns" style="margin-bottom:12px"><button class="btn" id="openInv">Make an invoice…</button></div></div>
    <div class="phoneonly"><h3 style="margin:0 0 8px">Updates</h3>
    <div class="btns" style="margin-bottom:12px"><button class="btn alt" id="openUpd">Check for updates…</button></div></div>
    <h3 style="margin:0 0 8px">Appearance</h3>
    <div class="btns" style="margin-bottom:4px">${["Auto", "Light", "Dark"].map(t => `<button class="btn ${(SET.theme || "Auto") === t ? "" : "alt"}" data-theme="${t}">${t}</button>`).join("")}</div>
    <div class="hint" style="margin-bottom:12px">Auto follows the ${DESK ? "Windows" : "phone"} dark mode setting. Drawings and PDFs stay white.</div>
    <h3 style="margin:0 0 8px">Jobs</h3>
    <div class="btns" style="margin-bottom:6px"><button class="btn" id="saveJob">Save this job</button><button class="btn alt" id="newJob">New job</button></div>
    <div class="card" id="jobList"><div class="job"><div><b>Sample room</b><small>built in: 12 x 34 ft gable, 2 doors, 2 windows</small></div>
      <button class="btn alt sm" id="openSample">Open</button><span style="width:32px"></span></div>
      ${jobs.length ? jobs.map((j, i) => `<div class="job"><div><b>${esc(j.name)}</b><small>${esc(j.saved)}</small></div>
      <button class="btn alt sm" data-open="${i}">Open</button><button class="x" data-jdel="${i}">✕</button></div>`).join("") : `<div class="hint" style="padding-top:6px">No saved jobs yet.</div>`}</div>
    <h3 style="margin:14px 0 8px">Backup</h3>
    <div class="hint">Backup = rates, kg rate, added items, misc items, quotation settings and saved jobs, in one file.
      Restore also takes the laptop's <b>eps_rates.json</b>.</div>
    <div class="btns"><button class="btn alt" id="bkSave">Save backup</button><button class="btn alt phoneonly" id="bkShare">Share backup</button>
      <button class="btn alt" id="bkRestore">Restore…</button></div>
    <div class="disc">${DISCLAIMER}</div>
    <div class="hint" style="margin-top:14px">AAES ${esc(D.version)} · same calculation as the laptop program, version ${esc(D.version)}.</div>
    <div class="credit">Developed by Huzaifa Ali Abbas</div>`);
  $("#openUpd").onclick = () => updatesView(null);
  document.querySelectorAll("[data-theme]").forEach(b => b.onclick = () => {
    SET.theme = b.dataset.theme; saveSet(); applyTheme();
    document.querySelectorAll("[data-theme]").forEach(x => x.classList.toggle("alt", x !== b));
  });
  $("#openInv").onclick = () => { if (DESK) { closeSheet(); showTab("inv"); } else invoiceSheet(); };
  $("#saveJob").onclick = () => {
    const def = (S.pdf.to.trim() ? S.pdf.to.trim() + " - " : "") + (R.ok ? R.name.replace("EPS room ", "") : "room");
    ask("Save job", `<input id="jobName" style="width:100%" value="${esc(S.name || def)}">`, "Save", () => {
      const name = $("#jobName").value.trim() || def;
      const t = new Date(), rec = { name, saved: t.toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }), room: JSON.parse(JSON.stringify(S)) };
      rec.room.name = name; S.name = name;
      const i = jobs.findIndex(j => j.name === name);
      if (i >= 0) jobs[i] = rec; else jobs.unshift(rec);
      persist(); toast("Job saved");
    });
  };
  $("#newJob").onclick = () => ask("New job", `<p>Start a new, empty job? The sizes, doors, windows and this job's quoted figures
    (rate per sq ft, margin, transport, extra lines, To / Att / Project) are cleared. Your saved rates, misc items and terms stay.</p>
    <p>Save this job first if you need it.</p>`, "New job", () => {
    S = emptyJob(); fixS(); buildRoom(); recalc(); showTab("room"); toast("New job: type the room sizes");
  });
  $("#openSample").onclick = () => ask("Sample room", "<p>Open the sample room? What is on the screen now is replaced. Save this job first if you need it.</p>", "Open", () => {
    S = sample(); fixS(); buildRoom(); recalc(); showTab("room"); toast("Opened the sample room");
  });
  document.querySelectorAll("[data-open]").forEach(b => b.onclick = () => {
    S = JSON.parse(JSON.stringify(jobs[+b.dataset.open].room)); fixS(); buildRoom(); recalc(); closeSheet(); showTab("room"); toast("Opened " + S.name);
  });
  document.querySelectorAll("[data-jdel]").forEach(b => b.onclick = () => {
    const j = jobs[+b.dataset.jdel];
    ask("Delete job", `<p>Delete <b>${esc(j.name)}</b>?</p>`, "Delete", () => { jobs.splice(jobs.indexOf(j), 1); persist(); setTimeout(menu, 50); return true; });
  });
  const backup = () => utf8b64(JSON.stringify({ ...store, jobs, inv_log: invLog() }, null, 1));
  const bname = () => { const t = new Date(); return `AAES backup ${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}.json`; };
  $("#bkSave").onclick = () => sendFile(bname(), "application/json", backup(), false);
  $("#bkShare").onclick = () => sendFile(bname(), "application/json", backup(), true);
  $("#bkRestore").onclick = () => { closeSheet(); if (A) A.pickFile(); else $("#filePick").click(); };
}

/* ---------- invoice maker: on its own, not tied to the room ---------- */
let INV = null;                       // invoice being typed (kept until it is saved)
function jobLines(j) {                  // invoice lines from a saved job: its room line and extra priced lines
  const room = JSON.parse(JSON.stringify(j.room)), cur = S;
  S = room; fixS(); const P = S.pdf;
  let R2, C2;
  try {
    R2 = JSON.parse(API.calc(JSON.stringify({ fields: S.fields, doors: S.doors, windows: S.windows, area_mode: store.quote_cfg.area_mode })));
    C2 = R2.ok ? JSON.parse(API.cost(JSON.stringify({ store, job: S.job }))) : null;
  } finally {
    S = cur;
    API.calc(JSON.stringify({ fields: S.fields, doors: S.doors, windows: S.windows, area_mode: store.quote_cfg.area_mode }));
    API.cost(JSON.stringify({ store, job: S.job }));        // the calculator is back on the room on the screen
  }
  if (!R2.ok) { toast(`${j.name}: ${R2.error}`, 4000); return null; }
  const lines = [];
  const mat = room.job && room.job.qtype === "mat";        // material quotation: its items become the invoice lines
  if (mat) for (const x of C2.quote.items || []) if (x.name) lines.push([x.name, x.qty === null ? "" : String(x.qty), x.uom || "", x.rate === null ? "" : String(x.rate)]);
  if (P.room_line !== false && !mat) {
    const rate = String(P.rate || "").trim() || String(C2.quote.rate_num);
    lines.push([String(P.heading || "").trim() || R2.heading, String(Math.round(C2.quote.area_num * 100) / 100), "sq ft", rate]);
  }
  for (const x of P.extra || []) {
    if (!String(x[0] || "").trim() && !String(x[2] || "").trim()) continue;
    const sq = String(x[1] || "").trim();
    lines.push([String(x[0] || "").trim(), sq, sq ? "sq ft" : "", String(x[2] || "").trim()]);
  }
  if (!lines.length) { toast(`${j.name}: no priced lines to add.`, 4000); return null; }
  return { lines, to: P.to, att: P.att, project: P.project };
}
// ---- invoice log: every saved invoice is kept (laptop: data/eps_invoice_log.json); delete what is not needed
function invLog() { try { return JSON.parse(LS.getItem("eps_inv_log") || "[]"); } catch (e) { return []; } }
function invTotal(inv) {
  let tot = 0;
  for (const x of inv.lines || []) {
    const q = String(x[1] || "").trim() ? parseFloat(String(x[1]).replace(/,/g, "")) : 1, r = parseFloat(String(x[3]).replace(/,/g, ""));
    if (isFinite(q) && isFinite(r)) tot += q * r;
  }
  return tot;
}
function logInvoice(inv, no, date) {
  const log = invLog().filter(e => e.no !== no);
  const entry = { ...JSON.parse(JSON.stringify(inv)), no, date, saved: undefined, total: invTotal(inv), at: new Date().toISOString(), by: SYNC.device || "" };
  log.unshift(entry);
  LS.setItem("eps_inv_log", JSON.stringify(log));
  syncQueue({ op: "put", entry });
}
const UOMS = ["sq ft", "rft", "ft", "pcs", "nos", "kg", "ton", "m", "sq m", "set", "lot", "job", "day", "L.S"];
function uomBox(i, v) {                 // fixed units in a list; "Other" lets you type your own (an old typed unit shows as typed)
  v = String(v || "");
  if (v && !UOMS.includes(v)) return `<input data-l="${i}" data-j="2" value="${esc(v)}" placeholder="type unit" data-uomtyped="${i}">`;
  return `<select data-uom="${i}"><option value=""${v ? "" : " selected"}>–</option>${UOMS.map(u => `<option${u === v ? " selected" : ""}>${esc(u)}</option>`).join("")}<option value="__other">Other (type)…</option></select>`;
}
const moveBtns = (attr, i, n) => `<span class="mv"><button class="mvb" data-${attr}="${i},-1" title="Move up" ${i ? "" : "disabled"}>▲</button><button class="mvb" data-${attr}="${i},1" title="Move down" ${i < n - 1 ? "" : "disabled"}>▼</button></span>`;
function invoiceSheet(fromSync) {
  const cfg = store.quote_cfg;
  if (!fromSync && syncOn()) invPull().then(ch => { if (ch && (DESK ? $("#tab-inv").classList.contains("on") : $("#invLog"))) { if (!INV.saved && !INV.lines.some(x => x.some(v => String(v).trim()))) INV.no = ""; invoiceSheet(true); } });
  if (!INV) {
    try { INV = JSON.parse(LS.getItem("eps_inv") || "null"); } catch (e) { INV = null; }
    if (!INV) INV = { to: "", att: "", project: "", ref: "", date: "", paid: "", lines: [["", "", "", ""], ["", "", "", ""], ["", "", "", ""]] };
  }
  INV.no = INV.no || API.invoice_no(JSON.stringify(cfg));
  const t = new Date(), today = `${t.getDate()}-${t.toLocaleString("en-US", { month: "short" })}-${String(t.getFullYear()).slice(2)}`;
  const f = (k, lab, ph = "", mode = "text", wide = false) => `<div class="f${wide ? " wide" : ""}"><label>${lab}</label><input data-inv="${k}" inputmode="${mode}" value="${esc(INV[k])}" placeholder="${esc(ph)}"></div>`;
  const host = DESK ? $("#tab-inv") : null;
  (host ? h => { host.innerHTML = h; } : sheet)(`<h3 style="margin:0 0 4px">Invoice</h3><div class="hint">Made by hand: any lines, not tied to the room. The number counts up by itself; you can change it.</div>
    <div class="card ihead">${f("no", "Invoice No")}${f("date", "Date", today)}${f("to", "Bill to", "", "text", true)}${f("att", "Att", "", "text", true)}${f("project", "Project", "", "text", true)}${f("ref", "Ref / PO (optional)", "", "text", true)}</div>
    <div class="card"><h3>Lines</h3><div class="hint">Blank qty = 1. Blank rate = text only.</div>
    ${INV.lines.map((x, i) => `<div class="oc invl"><div class="h">Line ${i + 1}<span class="hb">${moveBtns("lmv", i, INV.lines.length)}<button class="x" data-ldel="${i}">✕</button></span></div>
      <div class="mini"><label>Description</label><input data-l="${i}" data-j="0" value="${esc(x[0])}"></div>
      <div class="row3" style="margin-top:4px"><div class="mini"><label>Qty</label><input data-l="${i}" data-j="1" inputmode="decimal" value="${esc(x[1])}"></div>
      <div class="mini"><label>UOM</label>${uomBox(i, x[2])}</div>
      <div class="mini"><label>Rate</label><input data-l="${i}" data-j="3" inputmode="decimal" value="${esc(x[3])}"></div></div>
      <div class="hint" style="text-align:right;margin:4px 0 0" id="la${i}"></div></div>`).join("")}
    <div class="btns" style="margin-top:6px"><button class="btn alt sm" id="addL" style="flex:none">+ Add line</button>
      <button class="btn alt sm" id="fromJob" style="flex:none">+ Add from saved job…</button></div></div>
    <div class="ifoot"><div class="card">${f("paid", "Advance / paid (optional)", "", "decimal")}<div class="q big"><span>Total</span><span id="invTot"></span></div><div class="q b" id="invBal"></div></div>
    <div class="card"><h3>Notes (saved)</h3><textarea class="y" rows="3" id="invNotes" placeholder="one per line">${esc(cfg.inv_notes || "")}</textarea>
      <div class="mini" style="margin-top:6px"><label>Bank details (shared with the quotation)</label><textarea class="y" rows="2" id="invBank">${esc(cfg.bank || "")}</textarea></div></div></div>
    <div class="ifoot"><div class="card" id="invPrep"><h3>Prepared by (saved, also on the quotation)</h3><div class="hint">Shown under the signature. Blank name = Ali Abbas.</div>
      ${[["prep_name", "Name", "Ali Abbas"], ["prep_desig", "Designation", ""], ["prep_mob", "Mobile", ""]].map(([k, lab, ph]) =>
        `<div class="f"><label>${lab}</label><input data-cfg="${k}" value="${esc(cfg[k] || "")}" placeholder="${ph}" ${k === "prep_mob" ? 'inputmode="tel"' : ""}></div>`).join("")}</div>
    <div class="card"><h3>Invoice log</h3><div class="hint">Every invoice you save, print or share is kept here. Open one to view, print or change it; delete the ones you do not need.</div><div id="invLog"></div></div></div>
    ${INV.saved ? `<div class="hint blue" id="invSaved">Saved as ${esc(INV.saved)} (in the log). You can still change it and save again (same number), or start a new invoice.</div>` : ""}
    <div class="btns">${DESK ? `<button class="btn red" id="invClose">Start a new invoice</button><button class="btn alt" id="invKeep">Save</button><button class="btn" id="invSave">Save PDF…</button><button class="btn alt" id="invShare">Open (view / print)</button>`
      : `<button class="btn alt" id="invClose">Close</button><button class="btn" id="invSave">Save PDF</button><button class="btn alt" id="invShare">Share</button>`}</div>
    ${DESK ? "" : `<div class="btns"><button class="btn alt sm" id="invKeep">Save (no PDF)</button><button class="btn red sm" id="invNew">Start a new invoice</button></div>`}`);
  const sum = () => {
    let tot = 0;
    INV.lines.forEach((x, i) => {
      const q = x[1].trim() ? parseFloat(x[1].replace(/,/g, "")) : 1, r = parseFloat(String(x[3]).replace(/,/g, ""));
      const a = isFinite(q) && isFinite(r) ? q * r : null; if (a !== null) tot += a;
      const el = $("#la" + i); if (el) el.textContent = a !== null ? "Amount " + Math.round(a).toLocaleString("en-US") : "";
    });
    const paid = parseFloat(String(INV.paid).replace(/,/g, "")) || 0;
    $("#invTot").textContent = Math.round(tot).toLocaleString("en-US");
    $("#invBal").innerHTML = paid ? `<span>Balance due</span><span>${Math.round(tot - paid).toLocaleString("en-US")}</span>` : "";
  };
  const keep = () => LS.setItem("eps_inv", JSON.stringify(INV));
  document.querySelectorAll("#invPrep [data-cfg]").forEach(i => {
    i.oninput = () => { cfg[i.dataset.cfg] = i.value.trim() ? i.value : ""; persistSoon(); };
    i.onchange = () => { if (DESK) drawPdf(); };          // the PDF tab shows the same details
  });
  const showLog = () => {
    const log = invLog(), el = $("#invLog");
    el.innerHTML = log.length ? log.map((e, i) => `<div class="logr"><div><b>${esc(e.no)}</b> · ${esc(e.date || "")}<br><span class="hint">${esc(e.to || "")}${e.project ? " · " + esc(e.project) : ""}</span></div>
      <div class="logt">${Math.round(e.total || 0).toLocaleString("en-US")}</div>
      <button class="btn alt sm" data-logopen="${i}">Open</button><button class="x" data-logdel="${i}" title="Delete from the log">✕</button></div>`).join("")
      : `<div class="hint">No saved invoices yet.</div>`;
    el.querySelectorAll("[data-logopen]").forEach(b => b.onclick = () => {
      const e = invLog()[+b.dataset.logopen]; if (!e) return;
      const open = () => {
        INV = { to: e.to || "", att: e.att || "", project: e.project || "", ref: e.ref || "", date: e.date || "", paid: e.paid || "",
                lines: JSON.parse(JSON.stringify(e.lines || [])), no: e.no, saved: e.no };
        keep(); if (!DESK) closeSheet(); invoiceSheet(); toast(`Opened invoice ${e.no} from the log`);
      };
      if (!INV.saved && INV.lines.some(x => x.some(v => String(v).trim())) )
        ask("Open from the log", "<p>The invoice on the screen has not been saved. Replace it with " + esc(e.no) + "?</p>", "Open", open);
      else open();
    });
    el.querySelectorAll("[data-logdel]").forEach(b => b.onclick = () => {
      const e = invLog()[+b.dataset.logdel]; if (!e) return;
      ask("Delete from the log", `<p>Delete invoice ${esc(e.no)} (${esc(e.to || "")}) from the log? The PDF you saved is not touched.</p>`, "Delete", () => {
        LS.setItem("eps_inv_log", JSON.stringify(invLog().filter(x => x.no !== e.no || x.at !== e.at)));
        syncQueue({ op: "del", no: e.no, at: e.at }); invPush(); showLog();
      });
    });
  };
  showLog();
  document.querySelectorAll("[data-inv]").forEach(i => i.oninput = () => { INV[i.dataset.inv] = i.value; sum(); keep(); });
  document.querySelectorAll("[data-l]").forEach(i => i.oninput = () => { INV.lines[+i.dataset.l][+i.dataset.j] = i.value; sum(); keep(); });
  const box = () => host || $("#sheet .panel");
  const redraw = () => { const y = box().scrollTop; invoiceSheet(); box().scrollTop = y; };
  document.querySelectorAll("[data-ldel]").forEach(b => b.onclick = () => { INV.lines.splice(+b.dataset.ldel, 1); keep(); redraw(); });
  document.querySelectorAll("[data-lmv]").forEach(b => b.onclick = () => {
    const [i, d] = b.dataset.lmv.split(",").map(Number), j = i + d;
    if (j < 0 || j >= INV.lines.length) return;
    [INV.lines[i], INV.lines[j]] = [INV.lines[j], INV.lines[i]]; keep(); redraw();
    const nb = document.querySelector(`[data-lmv="${j},${d}"]`) || document.querySelector(`[data-lmv="${j},${-d}"]`); if (nb) nb.focus();
  });
  document.querySelectorAll("[data-uom]").forEach(sl => sl.onchange = () => {
    const i = +sl.dataset.uom;
    if (sl.value === "__other") {
      const inp = document.createElement("input"); inp.dataset.l = i; inp.dataset.j = 2; inp.placeholder = "type unit"; inp.dataset.uomtyped = i;
      sl.replaceWith(inp); INV.lines[i][2] = ""; keep(); inp.oninput = () => { INV.lines[i][2] = inp.value; keep(); }; inp.onblur = typedBlur(inp); inp.focus();
    } else { INV.lines[i][2] = sl.value; keep(); }
  });
  const typedBlur = inp => () => { if (!inp.value.trim() || UOMS.includes(inp.value.trim())) { INV.lines[+inp.dataset.l][2] = inp.value.trim(); keep(); redraw(); } };
  document.querySelectorAll("[data-uomtyped]").forEach(inp => inp.onblur = typedBlur(inp));
  $("#addL").onclick = () => { INV.lines.push(["", "", "", ""]); keep(); redraw(); };
  $("#fromJob").onclick = () => {
    if (!jobs.length) { toast("No saved jobs yet: save a job from the Jobs menu first.", 4000); return; }
    sheet(`<h3 style="margin:0 0 4px">Add from saved job</h3><div class="hint">Adds the room line (area x rate) and the job's extra priced lines (a Material only job: its items).
      You can change or delete any line afterwards.</div>
      <div class="card">${jobs.map((j, i) => `<div class="job"><div><b>${esc(j.name)}</b><small>${esc(j.saved)}</small></div>
        <button class="btn sm" data-pick="${i}">Add</button></div>`).join("")}</div>
      <div class="btns"><button class="btn alt" id="pickNo">Cancel</button></div>`);
    $("#pickNo").onclick = () => { if (DESK) closeSheet(); else invoiceSheet(); };
    document.querySelectorAll("[data-pick]").forEach(b => b.onclick = () => {
      const r = jobLines(jobs[+b.dataset.pick]);
      if (!r) return;
      INV.lines = INV.lines.filter(x => x.some(v => String(v).trim()));
      INV.lines.push(...r.lines);
      for (const k of ["to", "att", "project"]) if (!String(INV[k] || "").trim() && r[k]) INV[k] = r[k];
      keep();
      if (DESK) closeSheet();
      invoiceSheet();
      toast(`Added ${r.lines.length} line(s) from ${jobs[+b.dataset.pick].name}`);
    });
  };
  $("#invNotes").oninput = e => { cfg.inv_notes = e.target.value; persistSoon(); };
  $("#invBank").oninput = e => { cfg.bank = e.target.value; persistSoon(); };
  const newInv = () => {
    const fresh = () => { INV = null; LS.removeItem("eps_inv"); invoiceSheet(); };
    if (INV.saved) return fresh();
    ask("New invoice", "<p>Clear this invoice and start a new one? It has not been saved, printed or shared, so the new one gets the same number.</p>", "Clear", fresh);
  };
  $("#invClose").onclick = DESK ? newInv : closeSheet;
  if (!DESK) $("#invNew").onclick = newInv;
  // Save, Save PDF, view / print and Share all put the invoice in the log and use its number up; the next invoice
  // continues from it in the same format (AAES-005 -> AAES-006). The invoice stays on the screen until "Start a new invoice".
  const make = () => {
    try { return JSON.parse(API.invoice(JSON.stringify({ ...INV, notes: cfg.inv_notes || "", bank: cfg.bank || "", cfg }))); }
    catch (e) { toast(String(e).trim().split("\n").pop().replace(/^ValueError: /, ""), 4000); return null; }
  };
  const commit = (r, msg) => {
    const nOld = parseInt(cfg.inv_next, 10);   // the counter only moves forward (saving an old number again leaves it)
    if (r.prefix !== undefined && (r.prefix !== cfg.inv_prefix || !(nOld >= parseInt(r.next, 10)))) {
      cfg.inv_prefix = r.prefix; cfg.inv_next = r.next; cfg.inv_width = r.width; cfg.inv_at = new Date().toISOString();
    }
    persist();
    INV.no = r.no; INV.saved = r.no; keep();
    const t_ = new Date();
    logInvoice(INV, r.no, String(INV.date || "").trim() || `${t_.getDate()}-${t_.toLocaleString("en-US", { month: "short" })}-${String(t_.getFullYear()).slice(2)}`);
    if (DESK) { const y = box().scrollTop; invoiceSheet(); box().scrollTop = y; if (msg) toast(msg, 4000); }
    else { closeSheet(); toast(msg || `Saved invoice ${r.no}. It stays open until you start a new one.`, 4000); }
    invPush();
  };
  // a number already in the log (and not the invoice that was opened from it): warn, but allow overwriting it
  const guard = fn => {
    const no = String(INV.no || "").trim() || API.invoice_no(JSON.stringify(cfg));
    const old = INV.saved === no ? null : invLog().find(e => e.no === no);
    if (!old) return fn();
    ask("Invoice number already used", `<p><b>${esc(no)}</b> was already used: ${esc(old.to || "")} · ${esc(old.date || "")} ·
      ${Math.round(old.total || 0).toLocaleString("en-US")}${old.by ? " · " + esc(old.by) : ""}.</p><p>Overwrite it with this invoice
      (for example a new version of the same invoice)? The old one is replaced in the log.</p>`, "Overwrite", () => { fn(); });
  };
  const go = share => {
    sendFile(`Invoice ${String(INV.no || "").trim() || API.invoice_no(JSON.stringify(cfg))}`.replace(/[\\/:*?"<>|]/g, "-") + ".pdf", "application/pdf", () => {
      const r = make(); if (!r) return null;
      commit(r); return r.pdf;
    }, share);
  };
  $("#invSave").onclick = () => guard(() => go(false));
  $("#invShare").onclick = () => guard(() => go(true));
  $("#invKeep").onclick = () => guard(() => { const r = make(); if (r) commit(r, `Saved invoice ${r.no} in the log (no PDF made).`); });
  sum();
}

document.addEventListener("visibilitychange", () => { if (document.hidden && API) persist(); });
/* ---------- Drawings tab: one page at a time; swipe or buttons; pinch, + - to zoom ---------- */
let dPage = 0, dZoom = 1, dCache = {};
let NPAGES = 6;
function drawPage() {
  const pic = $("#dpic");
  if (!R || !R.ok) { $("#dTitle").textContent = "Drawings"; pic.innerHTML = `<div class="err" style="margin:10px">${esc(R ? R.error : "")}</div>`; return; }
  if (!dCache[dPage]) dCache[dPage] = JSON.parse(API.drawing(dPage));
  const [name, svg] = dCache[dPage];
  $("#dTitle").innerHTML = `${esc(name)}<small>${dPage + 1} of ${NPAGES}</small>`;
  pic.innerHTML = svg;
  setZoom(1);
  $("#dview").scrollTo(0, 0);
}
function turn(k) { dPage = (dPage + k + NPAGES) % NPAGES; drawPage(); }
function setZoom(z, mx, my) {                    // keep the point under (mx, my) of the view in place
  const v = $("#dview"), old = dZoom;
  dZoom = Math.min(6, Math.max(1, z));
  if (mx === undefined) { mx = v.clientWidth / 2; my = v.clientHeight / 2; }
  const px = (v.scrollLeft + mx) / old, py = (v.scrollTop + my) / old;
  $("#dpic").style.width = (dZoom * 100) + "%";
  if (DESK) $("#dpic").style.height = (dZoom * 100) + "%";     // the laptop: the whole drawing fits the window
  v.scrollLeft = px * dZoom - mx; v.scrollTop = py * dZoom - my;
}
$("#dPrev").onclick = () => turn(-1);
$("#dNext").onclick = () => turn(1);
$("#dIn").onclick = () => setZoom(dZoom * 1.5);
$("#dOut").onclick = () => setZoom(dZoom / 1.5);
(() => {
  const v = $("#dview");
  let pinch = null, swipe = null, lastTap = 0;
  const dist = t => Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY);
  v.addEventListener("touchstart", e => {
    if (e.touches.length === 2) {
      const r = v.getBoundingClientRect();
      pinch = { d: dist(e.touches), z: dZoom, mx: (e.touches[0].clientX + e.touches[1].clientX) / 2 - r.left,
                my: (e.touches[0].clientY + e.touches[1].clientY) / 2 - r.top };
      swipe = null;
    } else if (e.touches.length === 1) {
      swipe = { x: e.touches[0].clientX, y: e.touches[0].clientY, t: Date.now() };
    }
  }, { passive: true });
  v.addEventListener("touchmove", e => {
    if (pinch && e.touches.length === 2) { e.preventDefault(); setZoom(pinch.z * dist(e.touches) / pinch.d, pinch.mx, pinch.my); }
  }, { passive: false });
  v.addEventListener("touchend", e => {
    if (pinch) { if (e.touches.length === 0) pinch = null; return; }
    if (!swipe) return;
    const t = e.changedTouches[0], dx = t.clientX - swipe.x, dy = t.clientY - swipe.y;
    if (dZoom < 1.05 && Math.abs(dx) > 60 && Math.abs(dx) > 2 * Math.abs(dy) && Date.now() - swipe.t < 700) turn(dx < 0 ? 1 : -1);
    else if (Math.abs(dx) < 10 && Math.abs(dy) < 10) {
      if (Date.now() - lastTap < 320) { setZoom(1); v.scrollTo(0, 0); lastTap = 0; } else lastTap = Date.now();
    }
    swipe = null;
  });
})();

/* ---------- updates: laptop = the update kit (zip, backups, restart); phone = download the APK, Android installs it ---------- */
let UPD = null;                         // last check: {available, latest, current, notes, ...} or {error}
function updatesView(host) {
  const put = host ? h => { host.innerHTML = h; } : sheet;
  const cur = DESK ? D.version_full : D.version_full;
  const res = !UPD ? "" : UPD.error ? `<div class="err">${esc(UPD.error)}</div>`
    : UPD.available ? `<div class="upnew"><b>Version ${esc(UPD.latest)} is available</b> (you have ${esc(cur)}).
        ${UPD.notes ? `<div class="notes" style="margin:8px 0 0;white-space:pre-wrap">${esc(UPD.notes)}</div>` : ""}
        <div class="btns"><button class="btn" id="updGo">${DESK ? "Install now" : "Download and install"}</button></div>
        <div class="hint" style="margin-top:6px">${DESK ? "Your rates, jobs and invoices are not touched. The program restarts by itself; the old version is kept as a backup below."
          : "Android then asks: Do you want to update this app? Tap Install. Your rates and jobs stay. The first time, Android may ask you to allow installs from AAES."}</div></div>`
    : `<div class="upok">You have the newest version (${esc(cur)}).</div>`;
  put(`<h3 style="margin:0 0 6px">Updates</h3>
    <div class="card"><div class="q b"><span>This is AAES</span><span>version ${esc(cur)}</span></div>
      <div class="btns"><button class="btn" id="updCheck">Check for updates</button></div>
      <div id="updMsg" class="hint" style="margin-top:6px"></div>${res}
      <label class="chk"><input type="checkbox" id="updAuto" ${SET.check_on_start ? "checked" : ""}>Check for updates when AAES opens</label></div>
    ${DESK ? `<div class="card"><h3>Update from a file</h3><div class="hint">For an update zip you were sent (no internet needed).</div>
      <div class="btns"><button class="btn alt" id="updFile" style="flex:none">Update from a file…</button></div>
      <input type="file" id="updPick" accept=".zip,application/zip" class="hide"></div>
    <div class="card"><h3>Backups (the program before each update)</h3><div id="updBk" class="hint">…</div></div>` : ""}
    ${syncCard()}
    <div class="card"><h3>Update link</h3><div class="hint">Where new versions are published (GitHub). Change it only if told to.</div>
      <input id="updUrl" style="width:100%" value="${esc(SET.update_url)}">
      <div class="btns"><button class="btn alt sm" id="updReset" style="flex:none">Back to the normal link</button></div></div>
    ${host ? "" : `<div class="btns"><button class="btn alt" id="updClose">Close</button></div>`}`);
  $("#updCheck").onclick = () => checkUpdate(false, host);
  syncCardWire(host);
  $("#updAuto").onchange = e => { SET.check_on_start = e.target.checked; saveSet(); };
  $("#updUrl").onchange = e => { SET.update_url = e.target.value.trim() || UPDATE_URL; saveSet(); };
  $("#updReset").onclick = () => { SET.update_url = UPDATE_URL; saveSet(); updatesView(host); };
  if (!host) $("#updClose").onclick = closeSheet;
  if ($("#updGo")) $("#updGo").onclick = () => installUpdate(host);
  if (DESK) {
    $("#updFile").onclick = () => $("#updPick").click();
    $("#updPick").onchange = e => {
      const f = e.target.files[0]; if (!f) return;
      ask("Update from a file", `<p>Install <b>${esc(f.name)}</b>? The program restarts by itself; your files are not touched.</p>`, "Install", () => {
        const r = new FileReader();                    // a data: URL, as the kit says (no String.fromCharCode on big files)
        r.onload = () => updPost("file", { b64: r.result }, host);
        r.readAsDataURL(f);
      });
    };
    fetch("/api/update/backups", { method: "POST", body: "{}" }).then(r => r.json()).then(r => {
      const el = $("#updBk"); if (!el) return;
      el.innerHTML = !r.ok ? esc(r.error) : !r.backups.length ? "No backups yet: one is made before every update." :
        r.backups.map(n => `<div class="job"><div><b>${esc(n.replace(/^v/, "Version ").replace(/_(\d{4})(\d\d)(\d\d)_(\d\d)(\d\d)\d\d$/, ", saved $3-$2-$1 $4:$5"))}</b></div>
          <button class="btn alt sm" data-rb="${esc(n)}">Restore</button></div>`).join("");
      el.querySelectorAll("[data-rb]").forEach(b => b.onclick = () => ask("Restore",
        `<p>Go back to <b>${esc(b.dataset.rb)}</b>? The program restarts by itself; your files are not touched.</p>`, "Restore",
        () => updPost("rollback", { name: b.dataset.rb }, host)));
    }).catch(() => {});
  }
}
function updMsg(t) { const m = $("#updMsg"); if (m) m.textContent = t; }
function updBadge() {
  const b = $("#updBtn");
  b.classList.toggle("hide", !(UPD && UPD.available));
  if (UPD && UPD.available) b.textContent = "Update " + UPD.latest + " available";
}
function plainError(e) {
  e = String(e || "");
  if (/\b404\b/.test(e)) return "Nothing is published at the update link yet. If a new version was just released, try again in a few minutes.";
  if (/getaddrinfo|Name or service|resolve|timed out|timeout|Network is unreachable|No address|UnknownHost|connect/i.test(e))
    return "No internet connection, or GitHub could not be reached. Try again later.";
  return e;
}
function checkUpdate(quiet, host) {
  updMsg("Checking…");
  const done = r => {
    if (r.error) r.error = plainError(r.error);
    UPD = r; updBadge();
    if (quiet) return;
    const open = DESK ? $("#tab-upd").classList.contains("on") : !$("#sheet").classList.contains("hide") && $("#updCheck");
    if (open) updatesView(DESK ? $("#tab-upd") : null);
  };
  if (DESK) {
    fetch("/api/update/check", { method: "POST", body: JSON.stringify({ url: SET.update_url }) }).then(r => r.json())
      .then(r => done(r.ok ? r : { error: r.error })).catch(e => done({ error: "AAES could not be reached." }));
  } else if (A && A.checkUpdate) {
    window.onUpdateInfo = txt => {
      let j; try { j = JSON.parse(txt); } catch (e) { j = { error: "The update information could not be read." }; }
      if (j.error) return done({ error: j.error });
      const latest = j.apk_version || j.version;
      if (!j.apk) return done({ error: "This release has no phone app (APK) yet." });
      done({ available: newer(latest, D.version_full), latest, current: D.version_full, notes: j.notes || "", apk: j.apk, apk_sha256: j.apk_sha256 || "" });
    };
    A.checkUpdate(SET.update_url);
  } else done({ error: "This copy of AAES cannot update itself." });
}
function updPost(action, body, host) {
  updMsg(action === "rollback" ? "Restoring…" : "Downloading and installing… please wait.");
  const old = D.version_full;
  fetch("/api/update/" + action, { method: "POST", body: JSON.stringify(body) }).then(r => r.json()).then(r => {
    if (!r.ok) { UPD = { error: r.error }; updatesView(host); toast(r.error, 6000); return; }
    sheet(`<h3 style="margin:0 0 8px">${action === "rollback" ? "Restoring" : "Updating"} to version ${esc(r.version)}</h3>
      <p>AAES is restarting. This window reloads by itself in a few seconds.</p>${r.note ? `<p class="miss">${esc(r.note)}</p>` : ""}`);
    persist();
    waitRestart(old);
  }).catch(() => toast("AAES could not be reached.", 5000));
}
async function waitRestart(oldVersion) {           // from the kit: wait for the new program, then reload
  await new Promise(r => setTimeout(r, 2500));
  for (let i = 0; i < 80; i++) {
    try { const p = await (await fetch("/api/ping", { cache: "no-store" })).json();
          if (p.version !== oldVersion || p.pid !== START_PID) return location.reload(); } catch (e) { /* still restarting */ }
    await new Promise(r => setTimeout(r, 1000));
  }
  location.reload();
}
function installUpdate(host) {
  if (DESK) return ask("Install update", `<p>Install version <b>${esc(UPD.latest)}</b> now? AAES restarts by itself.
    Your rates, jobs and invoices are not touched.</p>`, "Install", () => updPost("install", {}, host));
  persist();
  window.onUpdateProgress = t => updMsg(t);
  window.onUpdateDone = (ok, t) => { updMsg(t); if (!ok) toast(t, 6000); };
  updMsg("Downloading…");
  A.installUpdate(UPD.apk, UPD.apk_sha256);
}

/* ---------- laptop only: undo / redo, arrow keys in the boxes, keys for the drawings ---------- */
let hist = [], histI = -1, histOff = false, histMerge = false;   // histMerge: tidy formatting joins the last undo step
function snap() { return JSON.stringify([S.fields, S.doors, S.windows]); }
function record() {
  if (histOff) return;
  const s = snap();
  if (histI >= 0 && hist[histI] === s) return;
  if (histMerge && histI > 0) { histMerge = false; hist.splice(histI + 1); hist[histI] = s; undoState(); return; }
  histMerge = false;
  hist.splice(histI + 1); hist.push(s);
  if (hist.length > 200) hist.shift();
  histI = hist.length - 1;
  undoState();
}
function undoState() {
  const u = $("#hUndo"), r = $("#hRedo"), pu = $("#pUndo");
  if (u) u.disabled = histI <= 0; if (r) r.disabled = histI >= hist.length - 1; if (pu) pu.disabled = histI <= 0;
}
function stepHist(k) {
  if (calcT) { clearTimeout(calcT); calcT = null; recalc(); }      // settle typing in progress first
  const i = histI + k;
  if (i < 0 || i >= hist.length) return;
  histI = i;
  const [f, d, w] = JSON.parse(hist[i]), act = document.activeElement, key = act && act.id;
  S.fields = f; S.doors = d; S.windows = w;
  histOff = true; buildRoom(); recalc(); histOff = false;
  undoState(); showTab("room");
  if (key && $("#" + key)) $("#" + key).focus();
}
const NUDGE = { joint: "num",  span: "len", length: "len", eave: "len", ridge: "len", overhang: "len", roof_len: "len", bays: "len", parts: "len",
  thick: "num", thick_p: "num", thick_r: "num", col_mm: "num", purlin_mm: "num", brace_mm: "num", spare: "int" };
function nudgeKey(e) {
  const el = e.target;
  if (!DESK || (e.key !== "ArrowUp" && e.key !== "ArrowDown") || el.tagName !== "INPUT" || e.altKey || e.shiftKey) return;
  let mode = null, blank = "";
  if (el.dataset.k && NUDGE[el.dataset.k]) {
    mode = NUDGE[el.dataset.k];
    if (el.id === "f-" + el.dataset.k && R && R.ok) {
      blank = { ridge: R.auto.ridge, overhang: R.auto.overhang, roof_len: R.auto.roof_len, thick_p: S.fields.thick || "2", thick_r: S.fields.thick || "2", thick: "2" }[el.dataset.k] || "";
    }
  } else if (el.dataset.o) mode = "len";
  if (!mode) return;
  e.preventDefault();
  let r;
  try { r = JSON.parse(API.nudge(JSON.stringify({ s: el.value, pos: el.selectionStart ?? el.value.length, mode,
                                                 up: e.key === "ArrowUp", fine: e.ctrlKey, blank: String(blank || "") }))); }
  catch (err) { return; }
  if (r.s === el.value) return;
  el.value = r.s; el.setSelectionRange(r.pos, r.pos);
  el.dispatchEvent(new Event("input"));
}
$("#updBtn").onclick = () => DESK ? showTab("upd") : updatesView(null);
$("#pUndo").onclick = () => { if (histI > 0) { stepHist(-1); toast("Undone", 1200); } };
if (DESK) {
  $("#hUndo").onclick = () => stepHist(-1);
  $("#hRedo").onclick = () => stepHist(1);
  $("#hClear").onclick = clearAll;
  $("#tab-room").addEventListener("keydown", nudgeKey);
  $("#dhint").textContent = "Keys \u2190 \u2192 for the next drawing. Ctrl + mouse wheel or + \u2212 to zoom, double-click to fit. " +
    "Hold the left mouse button to drag the drawing.";
  document.addEventListener("keydown", e => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName);
    if (e.key === "Escape" && !$("#sheet").classList.contains("hide")) { closeSheet(); return; }
    if ((e.ctrlKey || e.metaKey) && !e.altKey && $("#tab-room").classList.contains("on") && $("#sheet").classList.contains("hide")) {
      const k = e.key.toLowerCase();
      if (k === "z" && !e.shiftKey) { e.preventDefault(); stepHist(-1); return; }
      if (k === "y" || (k === "z" && e.shiftKey)) { e.preventDefault(); stepHist(1); return; }
    }
    if (!typing && document.body.classList.contains("drawing")) {
      if (e.key === "ArrowLeft" || e.key === "PageUp") { e.preventDefault(); turn(-1); }
      else if (e.key === "ArrowRight" || e.key === "PageDown") { e.preventDefault(); turn(1); }
      else if (e.key === "+" || e.key === "=") setZoom(dZoom * 1.25);
      else if (e.key === "-") setZoom(dZoom / 1.25);
      else if (e.key === "0" || e.key === "Home") setZoom(1);
    }
  });
  const v = $("#dview");
  v.addEventListener("wheel", e => {
    if (!e.ctrlKey) return;
    e.preventDefault();
    const r = v.getBoundingClientRect();
    setZoom(dZoom * (e.deltaY < 0 ? 1.15 : 1 / 1.15), e.clientX - r.left, e.clientY - r.top);
  }, { passive: false });
  v.addEventListener("dblclick", () => { setZoom(1); v.scrollTo(0, 0); });
  let drag = null;
  v.addEventListener("mousedown", e => { if (e.button === 0) { drag = { x: e.clientX, y: e.clientY, l: v.scrollLeft, t: v.scrollTop }; v.classList.add("grab"); e.preventDefault(); } });
  addEventListener("mousemove", e => { if (drag) { v.scrollLeft = drag.l - (e.clientX - drag.x); v.scrollTop = drag.t - (e.clientY - drag.y); } });
  addEventListener("mouseup", () => { drag = null; v.classList.remove("grab"); });
}

window.onBack = () => {                  // phone back button: close a sheet first, then leave the app
  if ($("#pview")) { closePreview(); return true; }
  if (!$("#sheet").classList.contains("hide")) { closeSheet(); return true; }
  if (window.API) persist();
  return false;
};

start();

/* phone numbers (company phone, prepared-by mobile) tidy to 0321 1234567 when you leave the box */
document.addEventListener("focusout", e => {
  const i = e.target, k = i && i.dataset && i.dataset.cfg;
  if (!API || (k !== "phone" && k !== "prep_mob") || !i.value.trim()) return;
  const v = API.fmt_phone(i.value);
  if (v !== i.value) { i.value = v; store.quote_cfg[k] = v; persistSoon(); }
});

/* ---------- v24.0.8: small sums in number boxes (12.5*4+3, (10+2)/2, 10'6 + 2'3) and a tidy format when you leave a box ----------
   Lengths 9'-3", inches 3", tube walls 1.5 mm, money and quantities 125,000. A box that cannot be read is left as typed. */
const BOX_KIND = { span: "ft", length: "ft", eave: "ft", ridge: "ft", overhang: "ft", roof_len: "ft", bays: "ftlist", parts: "ftlist", dw_walls: "ftlist", dw_h: "ft",
  thick: "in", thick_p: "in", thick_r: "in", joint: "in", purlin_ch: "in", col_mm: "mm", purlin_mm: "mm", brace_mm: "mm", truss_mm: "mm", spare: "int" };
function boxKind(el) {
  if (!el || el.tagName !== "INPUT" || el.type === "password" || el.type === "checkbox") return null;
  const d = el.dataset;
  if (d.k) return BOX_KIND[d.k] || null;
  if (d.o === "doors") return [0, 1, 4].includes(+d.j) ? "ft" : null;
  if (d.o === "windows") return [0, 1, 3, 4].includes(+d.j) ? "ft" : null;
  if (el.id === "margin") return "plain";
  if (el.getAttribute("inputmode") === "decimal") return "money";        // rates, kg rate, qty, sq ft, amounts
  return null;
}
function calcExpr(txt, kind) {             // -> number, or null when it cannot be read
  let t = String(txt).replace(/[′’]/g, "'").replace(/[″”]/g, '"').replace(/[×]/g, "*").replace(/[÷]/g, "/").trim();
  if (kind === "money" || kind === "plain" || kind === "int") t = t.replace(/,/g, "");
  if (!t) return null;
  let i = 0;
  const sp = () => { while (t[i] === " ") i++; };
  const numTok = () => { const m = /^\d+(?:\.\d+)?|^\.\d+/.exec(t.slice(i)); if (!m) return null; i += m[0].length; return parseFloat(m[0]); };
  const operand = () => {                  // a number; in feet boxes also 10' / 10'6 / 10'-6" / 6"
    sp(); const a = numTok(); if (a === null) return null;
    if (kind === "ft") {
      const r = t.slice(i);
      let m = /^\s*(?:'|ft\b)/i.exec(r);
      if (m) {
        i += m[0].length;
        const m2 = /^-?\s*(\d+(?:\.\d+)?)\s*(?:"|in\b)?/i.exec(t.slice(i));
        if (m2 && (t[i] !== "-" || /^-\d/.test(t.slice(i)))) { i += m2[0].length; return a + parseFloat(m2[1]) / 12; }
        return a;
      }
      m = /^\s*(?:"|in\b)/i.exec(r); if (m) { i += m[0].length; return a / 12; }
    } else if (kind === "in") { const m = /^\s*(?:"|in\b)/i.exec(t.slice(i)); if (m) i += m[0].length; }
    else if (kind === "mm") { const m = /^\s*mm\b/i.exec(t.slice(i)); if (m) i += m[0].length; }
    return a;
  };
  const factor = () => {
    sp();
    if (t[i] === "-") { i++; const v = factor(); return v === null ? null : -v; }
    if (t[i] === "+") { i++; return factor(); }
    if (t[i] === "(") { i++; const v = expr(); sp(); if (v === null || t[i] !== ")") return null; i++; return v; }
    return operand();
  };
  const term = () => {
    let v = factor(); if (v === null) return null;
    for (;;) { sp(); const c = t[i];
      if (c === "*" || c === "x" || c === "X") { i++; const w = factor(); if (w === null) return null; v *= w; }
      else if (c === "/") { i++; const w = factor(); if (w === null || w === 0) return null; v /= w; }
      else return v; }
  };
  const expr = () => {
    let v = term(); if (v === null) return null;
    for (;;) { sp(); const c = t[i];
      if (c === "+") { i++; const w = term(); if (w === null) return null; v += w; }
      else if (c === "-") { i++; const w = term(); if (w === null) return null; v -= w; }
      else return v; }
  };
  const v = expr(); sp();
  return i === t.length && v !== null && isFinite(v) ? v : null;
}
function ftText(ft) {                      // as the drawings: 20', 9'-3", 0'-6", to 1/8 in
  if (ft < 0) return null;
  const inches = Math.round(ft * 96) / 8, f = Math.floor(inches / 12 + 1e-9), i = +(inches - f * 12).toFixed(3);
  return i ? `${f}'-${i}"` : `${f}'`;
}
function tidyBox(txt, kind) {             // -> the tidy text, or null to leave it alone
  if (!String(txt).trim()) return null;
  if (kind === "ftlist") {
    const parts = String(txt).split(/[,;]/).map(x => x.trim()).filter(Boolean).map(x => { const v = calcExpr(x, "ft"); return v === null ? null : ftText(v); });
    return parts.includes(null) ? null : parts.join(", ");
  }
  const v = calcExpr(txt, kind); if (v === null) return null;
  const r2 = x => String(+x.toFixed(2));
  if (kind === "ft") return ftText(v);
  if (kind === "in") return v > 0 ? `${+v.toFixed(3)}"` : null;
  if (kind === "mm") return v > 0 ? `${+v.toFixed(2)} mm` : null;
  if (kind === "int") return v >= 0 ? String(Math.round(v)) : null;
  if (kind === "plain") return r2(v);
  return v.toLocaleString("en-US", { maximumFractionDigits: 2 });       // money / qty / sq ft
}
document.addEventListener("focusout", e => {
  const el = e.target, kind = boxKind(el); if (!kind) return;
  const v = tidyBox(el.value, kind);
  if (PEND.calc || PEND.cost) flushPend();                       // phone: the typed value first (its own undo step)
  if (v !== null && v !== el.value) { if (calcT) { clearTimeout(calcT); calcT = null; recalc(); }   // typed value is its own undo step first
    el.value = v; histMerge = !!el.closest("#tab-room"); el.dispatchEvent(new Event("input", { bubbles: true })); }
}, true);

/* ---------- phone (24.2.0): bar above the keyboard: ▼ ▲ (one step), + − × ÷ ( ) for small sums, ' " for feet, ✓ = done ---------- */
const STEP_MODE = { ft: "len", ftlist: "len", in: "num", mm: "num", int: "int", money: "num", plain: "num" };
let KB_EL = null;
function kbarInit() {
  if (DESK) return;
  document.body.insertAdjacentHTML("beforeend", `<div id="kbar" class="hide">
    <button data-kb="dn" aria-label="One less">&#9660;</button><button data-kb="up" aria-label="One more">&#9650;</button>
    <span class="kgap"></span>${["+", "−", "×", "÷", "(", ")"].map(c => `<button data-ks="${c}">${c}</button>`).join("")}
    <button data-ks="'" class="kft">'</button><button data-ks='"' class="kft">"</button>
    <button data-kb="ok" class="kok" aria-label="Done">&#10003;</button></div>`);
  const bar = $("#kbar");
  bar.addEventListener("pointerdown", e => e.preventDefault());     // keep the box (and the keyboard) open
  bar.addEventListener("mousedown", e => e.preventDefault());
  bar.addEventListener("click", e => {
    const b = e.target.closest("button"), el = KB_EL; if (!b || !el) return;
    if (b.dataset.ks) {
      const ch = { "−": "-" }[b.dataset.ks] || b.dataset.ks, a = el.selectionStart ?? el.value.length, z = el.selectionEnd ?? a;
      el.setRangeText(ch, a, z, "end"); el.dispatchEvent(new Event("input", { bubbles: true }));
    } else if (b.dataset.kb === "ok") el.blur();
    else stepBox(el, b.dataset.kb === "up");
  });
  document.addEventListener("focusin", e => {
    const k = boxKind(e.target);
    KB_EL = k ? e.target : null;
    bar.classList.toggle("ft", k === "ft" || k === "ftlist");
    placeBar(); setTimeout(placeBar, 350);                  // again once the keyboard has opened
  });
  document.addEventListener("focusout", () => setTimeout(() => { if (!boxKind(document.activeElement)) { KB_EL = null; placeBar(); } }, 0));
  addEventListener("resize", placeBar);
  document.addEventListener("keydown", e => { if (e.key === "Enter" && KB_EL && e.target === KB_EL) { e.preventDefault(); KB_EL.blur(); } });
  if (window.visualViewport) { visualViewport.addEventListener("resize", placeBar); visualViewport.addEventListener("scroll", placeBar); }
}
function kbOpen() {                                    // the on-screen keyboard takes a good part of the screen
  if (window.KB_FORCE) return true;                    // tests: there is no keyboard in the test browser
  const h = window.visualViewport ? visualViewport.height : innerHeight;
  return h < screen.height * 0.75;
}
function placeBar() {                                  // sit on top of the keyboard; only while it is open
  const bar = $("#kbar"), vv = window.visualViewport; if (!bar) return;
  bar.classList.toggle("hide", !(KB_EL && kbOpen()));
  const kb = vv ? Math.max(0, innerHeight - vv.height - vv.offsetTop) : 0;
  bar.style.bottom = kb + "px";
}
function stepBox(el, up) {                             // one up / one down, then update everything at once
  const kind = boxKind(el); if (!kind) return;
  const t = tidyBox(el.value, kind);
  let s = (t ?? el.value);
  if (kind === "money" || kind === "plain" || kind === "int") s = s.replace(/,/g, "");
  s = s.replace(/\s*mm$/, "").replace(/"$/, kind === "in" ? "" : '"');
  let r;
  try { r = JSON.parse(API.nudge(JSON.stringify({ s, pos: s.length, mode: STEP_MODE[kind], up, fine: false, blank: el.placeholder || "" }))); }
  catch (err) { return; }
  const v = tidyBox(r.s, kind) ?? r.s;
  if (v === el.value) return;
  el.value = v; el.setSelectionRange(v.length, v.length);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  flushPend();
}

/* ---------- online sync through a private GitHub repo: price list and invoice numbers ----------
   Settings (repo, key, device name) are kept on this device only (eps_sync), never in a backup or in the app.
   prices.json  = { rates, kg_rate, pipe_rates, custom, misc, at, by }
   invoices.json = { last: { prefix, next, width, at }, log: [invoice entries], at } */
const SYNC_REPO = "muffifr/eps-calc-data", PRICE_PIN = "0000";
let SYNC = { repo: SYNC_REPO, token: "", device: "", api: "https://api.github.com", prices_at: "", prices_by: "", prices_dirty: false };
const syncOn = () => !!(SYNC.token && SYNC.repo);
const saveSync = () => LS.setItem("eps_sync", JSON.stringify(SYNC));
const b64enc = s => btoa(unescape(encodeURIComponent(s)));
const b64dec = s => decodeURIComponent(escape(atob(String(s).replace(/\s/g, ""))));
const nice = iso => { if (!iso) return ""; const d = new Date(iso); return isNaN(d) ? iso :
  `${d.getDate()}-${d.toLocaleString("en-US", { month: "short" })}-${String(d.getFullYear()).slice(2)} ${d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })}`; };
async function gh(path, opt = {}) {
  const r = await fetch(`${SYNC.api.replace(/\/$/, "")}/repos/${SYNC.repo}${path}`, { cache: "no-store", ...opt,
    headers: { Accept: "application/vnd.github+json", Authorization: "Bearer " + SYNC.token, ...(opt.body ? { "Content-Type": "application/json" } : {}) } });
  return r;
}
async function ghGet(file) {                       // -> { data, sha } ; data null when the file is not there yet
  const r = await gh(`/contents/${file}`);
  if (r.status === 404) return { data: null, sha: null };
  if (!r.ok) throw new Error(ghErr(r.status));
  const j = await r.json();
  return { data: JSON.parse(b64dec(j.content)), sha: j.sha };
}
async function ghPut(file, data, sha, msg) {       // -> true, or false when someone else wrote first (try again)
  const r = await gh(`/contents/${file}`, { method: "PUT", body: JSON.stringify({ message: msg, content: b64enc(JSON.stringify(data, null, 1)), ...(sha ? { sha } : {}) }) });
  if (r.status === 409 || r.status === 422) return false;
  if (!r.ok) throw new Error(ghErr(r.status));
  return true;
}
const ghErr = st => st === 401 ? "the GitHub key is wrong or has expired" : st === 403 ? "the GitHub key may not write to the data repo"
  : st === 404 ? "the data repo was not found (check its name, and that the key may use it)" : "GitHub answered " + st;
const offline = e => /fetch|network|load failed/i.test(String(e && e.message || e));
const noNet = () => navigator.onLine === false ? "no internet." : "could not reach GitHub (check the internet connection, then try again).";

/* prices */
function keepShared(d) {                           // the shared price list, for the recall (↺) buttons; kept on this device only
  SYNC.shared = JSON.parse(JSON.stringify({ rates: d.rates || {}, pipe_rates: d.pipe_rates || {}, kg_rate: String(d.kg_rate ?? ""),
    misc: (d.misc || []).map(m => ({ name: m.name, rate: m.rate })) }));
  saveSync(); addRecall($("#tab-rates")); addRecall($("#tab-quote"));      // add the ↺ buttons to tabs already drawn
}
const sameNum = (a, b) => { const x = String(a ?? "").replace(/,/g, "").trim(), y = String(b ?? "").replace(/,/g, "").trim(); return x === y || (x !== "" && y !== "" && +x === +y); };
function sharedOf(el) {                            // the shared value for a rate box, or undefined when there is none
  const sh = SYNC.shared; if (!sh) return undefined;
  if (el.id === "kg") return sh.kg_rate;
  if (el.dataset.pipe) return sh.pipe_rates[el.dataset.pipe] ?? "";
  if (el.dataset.rate && !el.dataset.job) return sh.rates[el.dataset.rate];
  if (el.dataset.m !== undefined && el.dataset.f === "rate") { const m = (sh.misc || []).find(x => x.name === store.misc[+el.dataset.m].name); return m ? m.rate : undefined; }
  return undefined;
}
function markRecall() {                            // show ↺ next to each rate box that differs from the shared price list
  document.querySelectorAll("[data-rcl]").forEach(b => {
    const el = b.previousElementSibling, v = sharedOf(el);
    b.classList.toggle("hide", v === undefined || sameNum(el.value, v));
    if (v !== undefined) b.title = "Back to the shared price: " + (String(v).trim() || "kg rate (blank)");
  });
}
function addRecall(root) {
  if (!SYNC.shared) return;
  root.querySelectorAll('#kg, [data-pipe], [data-rate]:not([data-job="1"]), [data-m][data-f="rate"]').forEach(el => {
    if (el.nextElementSibling && el.nextElementSibling.dataset && el.nextElementSibling.dataset.rcl !== undefined) return;
    el.insertAdjacentHTML("afterend", `<button class="rcl hide" data-rcl aria-label="Back to the shared price">&#8634;</button>`);
    el.addEventListener("input", markRecall);
    el.nextElementSibling.onclick = () => {
      el.value = sharedOf(el) ?? ""; el.dispatchEvent(new Event("input", { bubbles: true }));
      if (sameShared()) { SYNC.prices_dirty = false; saveSync(); refreshBars(); }
      markRecall(); recost(false); toast("Shared price put back", 1500);
    };
  });
  markRecall();
}
function sameShared() {                            // every price equals the shared list again: nothing to upload
  const sh = SYNC.shared; if (!sh) return false;
  const eq = (a, b) => { const k = new Set([...Object.keys(a || {}), ...Object.keys(b || {})]); return [...k].every(x => sameNum((a || {})[x], (b || {})[x])); };
  return eq(store.rates, sh.rates) && eq(store.pipe_rates, sh.pipe_rates) && sameNum(store.kg_rate, sh.kg_rate) &&
    store.misc.length === (sh.misc || []).length && store.misc.every((m, i) => m.name === sh.misc[i].name && sameNum(m.rate, sh.misc[i].rate));
}
const priceData = () => ({ rates: store.rates, kg_rate: store.kg_rate, pipe_rates: store.pipe_rates, custom: store.custom, misc: store.misc });
async function pricesPull(loud) {
  if (!syncOn()) return;
  if (SYNC.prices_dirty) { if (loud) toast("Your price changes are not uploaded yet: upload them, or use Discard my price changes."); return; }
  try {
    const { data } = await ghGet("prices.json");
    if (!data) { if (loud) toast("No price list on GitHub yet. Edit prices and upload them once."); return; }
    keepShared(data);
    if (data.at && data.at !== SYNC.prices_at) {
      for (const k of ["rates", "pipe_rates"]) if (data[k] && typeof data[k] === "object") store[k] = data[k];
      for (const k of ["custom", "misc"]) if (Array.isArray(data[k])) store[k] = data[k];
      if (data.kg_rate) store.kg_rate = String(data.kg_rate);
      SYNC.prices_at = data.at; SYNC.prices_by = data.by || ""; saveSync(); persist();
      if (R && R.ok) recost(true);
      toast(`Prices updated from GitHub (${data.by || "another device"}, ${nice(data.at)}).`, 4000);
    } else if (loud) toast("Prices are up to date.");
  } catch (e) { if (loud) toast(offline(e) ? "Prices not fetched: " + noNet() + " Using the prices on this device." : "Prices not fetched: " + e.message, 5000); }
}
async function pricesPush(force) {
  try {
    const { data, sha } = await ghGet("prices.json");
    if (!force && data && data.at && data.at !== SYNC.prices_at) {
      ask("Prices changed on another device", `<p>${esc(data.by || "Another device")} uploaded prices on ${esc(nice(data.at))}, after this device last got them.</p>
        <p><b>Upload mine</b> replaces them with the prices on this device. <b>Cancel</b> keeps editing; to take theirs instead, use
        "Get prices now" on the Updates page after "Discard my changes".</p>`, "Upload mine", () => { pricesPush(true); });
      return;
    }
    const at = new Date().toISOString();
    if (!(await ghPut("prices.json", { ...priceData(), at, by: SYNC.device }, sha, `Prices from ${SYNC.device}`))) {
      toast("Someone uploaded at the same moment: try again.", 4000); return;
    }
    SYNC.prices_at = at; SYNC.prices_by = SYNC.device; SYNC.prices_dirty = false; keepShared(priceData()); saveSync();
    recost(true); toast("Prices uploaded. Other devices get them when they open AAES.", 4000);
  } catch (e) { toast(offline(e) ? "No internet: prices are saved on this device; upload again when online." : "Not uploaded: " + e.message, 6000); }
}
function lockBar() {                               // only with sync on: where the prices came from, and the upload button
  if (!syncOn()) return "";
  const by = SYNC.prices_at ? `Price list from GitHub: ${esc(SYNC.prices_by || "")}, ${esc(nice(SYNC.prices_at))}.` : "No price list on GitHub yet.";
  const get = `<button class="btn alt sm" data-getp>&#10227; Get prices</button>`;
  if (!SYNC.prices_dirty) return `<div class="lockbar"><span>${by} Changes you make here stay on this device until you upload them.</span>${get}</div>`;
  return `<div class="lockbar on"><span><b>Price changes on this device only.</b> Upload them (PIN) so other devices get them.</span>
    <button class="btn sm" data-upload>Upload prices</button>${get}</div>`;
}
function lockPrices(el) {                          // prices are free to change here; mark them as changed for the upload
  if (el.id === "tab-quote") { const c = el.querySelector("[data-m]"); const card = c ? c.closest(".card") : $("#addMisc").closest(".card"); card.insertAdjacentHTML("afterbegin", lockBar()); }
  const mark = () => { if (syncOn() && !SYNC.prices_dirty) { SYNC.prices_dirty = true; saveSync(); refreshBars(); } };
  const sel = '#kg, [data-pipe], [data-rate]:not([data-job="1"]), [data-c][data-f="rate"], [data-c][data-f="name"], [data-c][data-f="uom"], [data-m]';
  el.querySelectorAll(sel).forEach(i => i.addEventListener("input", mark));
  el.querySelectorAll("#addCustom, [data-cdel], #addMisc, [data-mdel]").forEach(b => b.addEventListener("click", mark, true));
  wireBars(el);
  addRecall(el);
}
function wireBars(el) {
  el.querySelectorAll("[data-upload]").forEach(b => b.onclick = () => askPin(() => pricesPush(false), "Upload prices", "Type the PIN to upload the price list to the other devices."));
  el.querySelectorAll("[data-getp]").forEach(b => b.onclick = () => getPrices());
}
function getPrices() {                             // the "Get prices" button: the newest shared price list, now
  if (!SYNC.prices_dirty) { SYNC.prices_at = ""; return pricesPull(true).then(refreshBars); }   // fetch again even if it looks the same
  ask("Get prices from GitHub", "<p>This device has price changes that were not uploaded. Getting the prices from GitHub replaces them.</p>",
    "Replace mine", () => { SYNC.prices_dirty = false; SYNC.prices_at = ""; saveSync(); pricesPull(true).then(refreshBars); });
}
function refreshBars() { document.querySelectorAll(".lockbar").forEach(b => { const box = b.parentElement; b.outerHTML = lockBar(); wireBars(box); }); }
function askPin(ok, title = "Upload prices", hint = "Type the PIN.") {
  sheet(`<h3 style="margin:0 0 6px">${esc(title)}</h3><div class="hint">${esc(hint)}</div>
    <input id="pin" type="password" inputmode="numeric" autocomplete="off" style="width:100%;margin:8px 0" placeholder="PIN">
    <div class="err hide" id="pinErr">Wrong PIN.</div>
    <div class="btns"><button class="btn alt" id="pinNo">Cancel</button><button class="btn" id="pinOk">OK</button></div>`);
  const go = () => { if ($("#pin").value === PRICE_PIN) { closeSheet(); ok(); } else { $("#pinErr").classList.remove("hide"); $("#pin").select(); } };
  $("#pinOk").onclick = go; $("#pinNo").onclick = closeSheet;
  $("#pin").onkeydown = e => { if (e.key === "Enter") go(); };
  setTimeout(() => { const p = $("#pin"); if (p) p.focus(); }, 50);
}

/* invoices: a queue of changes made on this device, sent when there is internet */
const syncQ = () => { try { return JSON.parse(LS.getItem("eps_sync_q") || "[]"); } catch (e) { return []; } };
function syncQueue(op) { if (!syncOn()) return; const q = syncQ(); q.push(op); LS.setItem("eps_sync_q", JSON.stringify(q)); }
function applyRemote(data) {                       // GitHub's log and counter become this device's
  const cfg = store.quote_cfg, old = LS.getItem("eps_inv_log") || "[]";
  if (Array.isArray(data.log)) LS.setItem("eps_inv_log", JSON.stringify(data.log));
  let ch = (LS.getItem("eps_inv_log") || "[]") !== old;
  const l = data.last;
  if (l && l.next && counterWins(l, { prefix: cfg.inv_prefix, next: cfg.inv_next, at: cfg.inv_at })) {
    cfg.inv_prefix = l.prefix; cfg.inv_next = String(l.next); cfg.inv_width = String(l.width || 3); cfg.inv_at = l.at; persist(); ch = true;
  }
  return ch;
}
// which counter goes on: the same prefix -> the higher number (never back); another prefix -> the one set last
function counterWins(a, b) {
  if (!b || !b.next) return true;
  if (a.prefix === b.prefix) return parseInt(a.next, 10) > parseInt(b.next, 10);
  return (a.at || "") > (b.at || "");
}
let invBusy = null;
function invPush() { if (!syncOn()) return Promise.resolve(false); return invBusy || (invBusy = invSync().finally(() => { invBusy = null; })); }
const invPull = invPush;                           // the same round trip: send what is waiting, take what is there
async function invSync() {
  const cfg = store.quote_cfg;
  try {
    for (let n = 0; n < 4; n++) {
      const q = syncQ();
      const { data, sha } = await ghGet("invoices.json");
      const d = data || { log: [], last: null };
      d.log = Array.isArray(d.log) ? d.log : [];
      for (const o of q) {
        if (o.op === "put") { d.log = d.log.filter(e => e.no !== o.entry.no); d.log.unshift(o.entry); }
        else if (o.op === "del") d.log = d.log.filter(e => !(e.no === o.no && e.at === o.at));
      }
      d.log.sort((a, b) => String(b.at || "").localeCompare(String(a.at || "")));
      const mine = { prefix: cfg.inv_prefix, next: cfg.inv_next, width: cfg.inv_width || "3", at: cfg.inv_at };
      if (cfg.inv_at && (!d.last || counterWins(mine, d.last))) d.last = mine;
      if (q.length || (d.last && (!data || JSON.stringify(d.last) !== JSON.stringify(data.last)))) {
        d.at = new Date().toISOString();
        if (!(await ghPut("invoices.json", d, sha, `Invoices from ${SYNC.device}`))) continue;      // someone wrote first: read again
        const left = syncQ().slice(q.length); LS.setItem("eps_sync_q", JSON.stringify(left));
      }
      return applyRemote(d);
    }
    toast("Invoice numbers: GitHub was busy, will try again later.", 4000); return false;
  } catch (e) {
    if (syncQ().length) toast(offline(e) ? "Invoice saved on this device; it goes to GitHub when there is internet." : "Invoice not sent to GitHub: " + e.message, 5000);
    return false;
  }
}

/* settings card (Updates page) */
function syncCard() {
  return `<div class="card" id="syncCard"><h3>Online sync (GitHub)</h3>
    <div class="hint">Shares the price list and invoice numbers between the laptop and phones through your private data repo.
      The key is kept on this device only (not in backups). Without a key, everything stays on this device as before.</div>
    <div class="f"><label>Data repo</label><input id="syRepo" value="${esc(SYNC.repo)}" autocomplete="off"></div>
    <div class="f"><label>GitHub key</label><input id="syKey" type="password" autocomplete="off" placeholder="${SYNC.token ? "saved (type to replace)" : "paste the key"}"></div>
    <div class="f"><label>This device's name</label><input id="syDev" value="${esc(SYNC.device)}"></div>
    <div class="btns"><button class="btn" id="sySave">Save and test</button>${SYNC.token ? `<button class="btn alt" id="syNow">Get prices and numbers now</button>` : ""}</div>
    ${SYNC.token ? `<div class="btns"><button class="btn alt sm" id="syDiscard">Discard my price changes</button><button class="btn red sm" id="syOff">Remove the key from this device</button></div>` : ""}
    <div id="syMsg" class="hint" style="margin-top:6px">${syncOn() ? `Connected to ${esc(SYNC.repo)}.${SYNC.prices_at ? ` Prices: ${esc(SYNC.prices_by)}, ${esc(nice(SYNC.prices_at))}.` : ""}${syncQ().length ? ` ${syncQ().length} invoice change(s) waiting for internet.` : ""}` : "Not connected."}</div></div>`;
}
function syncCardWire(host) {
  const again = () => updatesView(host);
  $("#sySave").onclick = async () => {
    SYNC.repo = $("#syRepo").value.trim() || SYNC_REPO; SYNC.device = $("#syDev").value.trim() || (DESK ? "Laptop" : "Phone");
    if ($("#syKey").value.trim()) SYNC.token = $("#syKey").value.trim();
    saveSync();
    if (!SYNC.token) { $("#syMsg").textContent = "Paste the GitHub key first."; return; }
    $("#syMsg").textContent = "Testing…";
    try {
      const r = await gh("");
      if (!r.ok) throw new Error(ghErr(r.status));
      const j = await r.json();
      if (j.permissions && !j.permissions.push) throw new Error("the key may read but not write to " + SYNC.repo);
      await pricesPull(false); await invPush();
      if (R && R.ok) recost(true);              // the Rates and Quote tabs show the sync bar now
      again(); toast(`Connected to ${SYNC.repo}${j.private === false ? " (warning: this repo is public)" : ""}.`, 4000);
    } catch (e) { $("#syMsg").textContent = "Not connected: " + (offline(e) ? noNet() : e.message + "."); }
  };
  if ($("#syNow")) $("#syNow").onclick = async () => { await pricesPull(true); await invPush(); again(); };
  if ($("#syDiscard")) $("#syDiscard").onclick = () => ask("Discard price changes", "<p>Forget the price changes on this device that were not uploaded, and take the price list from GitHub?</p>", "Discard", () => {
    SYNC.prices_dirty = false; SYNC.prices_at = ""; saveSync(); pricesPull(true).then(again); });
  if ($("#syOff")) $("#syOff").onclick = () => ask("Remove the key", "<p>Stop syncing on this device? Prices and invoices stay as they are on this device.</p>", "Remove", () => {
    SYNC.token = ""; saveSync(); if (R && R.ok) recost(true); again(); });
}
