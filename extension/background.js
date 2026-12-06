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

async function ticket(url) {
  const res = await fetch(`${BASE}/ext/ticket`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      url,
      quality: "best",
      extras: { cover: false, subs: false, text: false },
      cookies: await cookieHeader(url),
    }),
  });
  const data = await res.json().catch(() => ({}));
  return res.ok ? { url: data.url } : { error: data.error || `App error ${res.status}` };
}

async function grab(url, fallback) {
  if (!url || !/^https?:\/\//i.test(url)) {
    flash("!", "Open a social post first");
    return;
  }
  flash("…");
  try {
    let out = await ticket(url);
    if (out.error === "Link not supported" && fallback && fallback !== url) {
      out = await ticket(fallback);
    }
    if (out.error) throw new Error(out.error);
    await chrome.downloads.download({ url: out.url, saveAs: false, conflictAction: "uniquify" });
    flash("✓", "Download started");
  } catch (err) {
    const msg = String((err && err.message) || err);
    const offline = !navigator.onLine || /failed to fetch|network ?error|load failed/i.test(msg);
    flash("!", offline ? "Start Aim with Purpose first" : msg);
  }
}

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

chrome.action.onClicked.addListener((tab) => grab(tab.url));

chrome.commands.onCommand.addListener(async (command) => {
  if (command !== "download-page") return;
  const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
  if (tab) grab(tab.url);
});
