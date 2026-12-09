(() => {
  if (window !== window.top || window.__awpInPage) return;
  window.__awpInPage = true;

  const MODES = [
    ["video", "Video"],
    ["audio", "Audio"],
    ["image", "Images"],
    ["files", "Files"],
    ["everything", "Everything"],
  ];

  const host = document.createElement("div");
  host.id = "awp-inpage-host";
  for (const [prop, value] of Object.entries({
    position: "fixed", right: "18px", bottom: "18px", width: "0", height: "0",
    "z-index": "2147483646", "pointer-events": "none",
  })) {
    host.style.setProperty(prop, value, "important");
  }

  const root = host.attachShadow({ mode: "open" });
  root.innerHTML =
    '<div class="wrap">' +
    '<div class="bar" role="group" aria-label="Download with Aim with Purpose">' +
    MODES.map(([mode, label]) =>
      '<button type="button" class="opt" data-mode="' + mode + '" ' +
      'title="Download ' + label.toLowerCase() + ' from this page">' +
      '<span class="dot"></span>' + label + "</button>").join("") +
    "</div>" +
    '<div class="msg" role="status" aria-live="polite"></div>' +
    "</div>";

  const css = `
    :host { all: initial; }
    *, *::before, *::after { box-sizing: border-box; }
    .wrap { position: absolute; right: 0; bottom: 0; display: flex; flex-direction: column;
            align-items: flex-end; gap: 8px; pointer-events: auto;
            font: 12px/1.3 system-ui, "Segoe UI", sans-serif; }
    .bar { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 4px;
           max-width: calc(100vw - 36px); padding: 5px; border-radius: 14px;
           background: rgba(23,23,28,.97); border: 1px solid rgba(255,255,255,.12);
           box-shadow: 0 12px 34px rgba(0,0,0,.4); }
    .opt { display: inline-flex; align-items: center; gap: 6px; padding: 7px 9px;
           border: 0; border-radius: 9px; background: rgba(255,255,255,.07); color: #f3f3f7;
           font: inherit; font-size: 12px; font-weight: 500; cursor: pointer; white-space: nowrap; }
    .opt:hover:not(:disabled) { background: rgba(255,255,255,.14); }
    .opt:focus-visible { outline: 2px solid #8b7bff; outline-offset: 1px; }
    .opt:disabled { opacity: .55; cursor: default; }
    .dot { width: 7px; height: 7px; border-radius: 50%; background: #8b7bff; flex: none; }
    .opt[data-mode="audio"] .dot { background: #4cc2ff; }
    .opt[data-mode="image"] .dot { background: #ffb74c; }
    .opt[data-mode="files"] .dot { background: #63d68a; }
    .opt[data-mode="everything"] .dot { background: #ff7a9a; }
    .msg { max-width: 260px; padding: 6px 9px; border-radius: 10px;
           background: rgba(23,23,28,.97); border: 1px solid rgba(255,255,255,.12);
           box-shadow: 0 8px 22px rgba(0,0,0,.35);
           font-size: 11.5px; line-height: 1.4; color: #b9b9c6; overflow-wrap: anywhere; }
    .msg:empty { display: none; }
    .msg[data-kind="good"] { color: #7ddba3; }
    .msg[data-kind="bad"] { color: #ff9d9d; }
  `;
  try {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(css);
    root.adoptedStyleSheets = [sheet];
  } catch {
    const style = document.createElement("style");
    style.textContent = css;
    root.appendChild(style);
  }

  const msg = root.querySelector(".msg");
  const opts = [...root.querySelectorAll(".opt")];

  const say = (kind, text) => {
    msg.dataset.kind = kind || "";
    msg.textContent = text || "";
  };

  let running = false;
  async function start(mode) {
    if (running) return;
    running = true;
    opts.forEach((b) => { b.disabled = true; });
    say("", "Sending this page to Aim with Purpose…");
    try {
      const res = await chrome.runtime.sendMessage({ type: "grab", url: location.href, mode });
      if (res && res.ok) {
        say("good", "Download started — check your downloads.");
        setTimeout(() => { if (!running) say("", ""); }, 4000);
      } else {
        say("bad", (res && res.error) || "Could not start the download.");
      }
    } catch {
      say("bad", "Could not reach the extension. Reload the page and try again.");
    }
    running = false;
    opts.forEach((b) => { b.disabled = false; });
  }

  opts.forEach((b) => b.addEventListener("click", (e) => {
    e.stopPropagation();
    start(b.dataset.mode);
  }));

  document.documentElement.appendChild(host);
})();
