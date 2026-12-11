const BASE = "http://127.0.0.1:5000";
const NATIVE = "com.aimwithpurpose.launcher";
const $ = (id) => document.getElementById(id);

let pageUrl = "";
let busy = false;
let latestJobs = [];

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
  $("go").disabled = !on || busy;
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
      setMessage("App started — press Download when ready.", "good");
      return;
    }
    await sleep(500);
  }
  setStatus("off", "App is not running");
  btn.disabled = false;
  setMessage("The app didn't answer in time. Open Aim with Purpose.exe manually.", "bad");
}

async function init() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  pageUrl = (tab && tab.url) || "";
  const supported = /^https?:\/\//i.test(pageUrl);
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
