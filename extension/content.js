(() => {
  if (window !== window.top || window.__awpInPage) return;
  window.__awpInPage = true;

  const DOC_RE = /\.(pdf|docx?|xlsx?|pptx?|csv|epub|rtf|odt|ods|odp|txt)(?:[?#]|$)/i;
  const CLIP_RE = /\.(mp4|webm|mov|mkv|m4v)(?:[?#]|$)/i;
  const SOUND_RE = /\.(mp3|m4a|wav|ogg|oga|flac|opus|aac)(?:[?#]|$)/i;
  const MEDIA_RE = /\.(jpe?g|png|gif|webp|avif|heic|bmp|svg|mp4|webm|mov|mkv|m4v|avi|mp3|m4a|wav|ogg|oga|flac|opus|aac)$/i;
  const PLAYER_MIN_W = 240, PLAYER_MIN_H = 135, AUDIO_MIN_W = 200, MAX_PLAYERS = 8;

  const ARROW =
    '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">' +
    '<path d="M12 4v9m0 0 3.5-3.5M12 13 8.5 9.5M5 16.5V18a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-1.5" ' +
    'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>' +
    "</svg>";

  const host = document.createElement("div");
  host.id = "awp-inpage-host";
  for (const [prop, value] of Object.entries({
    position: "fixed", top: "0", left: "0", width: "0", height: "0",
    "z-index": "2147483646", "pointer-events": "none",
  })) host.style.setProperty(prop, value, "important");

  const root = host.attachShadow({ mode: "open" });
  root.innerHTML = '<div class="chip" role="status" aria-live="polite"></div>';

  const css = `
    :host { all: initial; }
    .badge {
      position: fixed; display: none; align-items: center; justify-content: center;
      width: 30px; height: 30px; border-radius: 50%; border: 2px solid #8b7bff;
      background: rgba(18,18,24,.94); color: #fff; cursor: pointer;
      pointer-events: auto; padding: 0; margin: 0; box-shadow: 0 4px 14px rgba(0,0,0,.45);
      transition: transform .12s ease, opacity .12s ease;
    }
    .badge:hover { transform: scale(1.08); }
    .badge[data-kind="image"] { border-color: #ffb74c; }
    .badge[data-kind="audio"] { border-color: #4cc2ff; }
    .badge[data-kind="files"] { border-color: #63d68a; }
    .badge.busy { opacity: .5; cursor: progress; }
    .badge.on { display: flex; }
    .bar {
      position: fixed; left: 50%; bottom: 20px; transform: translateX(-50%);
      width: min(90vw, 360px); padding: 9px 12px 10px; border-radius: 12px;
      background: rgba(18,18,24,.96); border: 1px solid rgba(255,255,255,.14);
      color: #e9e9f0; font: 500 12px/1.35 system-ui, "Segoe UI", sans-serif;
      display: none; pointer-events: none; box-shadow: 0 8px 24px rgba(0,0,0,.45);
    }
    .bar.on { display: block; }
    .bar .brow { display: flex; justify-content: space-between; gap: 10px; margin-bottom: 6px; }
    .bar .btitle { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
    .bar .bpct { flex: none; color: #b9b9c6; }
    .bar .btrack { height: 4px; border-radius: 99px; overflow: hidden; background: rgba(255,255,255,.12); }
    .bar .bfill { height: 100%; width: 0; border-radius: inherit; background: #8b7bff; transition: width .3s ease; }
    .bar[data-state="done"] .bfill { background: #63d68a; }
    .bar[data-state="bad"] .bfill { background: #ff8585; }
    .chip {
      position: fixed; left: 50%; bottom: 78px; transform: translateX(-50%);
      max-width: min(90vw, 420px); padding: 9px 14px; border-radius: 10px;
      background: rgba(18,18,24,.96); border: 1px solid rgba(255,255,255,.14);
      color: #e9e9f0; font: 500 13px/1.35 system-ui, "Segoe UI", sans-serif;
      display: none; pointer-events: none; text-align: center;
    }
    .chip.show { display: block; }
    .chip[data-kind="good"] { border-color: rgba(125,219,163,.55); color: #b9f3cf; }
    .chip[data-kind="bad"] { border-color: rgba(255,157,157,.55); color: #ffc4c4; }
    .menu {
      position: fixed; display: none; flex-direction: column; gap: 2px;
      padding: 6px; border-radius: 12px; min-width: 132px;
      background: rgba(18,18,24,.97); border: 1px solid rgba(255,255,255,.14);
      box-shadow: 0 10px 30px rgba(0,0,0,.5); pointer-events: auto; z-index: 4;
    }
    .menu.on { display: flex; }
    .menu .item {
      display: flex; align-items: center; gap: 9px; padding: 8px 11px;
      border: 0; border-radius: 8px; background: transparent; color: #e9e9f0;
      font: 500 13px/1 system-ui, "Segoe UI", sans-serif; cursor: pointer; text-align: left;
    }
    .menu .item:hover { background: rgba(255,255,255,.1); }
    .menu .dot { width: 7px; height: 7px; border-radius: 50%; background: #8b7bff; flex: none; }
    .menu .item[data-kind="image"] .dot { background: #ffb74c; }
    .menu .item[data-kind="audio"] .dot { background: #4cc2ff; }
    .menu .item[data-kind="files"] .dot { background: #63d68a; }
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

  const chip = root.querySelector(".chip");

  const bar = document.createElement("div");
  bar.className = "bar";
  bar.innerHTML =
    '<div class="brow"><span class="btitle"></span><span class="bpct"></span></div>' +
    '<div class="btrack"><div class="bfill"></div></div>';
  root.appendChild(bar);
  const barTitle = bar.querySelector(".btitle");
  const barPct = bar.querySelector(".bpct");
  const barFill = bar.querySelector(".bfill");

  let jobsTimer = 0;
  let sawActive = false;
  let barTimer = 0;
  const isActive = (s) => s === "queued" || s === "running";

  function renderBar(jobs) {
    const active = jobs.filter((j) => isActive(j.status));
    if (active.length) {
      clearTimeout(barTimer);
      sawActive = true;
      const nums = active.map((j) => j.progress).filter((p) => typeof p === "number");
      const overall = nums.length === active.length
        ? nums.reduce((a, b) => a + b, 0) / active.length : null;
      const now = active.find((j) => j.status === "running") || active[0];
      bar.dataset.state = "run";
      barTitle.textContent = (now.item || now.title || "Downloading") +
        (active.length > 1 ? "  +" + (active.length - 1) : "");
      barPct.textContent = overall == null ? "…" : Math.round(overall * 100) + "%";
      barFill.style.width = overall == null ? "34%" : Math.round(overall * 100) + "%";
      bar.classList.add("on");
      return;
    }
    if (!sawActive) return;
    sawActive = false;
    const done = jobs.filter((j) => j.status === "done").length;
    const bad = jobs.filter((j) => j.status === "error").length;
    bar.dataset.state = bad ? "bad" : "done";
    barTitle.textContent = bad
      ? "Download finished with errors"
      : "Download complete" + (done > 1 ? " — " + done + " files" : "");
    barPct.textContent = "";
    barFill.style.width = "100%";
    bar.classList.add("on");
    barTimer = setTimeout(() => bar.classList.remove("on"), 2800);
  }

  async function jobsLoop() {
    if (!attached) return;
    clearTimeout(jobsTimer);
    let next = 4000;
    try {
      const res = await chrome.runtime.sendMessage({ type: "jobs" });
      if (res && res.ok) {
        const jobs = res.jobs || [];
        renderBar(jobs);
        next = jobs.some((j) => isActive(j.status)) ? 1000 : 4000;
      }
    } catch {
      // The background worker was reloaded; the status poll re-attaches.
    }
    if (attached) jobsTimer = setTimeout(jobsLoop, next);
  }

  function say(kind, text, hideAfter) {
    clearTimeout(say.timer);
    chip.dataset.kind = kind || "";
    chip.textContent = text || "";
    chip.classList.toggle("show", !!text);
    if (text && hideAfter) say.timer = setTimeout(() => say("", ""), hideAfter);
  }

  const httpUrl = (raw) => {
    try {
      const u = new URL(raw, location.href);
      return /^https?:$/.test(u.protocol) ? u.href : "";
    } catch {
      return "";
    }
  };

  const pathname = (href) => {
    try {
      return new URL(href).pathname;
    } catch {
      return "";
    }
  };

  const isDirectMedia = (href) => MEDIA_RE.test(pathname(href));

  function youtubeItem(href) {
    // A link to one YouTube video/track (not a channel, playlist, or search).
    let u;
    try {
      u = new URL(href);
    } catch {
      return null;
    }
    const h = u.hostname.toLowerCase();
    if (h === "youtu.be") {
      return /^\/[\w-]{5,}/.test(u.pathname) ? u.href : null;
    }
    if (h !== "youtube.com" && !h.endsWith(".youtube.com")) return null;
    if (u.pathname === "/watch") return u.searchParams.get("v") ? u.href : null;
    if (/^\/(shorts|live)\/[\w-]{5,}/.test(u.pathname)) return u.href;
    return null;
  }

  const isSongPage = (href) => {
    try {
      return new URL(href).hostname.toLowerCase() === "music.youtube.com";
    } catch {
      return false;
    }
  };

  const HEADER_SEL = "ytmusic-detail-header-renderer, ytmusic-playlist-header-renderer, " +
    "ytmusic-responsive-header-renderer, ytmusic-header-renderer";

  function playlistFor() {
    let u;
    try {
      u = new URL(location.href);
    } catch {
      return "";
    }
    if (u.hostname !== "music.youtube.com") return "";
    const list = u.searchParams.get("list");
    if (!list || !/^\/(playlist|watch)$/.test(u.pathname)) return "";
    return "https://music.youtube.com/playlist?list=" + encodeURIComponent(list);
  }

  function coverPlaylist(img) {
    // The big header cover of a playlist page stands for the whole playlist.
    const p = playlistFor();
    if (!p || !img.closest(HEADER_SEL)) return "";
    return img.getBoundingClientRect().width >= 100 ? p : "";
  }

  function formsFor(kind, url) {
    if (kind === "playlist") {
      return [
        { mode: "audio", label: "playlist", title: "Audio · all songs" },
        { mode: "everything", label: "playlist", title: "Everything" },
      ];
    }
    if (isDirectMedia(url)) return null;
    if (kind === "video") {
      return [
        { mode: "video", label: "video", title: "Video" },
        { mode: "audio", label: "audio", title: "Audio" },
        { mode: "image", label: "picture", title: "Picture" },
        { mode: "everything", label: "everything", title: "Everything" },
      ];
    }
    if (kind === "audio") {
      return [
        { mode: "audio", label: "audio", title: "Audio" },
        { mode: "image", label: "picture", title: "Picture" },
        { mode: "everything", label: "everything", title: "Everything" },
      ];
    }
    return null;
  }

  function iframeSupported(src) {
    try {
      const u = new URL(src);
      const h = u.hostname.replace(/^www\./, "").toLowerCase();
      const p = u.pathname.toLowerCase();
      if (h.endsWith("youtube.com") && p.startsWith("/embed/")) return true;
      if (h === "youtu.be") return true;
      if (h === "player.vimeo.com" && p.startsWith("/video/")) return true;
      if (h === "player.twitch.tv") return true;
      if (h.endsWith("dailymotion.com") && p.includes("/embed/")) return true;
      if (h === "streamable.com" && p.startsWith("/e/")) return true;
      if (h.endsWith("tiktok.com") && p.startsWith("/embed/")) return true;
      if (h.endsWith("instagram.com") && p.endsWith("/embed")) return true;
      return false;
    } catch {
      return false;
    }
  }

  function playerTarget(el) {
    if (el.localName === "iframe") {
      return { url: httpUrl(el.getAttribute("src") || ""), mode: "video", label: "video" };
    }
    const mode = el.localName === "audio" ? "audio" : "video";
    const candidates = [el.currentSrc, el.getAttribute("src") || ""];
    const source = el.querySelector("source[src]");
    if (source) candidates.push(source.getAttribute("src"));
    for (const raw of candidates) {
      const u = httpUrl(raw || "");
      if (u) return { url: u, mode, label: mode };
    }
    return { url: location.href, mode, label: mode };
  }

  function hoverItem(path) {
    for (const node of path) {
      if (!(node instanceof Element)) continue;
      const tag = node.localName;
      if (tag === "img") {
        const link = node.closest("a[href]");
        if (link) {
          const yt = youtubeItem(httpUrl(link.getAttribute("href") || ""));
          if (yt) return { el: link, kind: "audio", mode: "audio", url: yt, label: isSongPage(yt) ? "song" : "video" };
        }
        const pl = coverPlaylist(node);
        if (pl) return { el: node, kind: "playlist", mode: "audio", url: pl, label: "playlist" };
        const u = httpUrl(node.currentSrc || node.getAttribute("src") || "");
        if (u) return { el: node, kind: "image", mode: "image", url: u, label: "image" };
        continue;
      }
      if (tag === "video" || tag === "audio") {
        if (players.has(node)) return null;
        const t = playerTarget(node);
        if (!t.url) return null;
        return { el: node, kind: t.mode, mode: t.mode, url: t.url, label: t.label };
      }
      if (tag === "iframe") {
        if (players.has(node)) return null;
        const src = httpUrl(node.getAttribute("src") || "");
        if (!src || !iframeSupported(src)) return null;
        return { el: node, kind: "video", mode: "video", url: src, label: "video" };
      }
      if (tag === "a") {
        const u = httpUrl(node.getAttribute("href") || "");
        if (!u) continue;
        const yt = youtubeItem(u);
        if (yt) return { el: node, kind: "audio", mode: "audio", url: yt, label: isSongPage(yt) ? "song" : "video" };
        const p = pathname(u);
        if (DOC_RE.test(p)) return { el: node, kind: "files", mode: "files", url: u, label: "document" };
        if (CLIP_RE.test(p)) return { el: node, kind: "video", mode: "video", url: u, label: "video" };
        if (SOUND_RE.test(p)) return { el: node, kind: "audio", mode: "audio", url: u, label: "audio" };
        continue;
      }
    }
    return null;
  }

  const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));

  function makeBadge() {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "badge";
    b.innerHTML = ARROW;
    return b;
  }

  function place(el, badge, corner) {
    const r = el.getBoundingClientRect();
    if (!el.isConnected || r.width < 2 || r.height < 2 ||
        r.bottom < 0 || r.top > innerHeight || r.right < 0 || r.left > innerWidth) {
      badge.classList.remove("on");
      return;
    }
    let x, y;
    if (corner === "tr") {
      // Just outside the top-right corner when the viewport has room, so the
      // badge never sits on top of the picture itself.
      x = r.right + 4;
      if (x + 34 > innerWidth) x = r.right - 38;
      y = r.top + 4;
    } else {
      x = r.left + 6;
      y = r.top + 6;
    }
    badge.style.left = clamp(x, 6, innerWidth - 36) + "px";
    badge.style.top = clamp(y, 6, innerHeight - 36) + "px";
    badge.classList.add("on");
  }

  let attached = false;
  let menu = null;
  async function run(url, mode, label, badge) {
    badge.classList.add("busy");
    say("", label === "playlist"
      ? "Sending the whole playlist to Aim with Purpose…"
      : label === "everything"
        ? "Sending all formats to Aim with Purpose…"
        : "Sending this " + label + " to Aim with Purpose…");
    try {
      const res = await chrome.runtime.sendMessage({ type: "grab", url, mode });
      if (res && res.ok) say("good", "Download started — check your downloads.", 4000);
      else say("bad", (res && res.error) || "Could not start the download.", 8000);
    } catch {
      say("bad", "Could not reach the extension. Reload the page and try again.", 8000);
    }
    badge.classList.remove("busy");
  }

  const players = new Map();

  function closeMenu() {
    if (!menu) return;
    menu.panel.remove();
    menu = null;
  }

  function openMenu(badge, url, kind) {
    closeMenu();
    const forms = formsFor(kind, url);
    if (!forms) return false;
    const panel = document.createElement("div");
    panel.className = "menu";
    for (const form of forms) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "item";
      b.dataset.kind = form.mode === "image" ? "image" : form.mode === "audio" ? "audio" : form.mode === "files" ? "files" : "video";
      const dot = document.createElement("span");
      dot.className = "dot";
      const label = document.createElement("span");
      label.textContent = form.title;
      b.append(dot, label);
      b.addEventListener("click", (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        closeMenu();
        run(url, form.mode, form.label, badge);
      });
      panel.appendChild(b);
    }
    panel.style.visibility = "hidden";
    root.appendChild(panel);
    panel.classList.add("on");
    const br = badge.getBoundingClientRect();
    const pr = panel.getBoundingClientRect();
    let x = br.right + 6;
    if (x + pr.width > innerWidth - 6) x = br.left - pr.width - 6;
    let y = br.top;
    if (y + pr.height > innerHeight - 6) y = innerHeight - pr.height - 6;
    panel.style.left = clamp(x, 6, innerWidth - pr.width - 6) + "px";
    panel.style.top = clamp(y, 6, innerHeight - pr.height - 6) + "px";
    panel.style.visibility = "";
    menu = { panel, badge, url, kind };
    return true;
  }

  function scanPlayers() {
    const found = [];
    for (const el of document.querySelectorAll("video, audio, iframe")) {
      if (!el.isConnected) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) continue;
      if (el.localName === "iframe") {
        if (!iframeSupported(el.getAttribute("src") || "")) continue;
        if (r.width < PLAYER_MIN_W || r.height < PLAYER_MIN_H) continue;
      } else if (el.localName === "audio") {
        if (r.width < AUDIO_MIN_W) continue;
      } else if (r.width < PLAYER_MIN_W || r.height < PLAYER_MIN_H) {
        continue;
      }
      found.push(el);
    }
    found.sort((a, b) => {
      const ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
      return rb.width * rb.height - ra.width * ra.height;
    });
    const keep = new Set(found.slice(0, MAX_PLAYERS));
    for (const [el, badge] of players) {
      if (!keep.has(el) || !el.isConnected) {
        badge.remove();
        players.delete(el);
      }
    }
    for (const el of keep) {
      let badge = players.get(el);
      if (!badge) {
        badge = makeBadge();
        badge.classList.add("player");
        badge.addEventListener("click", (ev) => {
          ev.preventDefault();
          ev.stopPropagation();
          const now = playerTarget(el);
          if (!now.url) return;
          if (menu && menu.badge === badge) {
            closeMenu();
            return;
          }
          if (openMenu(badge, now.url, now.mode)) return;
          run(now.url, now.mode, now.label, badge);
        });
        badge.addEventListener("mouseenter", () => clearTimeout(hideTimer));
        root.appendChild(badge);
        players.set(el, badge);
      }
      const t = playerTarget(el);
      badge.dataset.kind = t.mode;
      badge.title = "Download this " + t.label + " with Aim with Purpose";
      place(el, badge, "tl");
    }
    return found.length;
  }

  const hoverBadge = makeBadge();
  hoverBadge.classList.add("hover");
  root.appendChild(hoverBadge);

  let current = null;
  let hideTimer = 0;

  function showHover(item) {
    closeMenu();
    current = item;
    hoverBadge.dataset.kind = item.kind;
    hoverBadge.title = "Download this " + item.label + " with Aim with Purpose";
    place(item.el, hoverBadge, "tr");
  }

  function scheduleHide(ms) {
    clearTimeout(hideTimer);
    hideTimer = setTimeout(() => {
      current = null;
      hoverBadge.classList.remove("on");
    }, ms == null ? 220 : ms);
  }

  hoverBadge.addEventListener("click", (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    if (!current) return;
    if (menu && menu.badge === hoverBadge) {
      closeMenu();
      return;
    }
    if (openMenu(hoverBadge, current.url, current.kind)) return;
    run(current.url, current.mode, current.label, hoverBadge);
  });
  hoverBadge.addEventListener("mouseenter", () => clearTimeout(hideTimer));
  hoverBadge.addEventListener("mouseleave", () => scheduleHide(150));

  document.addEventListener("mousedown", (e) => {
    if (!menu) return;
    const path = e.composedPath ? e.composedPath() : [e.target];
    if (!path.includes(host)) closeMenu();
  }, true);

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && menu) closeMenu();
  }, true);

  document.addEventListener("mouseover", (e) => {
    if (!attached) return;
    const path = e.composedPath ? e.composedPath() : [e.target];
    if (path.includes(host)) return;
    const item = hoverItem(path);
    if (item) {
      clearTimeout(hideTimer);
      showHover(item);
    } else if (current) {
      scheduleHide();
    }
  }, true);

  document.addEventListener("mouseout", (e) => {
    if (!attached) return;
    const to = e.relatedTarget;
    if (to === host || (to && host.contains(to))) {
      clearTimeout(hideTimer);
      return;
    }
    if (current && !menu) scheduleHide();
  }, true);

  let frame = 0;
  function reposition() {
    if (!attached || frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      if (menu) closeMenu();
      if (current) place(current.el, hoverBadge, "tr");
      for (const [el, badge] of players) place(el, badge, "tl");
    });
  }
  addEventListener("scroll", reposition, true);
  addEventListener("resize", reposition);

  let scanTimer = 0;
  const mutation = new MutationObserver(() => {
    clearTimeout(scanTimer);
    scanTimer = setTimeout(scanPlayers, 400);
  });

  function attach() {
    if (attached) return;
    attached = true;
    document.documentElement.appendChild(host);
    scanPlayers();
    if (document.body) {
      mutation.observe(document.body, { childList: true, subtree: true });
    }
    jobsLoop();
  }

  function detach() {
    if (!attached) return;
    attached = false;
    closeMenu();
    mutation.disconnect();
    clearTimeout(scanTimer);
    clearTimeout(jobsTimer);
    clearTimeout(barTimer);
    sawActive = false;
    bar.classList.remove("on");
    current = null;
    hoverBadge.classList.remove("on");
    for (const [, badge] of players) badge.remove();
    players.clear();
    say("", "");
    host.remove();
  }

  async function appRunning() {
    try {
      const res = await chrome.runtime.sendMessage({ type: "status" });
      return !!(res && res.running);
    } catch {
      return null; // extension was turned off
    }
  }

  async function poll() {
    const running = await appRunning();
    if (running === null) {
      clearInterval(pollTimer);
      detach();
    } else if (running) {
      attach();
    } else {
      detach();
    }
  }

  const pollTimer = setInterval(poll, 8000);
  poll();
})();
