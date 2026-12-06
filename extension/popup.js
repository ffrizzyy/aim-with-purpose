const BASE = "http://127.0.0.1:5000";
const $ = (id) => document.getElementById(id);

let pageUrl = "";

function setStatus(on, text) {
  const el = $("status");
  el.dataset.state = on ? "on" : "off";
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

async function refreshStatus() {
  const on = await appRunning();
  setStatus(on, on ? "App is running" : "App is not running");
  return on;
}

async function init() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  pageUrl = (tab && tab.url) || "";
  const supported = /^https?:\/\//i.test(pageUrl);
  $("page").textContent = supported ? pageUrl : "This page can't be downloaded";
  $("page").title = pageUrl;
  if (!supported) {
    setStatus(false, "No page");
    setMessage("Open a post on a supported site first.", "bad");
    return;
  }
  setMessage("Best quality is picked by default; change it above.");
  if (await refreshStatus()) $("go").disabled = false;
  else setMessage("Start Aim with Purpose and keep its tab open, then reopen this window.", "bad");
}

$("go").addEventListener("click", async () => {
  const btn = $("go");
  btn.disabled = true;
  btn.textContent = "Starting…";
  setMessage("");
  try {
    const res = await chrome.runtime.sendMessage({
      type: "grab",
      url: pageUrl,
      quality: $("quality").value,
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
  btn.disabled = false;
  if (!(await refreshStatus())) {
    btn.disabled = true;
    setMessage("The app stopped. Start Aim with Purpose again and keep its tab open.", "bad");
  }
});

init();
