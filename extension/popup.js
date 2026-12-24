const BASE = "http://127.0.0.1:5000";
const NATIVE = "com.aimwithpurpose.launcher";
const $ = (id) => document.getElementById(id);

let pageUrl = "";
let tabId = null;
let busy = false;
let latestJobs = [];
let checklist = null; // local HTML checklist rows; null on normal pages
let blocked = "";     // why the button stays disabled
let tracked = "";     // checklist job shown in the queue, for the final message

function setStatus(state, text) {
  const el = $("status");
  el.dataset.state = state; // on | off | wait
  el.textContent = text;
}

function setMessage(text, kind) {
  const el = $("msg");
  el.dataset.kind = kind || "";
  el.textContent = text || "";
}

async function appRunning() {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 600);
  try {
    const res = await fetch(`${BASE}/health`, { cache: "no-store", signal: ctrl.signal });
    if (!res.ok) return false;
    const data = await res.json().catch(() => ({}));
    return data.app === "aim-with-purpose";
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

function showRunning(on) {
  setStatus(on ? "on" : "off", on ? "App is running" : "App is not running");
  $("go").disabled = !on || busy || !!blocked;
  $("run").hidden = on;
}

async function refreshStatus() {
  const on = await appRunning();
  showRunning(on);
  return on;
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function startApp() {
  const btn = $("run");
  btn.disabled = true;
  setStatus("wait", "Starting the app…");
  setMessage("A small helper opens the app; this can take a few seconds.");
  try {
    const reply = await chrome.runtime.sendNativeMessage(NATIVE, { type: "start" });
    if (!reply || !reply.ok) throw new Error("bad reply");
  } catch {
    setStatus("off", "App is not running");
    btn.disabled = false;
    setMessage(
      "Launcher not installed. Run native\\install_launcher.bat from the extension folder once, then reopen this window.",
      "bad",
    );
    return;
  }
  for (let i = 0; i < 60; i++) {
    if (await appRunning()) {
      showRunning(true);
      setMessage(checklist ? "App started — press Save when ready." : "App started — press Download when ready.", "good");
      return;
    }
    await sleep(500);
  }
  setStatus("off", "App is not running");
  btn.disabled = false;
  setMessage("The app didn't answer in time. Open Aim with Purpose.exe manually.", "bad");
}

/* Local HTML checklist (file:///…/redownload.html): unticked songs with a link
   are saved by the app as m4a straight into the _incoming folder beside it. */
function checklistRows() {
  const isSearch = (u) => {
    try {
      const p = new URL(u), h = p.hostname.toLowerCase(), path = p.pathname.toLowerCase();
      return ((h === "youtube.com" || h.endsWith(".youtube.com")) && path.startsWith("/results"))
        || (h === "music.youtube.com" && path.startsWith("/search"));
    } catch (e) { return true; }
  };
  const rows = [], seen = new Set();
  const add = (u, d) => {
    u = String(u || "").trim();
    if (!/^https?:\/\//i.test(u) || isSearch(u)) return;
    const key = u + "\n" + (d || "");
    if (seen.has(key)) return;
    seen.add(key);
    rows.push({ u, d: d || "" });
  };
  try {
    if (typeof ITEMS !== "undefined" && Array.isArray(ITEMS)) {
      const done = (typeof checked !== "undefined" && checked) || {};
      for (const it of ITEMS) {
        if (!it || done[it.dest]) continue;
        add(it.ytm || it.watch || it.url || it.link || it.yt, it.dest || "");
      }
      const total = ITEMS.length;
      const doneN = ITEMS.filter((it) => it && done[it.dest]).length;
      return { ok: true, rows, total, done: doneN };
    }
  } catch (e) {}
  // Plain HTML list: links in rows whose checkbox (if any) is not ticked.
  const rowOf = (el) => {
    try {
      const box = el.closest("tr, li, p, div");
      const cb = box && box.querySelector("input[type=checkbox]");
      return cb ? { done: cb.checked, d: cb.dataset.d || "" } : { done: false, d: "" };
    } catch (e) { return { done: false, d: "" }; }
  };
  for (const a of document.querySelectorAll("a[href]")) {
    const r = rowOf(a);
    if (!r.done) add(a.href, r.d);
  }
  return rows.length
    ? { ok: true, rows, total: rows.length, done: 0 }
    : { ok: false, rows: [], error: "No songs with a downloadable link were found on this page." };
}

async function readChecklist(id) {
  let why = "";
  // The page keeps ITEMS and the ticked map in its own script scope, so read
  // it in the page's world first; the DOM fallback only sees filtered rows.
  for (const world of ["MAIN", "ISOLATED"]) {
    try {
      const [out] = await chrome.scripting.executeScript({ target: { tabId: id }, world, func: checklistRows });
      if (out && out.result) return out.result;
    } catch (e) { why = String((e && e.message) || e); }
  }
  return {
    ok: false, rows: [],
    error: /cannot access|file access|permission/i.test(why)
      ? "Turn on “Allow access to file URLs” for Aim with Purpose in edge://extensions, then reload this page and reopen this window."
      : "Couldn't read this page — reload it and try again.",
  };
}

const pagePath = (u) => {
  try { return decodeURIComponent(u.replace(/^file:\/{2,3}/i, "")) || u; } catch { return u; }
};

async function saveChecklist() {
  const btn = $("go");
  busy = true;
  btn.disabled = true;
  btn.textContent = "Sending…";
  try {
    const res = await fetch(`${BASE}/ext/checklist`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url: pageUrl, items: checklist.rows }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `App error ${res.status}`);
    tracked = data.id || "";
    const n = data.total || 0, already = data.already || 0;
    setMessage(n
      ? `Saving ${n} song${n === 1 ? "" : "s"} into ${data.folder}${already ? ` (${already} already there)` : ""} — progress shows below.`
      : `Nothing to save — all ${already} song${already === 1 ? "" : "s"} are already in ${data.folder}.`, "good");
    btn.textContent = "Save again";
  } catch (err) {
    const msg = String((err && err.message) || err);
    const offline = !navigator.onLine || /failed to fetch|network ?error|load failed/i.test(msg);
    setMessage(offline ? "The app isn't answering. Start it below and try again." : msg, "bad");
    btn.textContent = "Try again";
  }
  busy = false;
  if (!(await refreshStatus())) {
    setMessage("The app stopped. Start it again below and keep its tab open.", "bad");
  }
}

async function init() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  pageUrl = (tab && tab.url) || "";
  tabId = tab ? tab.id : null;
  const supported = /^https?:\/\//i.test(pageUrl);
  const localList = /^file:\/\//i.test(pageUrl) && /\.html?($|[?#])/i.test(pageUrl);
  if (localList) {
    $("page").textContent = pagePath(pageUrl);
    $("page").title = pageUrl;
    $("modeRow").hidden = true;
    checklist = await readChecklist(tabId);
    if (checklist.ok && !checklist.rows.length) {
      checklist.ok = false;
      checklist.error = checklist.total
        ? `All ${checklist.total} songs are ticked as Done. Untick the songs you want to save, then reopen this window.`
        : "No songs with a downloadable link were found on this page.";
    }
    if (!checklist.ok) {
      blocked = checklist.error;
      $("go").textContent = "Can't read checklist";
    } else {
      const n = checklist.rows.length;
      $("go").textContent = `Save ${n} song${n === 1 ? "" : "s"}`;
    }
    const on = await refreshStatus();
    if (!checklist.ok) return setMessage(checklist.error, "bad");
    const n = checklist.rows.length;
    setMessage(`${n} song${n === 1 ? "" : "s"} ready — saved as m4a into the _incoming folder beside this checklist. Rows ticked as Done are skipped.`, "");
    if (!on) setMessage("The app isn't running. Start it below, then press Save.", "bad");
    return;
  }
  $("page").textContent = supported ? pageUrl : "This page can't be downloaded";
  $("page").title = pageUrl;
  if (!supported) {
    const on = await refreshStatus();
    $("go").disabled = true;
    setMessage(
      on
        ? "Open a post on a supported site, then reopen this window."
        : "The app isn't running. Start it below, or open a post first.",
      "bad",
    );
    return;
  }
  setMessage("Best quality is picked automatically; choose what to save above.");
  if (!(await refreshStatus())) {
    setMessage("The app isn't running. Start it below, then press Download.", "bad");
  }
}

$("go").addEventListener("click", async () => {
  if (checklist) return saveChecklist();
  const btn = $("go");
  busy = true;
  btn.disabled = true;
  btn.textContent = "Preparing…";
  setMessage("Preparing the file — progress shows below.");
  try {
    const res = await chrome.runtime.sendMessage({
      type: "grab",
      url: pageUrl,
      mode: $("mode").value,
    });
    if (res && res.ok) {
      setMessage("Download started — check the browser's downloads.", "good");
      btn.textContent = "Download again";
    } else {
      setMessage((res && res.error) || "Could not start the download.", "bad");
      btn.textContent = "Try again";
    }
  } catch {
    setMessage("Could not reach the extension's background worker.", "bad");
    btn.textContent = "Try again";
  }
  busy = false;
  if (!(await refreshStatus())) {
    setMessage("The app stopped. Start it again below and keep its tab open.", "bad");
  }
});

$("run").addEventListener("click", startApp);

/* live download queue */
const isActive = s => s === "queued" || s === "running";
const isEnded = s => s === "done" || s === "error" || s === "cancelled";
const rate = bps => !bps ? "" :
  bps >= 1048576 ? (bps / 1048576).toFixed(1) + " MB/s" : Math.max(1, Math.round(bps / 1024)) + " KB/s";
const eta = s => s == null ? "" :
  s >= 60 ? Math.floor(s / 60) + "m " + String(Math.round(s % 60)).padStart(2, "0") + "s" : Math.round(s) + "s";
const hostOf = u => { try { return new URL(u).hostname.replace(/^www\./, ""); } catch { return ""; } };

function renderJobs(jobs) {
  const box = $("queue");
  box.hidden = !jobs.length;
  if (!jobs.length) return;
  const active = jobs.filter(j => isActive(j.status));
  const done = jobs.filter(j => j.status === "done").length;
  const bad = jobs.filter(j => j.status === "error").length;
  const cancelled = jobs.filter(j => j.status === "cancelled").length;
  const nums = active.map(j => j.progress).filter(p => typeof p === "number");
  const overall = !active.length ? 1
    : nums.length === active.length ? nums.reduce((a, b) => a + b, 0) / active.length : null;
  $("qcount").textContent = [
    active.length ? active.length + " running" : "",
    done ? done + " done" : "",
    bad ? bad + " failed" : "",
    cancelled ? cancelled + " cancelled" : "",
  ].filter(Boolean).join(" · ");
  const fill = $("qfill");
  fill.classList.toggle("ind", overall === null);
  fill.style.width = overall === null ? "" : Math.round(overall * 100) + "%";
  const list = $("qlist");
  list.textContent = "";
  jobs.slice(0, 5).forEach(j => {
    const li = document.createElement("li");
    li.className = "qitem";
    li.dataset.status = j.status;
    const t = document.createElement("div");
    t.className = "qt";
    t.textContent = j.title || hostOf(j.url) || "Download";
    t.title = j.url || "";
    const m = document.createElement("div");
    m.className = "qm";
    const pct = typeof j.progress === "number" ? Math.round(j.progress * 100) + "%" : "";
    m.textContent = j.status === "queued" ? "Queued"
      : j.status === "done" ? "Done"
      : j.status === "error" ? "Failed"
      : j.status === "cancelled" ? "Cancelled"
      : ([pct, rate(j.speed), j.eta != null ? eta(j.eta) : ""].filter(Boolean).join(" ") || j.note || "…");
    if (j.error) m.title = j.error;
    else if (j.note) m.title = j.note;
    const bar = document.createElement("div");
    bar.className = "qbar";
    const i = document.createElement("i");
    i.style.width = isEnded(j.status) ? "100%"
      : typeof j.progress === "number" ? Math.round(j.progress * 100) + "%" : "0%";
    bar.appendChild(i);
    if (isActive(j.status)) {
      const c = document.createElement("button");
      c.className = "qc";
      c.type = "button";
      c.textContent = "Cancel";
      c.title = "Stop this download";
      c.addEventListener("click", async () => {
        c.disabled = true;
        c.textContent = "Cancelling…";
        try { await chrome.runtime.sendMessage({ type: "cancel", id: j.id }); } catch {}
      });
      li.append(t, m, c, bar);
    } else li.append(t, m, bar);
    list.appendChild(li);
  });
}

async function pollJobs() {
  try {
    const res = await chrome.runtime.sendMessage({ type: "jobs" });
    latestJobs = res && res.ok ? res.jobs || [] : [];
  } catch {
    latestJobs = [];
  }
  renderJobs(latestJobs);
  showPreparing();
  reportTracked();
}

/* First time the checklist job is seen finished, say how it went. */
function reportTracked() {
  if (!tracked) return;
  const j = latestJobs.find((x) => x.id === tracked);
  if (!j || !isEnded(j.status)) return;
  tracked = "";
  if (j.status === "done") setMessage(`Saved — ${j.file || "done"}.`, "good");
  else if (j.status === "cancelled") setMessage("Cancelled — songs already saved stay in the folder.", "bad");
  else {
    const pos = j.entries_done ? ` (after ${j.entries_done} of ${j.entries_total})` : "";
    setMessage(`Stopped: ${j.error || "download failed"}${pos}.`, "bad");
  }
}

/* While the button waits for the app, show what it is doing: a long
   playlist must not look frozen. */
function showPreparing() {
  if (!busy) return;
  const j = latestJobs.find((x) => x.status === "running") || latestJobs.find((x) => x.status === "queued");
  const btn = $("go");
  btn.textContent = "Preparing…";
  if (!j) return;
  const pct = typeof j.progress === "number" ? Math.round(j.progress * 100) + "%" : "";
  const pos = j.entries_total ? `${j.entries_done || 0} of ${j.entries_total}` : "";
  const stage = j.note || (j.status === "queued" ? "Waiting to start…" : "");
  setMessage(["Preparing your download…", stage, pos, pct].filter(Boolean).join(" · "), "");
}

setInterval(pollJobs, 1000);
pollJobs();

init();
