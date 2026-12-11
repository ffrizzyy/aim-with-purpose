const BASE = "http://127.0.0.1:5000";
const TITLE = "Download with Aim with Purpose";
const MENU = "awp-download";

let flashTimer;

function flash(text, message) {
  const color = text === "✓" ? "#15803d" : text === "…" ? "#3b3b45" : "#b91c1c";
  chrome.action.setBadgeBackgroundColor({ color });
  chrome.action.setBadgeText({ text });
  chrome.action.setTitle({ title: message ? `${TITLE} — ${message}` : TITLE });
  clearTimeout(flashTimer);
  if (text !== "…") {
    flashTimer = setTimeout(() => {
      chrome.action.setBadgeText({ text: "" });
      chrome.action.setTitle({ title: TITLE });
    }, 6000);
  }
}

async function cookieHeader(url) {
  try {
    const cookies = await chrome.cookies.getAll({ url });
    if (!cookies.length) return "";
    return "Cookie: " + cookies.map((c) => `${c.name}=${c.value}`).join("; ");
  } catch {
    return "";
  }
}

async function post(path, url, mode) {
  const res = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      url,
      mode: mode || "video",
      extras: { cover: false, subs: false, text: false },
      cookies: await cookieHeader(url),
    }),
  });
  const data = await res.json().catch(() => ({}));
  return res.ok ? data : { error: data.error || `App error ${res.status}` };
}

async function waitReady(token, fallbackUrl) {
  // A big playlist legitimately takes a while; a real stall is reported by
  // the app within minutes, so a long cap only covers slow-but-working jobs.
  const deadline = Date.now() + 45 * 60 * 1000;
  let delay = 600;
  while (Date.now() < deadline) {
    try { await chrome.runtime.getPlatformInfo(); } catch {}
    try {
      const res = await fetch(`${BASE}/ext/ready/${token}`, { cache: "no-store" });
      const data = await res.json().catch(() => ({}));
      if (res.ok && data.status === "ready") return { url: data.url };
      if (data.status === "error") return { error: data.error || "Download failed" };
      if (res.status === 404) return { url: fallbackUrl }; // older app streams on /ext/file
      if (res.status >= 400 && res.status < 500) {
        return { error: data.error || `App error ${res.status}` };
      }
    } catch {
      // App busy or briefly unreachable; keep polling.
    }
    await new Promise((r) => setTimeout(r, delay));
    delay = Math.min(delay + 200, 2000);
  }
  return { error: "The app is taking too long — try again" };
}

async function grab(url, fallback, mode) {
  if (!url || !/^https?:\/\//i.test(url)) {
    flash("!", "Open a social post first");
    return { ok: false, error: "Open a social post first." };
  }
  flash("…");
  try {
    let target = url;
    // Ask the app to fetch the page metadata first: once Chrome starts a
    // download it can't be cancelled by us, so a server error after that point
    // would end up saved as a stray JSON file in Downloads.
    let out = await post("/ext/check", target, mode);
    if (out.error === "App error 404") out = {}; // older app, no preflight
    if (out.error === "Link not supported" && fallback && fallback !== url) {
      target = fallback;
      out = await post("/ext/check", target, mode);
    }
    if (out.error) throw new Error(out.error);
    out = await post("/ext/ticket", target, mode);
    if (out.error) throw new Error(out.error);
    // Wait for the app to finish the file first: a download that starts too
    // early would save the app's JSON error as a file when something fails.
    const ready = await waitReady(out.token, out.url);
    if (ready.error) throw new Error(ready.error);
    await chrome.downloads.download({ url: ready.url, saveAs: false, conflictAction: "uniquify" });
    flash("✓", "Download started");
    return { ok: true };
  } catch (err) {
    const msg = String((err && err.message) || err);
    const offline = !navigator.onLine || /failed to fetch|network ?error|load failed/i.test(msg);
    const said = offline ? "Start Aim with Purpose first" : msg;
    flash("!", said);
    return { ok: false, error: said };
  }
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

async function getJobs() {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), 2000);
  try {
    const res = await fetch(`${BASE}/jobs`, { cache: "no-store", signal: ctrl.signal });
    if (!res.ok) return { ok: false };
    const data = await res.json().catch(() => ({}));
    return { ok: true, jobs: data.jobs || [] };
  } catch {
    return { ok: false };
  } finally {
    clearTimeout(timer);
  }
}

async function cancelJob(id) {
  try {
    const res = await fetch(`${BASE}/cancel`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id }),
    });
    const data = await res.json().catch(() => ({}));
    return res.ok ? { ok: true } : { ok: false, error: data.error || `App error ${res.status}` };
  } catch {
    return { ok: false, error: "App is not running" };
  }
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg) return;
  if (msg.type === "status") {
    appRunning().then((running) => sendResponse({ running }));
    return true;
  }
  if (msg.type === "jobs") {
    getJobs().then(sendResponse);
    return true;
  }
  if (msg.type === "cancel") {
    cancelJob(msg.id).then(sendResponse);
    return true;
  }
  if (msg.type !== "grab") return;
  grab(msg.url, msg.fallback, msg.mode).then(sendResponse);
  return true;
});

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: MENU,
      title: TITLE,
      contexts: ["page", "link"],
    });
  });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  if (info.menuItemId !== MENU) return;
  grab(info.linkUrl || info.pageUrl || (tab && tab.url), tab && tab.url);
});

chrome.commands.onCommand.addListener(async (command) => {
  if (command !== "download-page") return;
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (tab) grab(tab.url, undefined, "video");
});
