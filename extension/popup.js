const BASE = "http://127.0.0.1:5000";
const NATIVE = "com.aimwithpurpose.launcher";
const $ = (id) => document.getElementById(id);

let pageUrl = "";
let busy = false;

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
  const timer = setTimeout(() => ctrl.abort(), 1500);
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
  btn.textContent = "Starting…";
  setMessage("");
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

init();
