#!/usr/bin/env python3
"""
Aim with Purpose - local social video downloader (Flask + yt-dlp).

Setup:
    pip install flask yt-dlp
    (ffmpeg recommended: merges video + audio, and is required for MP3/M4A)

Run:
    python app.py
It opens http://127.0.0.1:5000 in your browser.

Supported sites are listed in SITES below (add more any time).
Only download content you own or have permission to save.
"""

import base64
import ipaddress
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import urllib.request
import webbrowser
import zipfile
from contextlib import contextmanager
from urllib.parse import urlparse

from flask import Flask, jsonify, request, send_file

try:
    import websocket
except ImportError:
    websocket = None

try:
    from yt_dlp import YoutubeDL
except ImportError:
    raise SystemExit("yt-dlp is not installed. Run: pip install yt-dlp")

app = Flask(__name__)

CSP = (
    "default-src 'none'; img-src data:; style-src 'unsafe-inline'; "
    "script-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)


@app.after_request
def security_headers(response):
    response.headers.setdefault("Content-Security-Policy", CSP)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


TRUSTED_HOSTS = {"127.0.0.1", "localhost", "::1"}


@app.before_request
def reject_untrusted_host():
    # Host validation blocks DNS-rebinding pages from reaching this local API.
    host = (request.host or "").lower()
    if host.startswith("["):
        name = host[1:host.find("]")] if "]" in host else ""
    else:
        name = host.rsplit(":", 1)[0] if ":" in host else host
    if name not in TRUSTED_HOSTS:
        return jsonify(error="Forbidden host"), 403

PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Aim with Purpose</title>
<style>
  * { box-sizing: border-box; }
  body {
    margin: 0; min-height: 100vh; min-height: 100dvh; display: grid; place-items: center; padding: 84px clamp(12px, 3vw, 32px) 2.5rem;
    color: #f4f4f6; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    background:
      radial-gradient(900px 520px at 50% -10%, #2c2c33 0%, transparent 62%),
      radial-gradient(700px 420px at 105% 110%, #1c1c22 0%, transparent 60%),
      #050506;
  }
  .stack { width: 100%; max-width: 480px; display: grid; gap: 22px;
           grid-template-areas: "title" "card" "works" "note"; }
  .stack > main { grid-area: card; }
  .title { grid-area: title; }
  .works { grid-area: works; }
  .note { grid-area: note; }
  .logo { position: absolute; top: 22px; left: 26px; width: 52px; height: auto; }

  .ico { width: 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 1.8;
         stroke-linecap: round; stroke-linejoin: round; flex: none; }
  button { font: inherit; cursor: pointer; }
  button:disabled { opacity: .55; cursor: wait; }
  button:focus-visible, select:focus-visible { outline: 2px solid #fff; outline-offset: 2px; }
  [hidden] { display: none !important; }

  /* glossy black surfaces */
  .card {
    position: relative; padding: clamp(16px, 4vw, 22px); border-radius: 26px; overflow: hidden;
    background: linear-gradient(160deg, #2a2a30 0%, #111115 42%, #060607 100%);
    border: 1px solid rgba(255,255,255,.09);
    box-shadow: inset 0 1px 0 rgba(255,255,255,.22), inset 0 -1px 0 rgba(0,0,0,.6), 0 40px 90px rgba(0,0,0,.85);
  }
  .card::before {
    content: ""; position: absolute; inset: 0 0 auto 0; height: 40%; pointer-events: none;
    background: linear-gradient(180deg, rgba(255,255,255,.10), rgba(255,255,255,0));
  }
  .card > * { position: relative; }
  .card > * + * { margin-top: 14px; }

  .inset {
    background: linear-gradient(180deg, #040405, #101013);
    border: 1px solid rgba(255,255,255,.08);
    box-shadow: inset 0 2px 8px rgba(0,0,0,.75), 0 1px 0 rgba(255,255,255,.07);
  }
  .gloss {
    background: linear-gradient(180deg, #2a2a30, #0e0e11);
    border: 1px solid rgba(255,255,255,.09);
    box-shadow: inset 0 1px 0 rgba(255,255,255,.16), 0 4px 12px rgba(0,0,0,.45);
  }

  /* link field */
  .field { display: flex; align-items: center; gap: 8px; min-height: 56px; padding: 6px 7px 6px 16px; border-radius: 18px; color: #9b9ba6; }
  .field:focus-within { border-color: rgba(255,255,255,.38); color: #fff; }
  textarea#url {
    flex: 1; min-width: 0; height: 24px; max-height: 96px; resize: none; padding: 0; margin: 0;
    background: none; border: 0; outline: 0; color: #fff; font: inherit; font-size: 15px; line-height: 24px;
  }
  textarea#url::placeholder { color: #80808a; }
  .tag { flex: none; max-width: 40%; padding: 4px 9px; border-radius: 999px; font-size: 11.5px; white-space: nowrap;
         overflow: hidden; text-overflow: ellipsis; color: #09090b; background: #fff; }
  .tag.bad { color: #ff9a9a; background: rgba(255,90,90,.14); }
  .dark {
    display: grid; place-items: center; width: 40px; height: 40px; flex: none; border-radius: 13px; color: #e8e8ec;
    background: linear-gradient(180deg, #44444c, #18181c);
    border: 1px solid rgba(255,255,255,.12);
    box-shadow: inset 0 1px 0 rgba(255,255,255,.22), 0 4px 12px rgba(0,0,0,.5);
  }
  .dark:hover { background: linear-gradient(180deg, #55555e, #202026); }

  /* video / audio switch */
  .seg { display: grid; grid-template-columns: 1fr 1fr; gap: 4px; padding: 4px; border-radius: 18px; }
  .seg button { display: flex; align-items: center; justify-content: center; gap: 8px; height: 42px;
                border: 0; border-radius: 14px; background: none; color: #9b9ba6; font-size: 14px; }
  .seg button[aria-pressed="true"] { background: #fff; color: #09090b; font-weight: 600; }

  /* quality + extras */
  .chips { display: flex; gap: 8px; }
  .chip {
    flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 5px;
    height: 58px; border-radius: 16px; color: #c9c9d0; font-size: 12px; letter-spacing: .02em;
  }
  .chip[aria-pressed="true"] { color: #09090b; background: #fff; border-color: #fff; box-shadow: none; }
  .label { display: flex; align-items: center; gap: 8px; margin: 2px 2px -6px; font-size: 11.5px; color: #8a8a95; }
  .label .ico { width: 14px; height: 14px; }

  /* preview */
  .preview { display: none; gap: 14px; align-items: center; padding: 12px; border-radius: 18px;
             background: linear-gradient(180deg, rgba(255,255,255,.07), rgba(255,255,255,.02));
             border: 1px solid rgba(255,255,255,.08); box-shadow: inset 0 1px 0 rgba(255,255,255,.08); }
  .preview.show { display: flex; }
  .thumb { width: 64px; height: 86px; border-radius: 12px; object-fit: cover; background: #0c0c0f; flex: none; }
  .meta { display: grid; gap: 9px; min-width: 0; font-size: 14px; color: #d8d8de; }
  .meta div { display: flex; align-items: center; gap: 9px; min-width: 0; }
  .meta span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .meta .ico { width: 17px; height: 17px; color: #8d8d98; }

  /* action row */
  .row { display: flex; gap: 10px; }
  .sel { position: relative; display: flex; align-items: center; width: 148px; flex: none; color: #c9c9d0; }
  .sel .ico { position: absolute; left: 14px; pointer-events: none; }
  select { appearance: none; -webkit-appearance: none; width: 100%; height: 54px; padding: 0 10px 0 42px;
           border-radius: 18px; color: #f0f0f3; font-size: 14px; }
  option { background: #121215; color: #fff; }
  .go { flex: 1; height: 54px; display: flex; align-items: center; justify-content: center; gap: 10px;
        border: 0; border-radius: 18px; font-size: 16px; font-weight: 600; color: #09090b; background: #fff; }
  .go:hover:not(:disabled) { background: #e9e9ec; }
  .paste { padding: 12px 14px; border-radius: 18px; }
  .paste[hidden] { display: none; }
  .paste .hint { margin-bottom: 6px; font-size: 12.5px; line-height: 1.4; color: #8a8a95; }
  .paste textarea { display: block; width: 100%; height: 72px; resize: vertical; padding: 0; border: 0; outline: 0;
                    background: transparent; color: #f0f0f3; font: 12.5px/1.5 ui-monospace, Consolas, monospace;
                    overflow-wrap: anywhere; }
  .paste textarea::placeholder { color: #80808a; }
  .pasteRow { display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px; }
  .pasteRow button { height: 34px; padding: 0 14px; border: 0; border-radius: 11px; font-size: 13px; font-weight: 600; cursor: pointer; }
  #pasteCancel { color: #d0d0d6; background: #1c1c22; }
  #pasteLoad { color: #09090b; background: #fff; }

  #status { display: flex; align-items: center; gap: 8px; min-height: 22px; font-size: 13.5px; color: #9b9ba6; }
  #status.ok { color: #7ee0a1; }
  #status.err { color: #ff8585; }
  #status .ico { width: 17px; height: 17px; }
  .spin { animation: spin .9s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }

  /* supported sites: plain text, grouped */
  .works { font-size: 13px; color: #8d8d98; }
  .works .lead { display: block; margin-bottom: 14px; font-size: 12px; letter-spacing: .08em; text-transform: uppercase; color: #c9c9d0; }
  .grp { margin-bottom: 16px; }
  .grp h3 { margin: 0 0 6px; font-size: 11.5px; font-weight: 500; color: #8a8a95; }
  .grp div { display: grid; grid-template-columns: repeat(auto-fill, minmax(104px, 1fr)); gap: 4px 10px; }
  .s { line-height: 1.7; }
  .s.on { color: #fff; font-weight: 600; }

  .note { display: flex; align-items: center; justify-content: center; gap: 7px; font-size: 11px; color: #8a8a95; }
  .note .ico { width: 14px; height: 14px; }

  /* centered, highlighted title */
  .title { margin: 0 0 4px; text-align: center; font-size: clamp(30px, 6.4vw, 46px); line-height: 1.15;
           font-weight: 700; letter-spacing: -.02em; color: #f4f4f6; }
  .hl { position: relative; display: inline-block; isolation: isolate; padding: 0 .3em; margin-left: .04em;
        color: #09090b; animation: ink .8s .55s both; }
  .hl::before { content: ""; position: absolute; inset: .04em 0 .02em; z-index: -1; border-radius: .22em;
                background: #fff; transform-origin: left center; animation: wipe .8s .55s cubic-bezier(.7, 0, .2, 1) both; }
  @keyframes wipe { from { transform: scaleX(0); } to { transform: scaleX(1); } }
  @keyframes ink { 0%, 50% { color: #f4f4f6; } 70%, 100% { color: #09090b; } }

  /* motion */
  .rise { animation: rise .75s cubic-bezier(.2, .7, .2, 1) both; animation-delay: var(--d, 0s); }
  @keyframes rise { from { opacity: 0; transform: translateY(16px); } to { opacity: 1; transform: none; } }
  .preview.show { animation: pop .35s ease both; }
  @keyframes pop { from { opacity: 0; transform: translateY(6px) scale(.98); } to { opacity: 1; transform: none; } }
  button { transition: transform .12s ease, background-color .15s ease, color .15s ease; }
  button:active:not(:disabled) { transform: scale(.97); }
  .s { transition: color .2s ease; }

  @media (min-width: 900px) {
    .stack { max-width: 880px; grid-template-columns: minmax(0, 480px) minmax(0, 1fr); column-gap: 56px;
             grid-template-areas: "title title" "card works" "note works"; align-items: start; }
    .works { padding-top: 6px; }
  }
  @media (max-width: 380px) {
    .chip { height: 52px; font-size: 11px; }
    .sel { width: 124px; }
    .logo { width: 44px; left: 18px; top: 18px; }
  }
  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; transition: none !important; } }
</style>
</head>
<body>
<svg width="0" height="0" style="position:absolute" aria-hidden="true">
  <defs>
    <symbol id="i-globe" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></symbol>
    <symbol id="i-link" viewBox="0 0 24 24"><path d="M10 13a5 5 0 0 0 7.07 0l3-3a5 5 0 0 0-7.07-7.07l-1.5 1.5"/><path d="M14 11a5 5 0 0 0-7.07 0l-3 3a5 5 0 0 0 7.07 7.07l1.5-1.5"/></symbol>
    <symbol id="i-arrow" viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></symbol>
    <symbol id="i-clip" viewBox="0 0 24 24"><rect x="8" y="3" width="8" height="4" rx="1"/><path d="M8 5H6a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2"/></symbol>
    <symbol id="i-download" viewBox="0 0 24 24"><path d="M12 3v12M7 10l5 5 5-5M4 21h16"/></symbol>
    <symbol id="i-film" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M7 3v18M17 3v18M3 8h4M3 12h18M3 16h4M17 8h4M17 16h4"/></symbol>
    <symbol id="i-music" viewBox="0 0 24 24"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></symbol>
    <symbol id="i-sparkles" viewBox="0 0 24 24"><path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 17v4M17 19h4"/></symbol>
    <symbol id="i-monitor" viewBox="0 0 24 24"><rect x="2" y="3" width="20" height="14" rx="2"/><path d="M8 21h8M12 17v4"/></symbol>
    <symbol id="i-phone" viewBox="0 0 24 24"><rect x="6" y="2" width="12" height="20" rx="2"/><path d="M11 18h2"/></symbol>
    <symbol id="i-image" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="M21 15l-5-5L5 21"/></symbol>
    <symbol id="i-cc" viewBox="0 0 24 24"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M7 11h4M13 11h4M7 15h2M12 15h5"/></symbol>
    <symbol id="i-text" viewBox="0 0 24 24"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M9 13h6M9 17h6"/></symbol>
    <symbol id="i-clock" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></symbol>
    <symbol id="i-user" viewBox="0 0 24 24"><circle cx="12" cy="8" r="4"/><path d="M4 21a8 8 0 0 1 16 0"/></symbol>
    <symbol id="i-layers" viewBox="0 0 24 24"><path d="M12 3 2 8l10 5 10-5-10-5z"/><path d="M2 13l10 5 10-5"/></symbol>
    <symbol id="i-key" viewBox="0 0 24 24"><circle cx="8" cy="15" r="4"/><path d="M10.85 12.15 21 2M18 5l3 3M15 8l2 2"/></symbol>
    <symbol id="i-check" viewBox="0 0 24 24"><path d="M5 12l5 5L20 7"/></symbol>
    <symbol id="i-alert" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16h.01"/></symbol>
    <symbol id="i-loader" viewBox="0 0 24 24"><path d="M12 3a9 9 0 1 0 9 9"/></symbol>
    <symbol id="i-info" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></symbol>
  </defs>
</svg>

<svg class="logo" viewBox="62 32 256 246" role="img" aria-label="ffrizzy">
  <title>ffrizzy</title>
  <g transform="translate(76.0 46)" fill="none" stroke="#FFFFFF" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"><path d="M7 121 V45 A38 38 0 0 1 45 7 H63"/><path d="M94 121 V45 A38 38 0 0 1 132 7 H150"/><path d="M169 93 A28 28 0 0 1 197 65 H221"/></g>
  <path transform="translate(105.6 252)" d="M19.836 -24.128H14.5V0.0H4.582V-24.128H0.986V-32.364H4.582V-33.292Q4.582 -39.266 8.004 -42.369Q11.426 -45.472 18.038 -45.472Q19.14 -45.472 19.662 -45.414V-37.004Q16.82 -37.178 15.66 -36.192Q14.5 -35.206 14.5 -32.654V-32.364H19.836Z M39.216 -24.128H33.88V0.0H23.962V-24.128H20.366V-32.364H23.962V-33.292Q23.962 -39.266 27.384 -42.369Q30.806 -45.472 37.418 -45.472Q38.52 -45.472 39.042 -45.414V-37.004Q36.2 -37.178 35.04 -36.192Q33.88 -35.206 33.88 -32.654V-32.364H39.216Z M62.424 -32.712V-22.214H59.698Q55.986 -22.214 54.13 -20.619Q52.274 -19.024 52.274 -15.022V0.0H42.356V-32.364H52.274V-26.97Q54.014 -29.638 56.624 -31.175Q59.234 -32.712 62.424 -32.712Z M64.752 -41.064Q64.752 -43.384 66.405 -44.921Q68.058 -46.458 70.668 -46.458Q73.22 -46.458 74.873 -44.921Q76.526 -43.384 76.526 -41.064Q76.526 -38.802 74.873 -37.265Q73.22 -35.728 70.668 -35.728Q68.058 -35.728 66.405 -37.265Q64.752 -38.802 64.752 -41.064ZM75.598 -32.364V0.0H65.68V-32.364Z M90.57 -8.178H104.606V0.0H79.492V-7.888L92.948 -24.186H79.608V-32.364H104.316V-24.476Z M117.838 -8.178H131.874V0.0H106.76V-7.888L120.216 -24.186H106.876V-32.364H131.584V-24.476Z M168.886 -32.364 148.586 15.37H137.914L145.338 -1.102L132.172 -32.364H143.25L150.732 -12.122L158.156 -32.364Z" fill="#FFFFFF"/>
</svg>

<div class="stack">
<h1 class="title rise"><span>Aim with</span> <span class="hl">Purpose</span></h1>
<main class="card rise" style="--d:.15s">
  <div class="field inset">
    <svg class="ico" aria-hidden="true"><use href="#i-link"/></svg>
    <textarea id="url" rows="1" placeholder="Paste a link" autocomplete="off" spellcheck="false" aria-label="Video links, one per line"></textarea>
    <span id="tag" class="tag" hidden></span>
    <button id="paste" class="dark" aria-label="Paste" title="Paste"><svg class="ico" aria-hidden="true"><use href="#i-clip"/></svg></button>
    <button id="fetch" class="dark" aria-label="Preview" title="Preview"><svg class="ico" aria-hidden="true"><use href="#i-arrow"/></svg></button>
  </div>

  <div id="preview" class="preview">
    <img id="thumb" class="thumb" alt="">
    <div class="meta">
      <div title="Site"><svg class="ico" aria-hidden="true"><use href="#i-globe"/></svg><span id="site"></span></div>
      <div title="Account"><svg class="ico" aria-hidden="true"><use href="#i-user"/></svg><span id="who"></span></div>
      <div title="Length"><svg class="ico" aria-hidden="true"><use href="#i-clock"/></svg><span id="dur"></span></div>
      <div id="cntRow" title="Videos in post" hidden><svg class="ico" aria-hidden="true"><use href="#i-layers"/></svg><span id="cnt"></span></div>
    </div>
  </div>

  <div class="seg inset" role="group" aria-label="Type">
    <button id="mVideo" aria-pressed="true"><svg class="ico" aria-hidden="true"><use href="#i-film"/></svg>Video</button>
    <button id="mAudio" aria-pressed="false"><svg class="ico" aria-hidden="true"><use href="#i-music"/></svg>Audio</button>
  </div>

  <div id="qVideo" class="chips" role="group" aria-label="Video quality">
    <button class="chip gloss" data-q="best" aria-pressed="true" title="Best available"><svg class="ico" aria-hidden="true"><use href="#i-sparkles"/></svg>Best</button>
    <button class="chip gloss" data-q="1080" aria-pressed="false" title="1080p"><svg class="ico" aria-hidden="true"><use href="#i-monitor"/></svg>1080</button>
    <button class="chip gloss" data-q="720" aria-pressed="false" title="720p"><svg class="ico" aria-hidden="true"><use href="#i-monitor"/></svg>720</button>
    <button class="chip gloss" data-q="480" aria-pressed="false" title="480p"><svg class="ico" aria-hidden="true"><use href="#i-phone"/></svg>480</button>
    <button class="chip gloss" data-q="360" aria-pressed="false" title="360p, smallest"><svg class="ico" aria-hidden="true"><use href="#i-phone"/></svg>360</button>
  </div>
  <div id="qAudio" class="chips" role="group" aria-label="Audio format" hidden>
    <button class="chip gloss" data-q="mp3" aria-pressed="true" title="MP3, works everywhere"><svg class="ico" aria-hidden="true"><use href="#i-music"/></svg>MP3</button>
    <button class="chip gloss" data-q="m4a" aria-pressed="false" title="M4A, better quality"><svg class="ico" aria-hidden="true"><use href="#i-music"/></svg>M4A</button>
  </div>

  <div class="chips" role="group" aria-label="Extras">
    <button class="chip gloss" data-x="cover" aria-pressed="false" title="Also save the cover image"><svg class="ico" aria-hidden="true"><use href="#i-image"/></svg>Cover</button>
    <button class="chip gloss" data-x="subs" aria-pressed="false" title="Also save subtitles when available"><svg class="ico" aria-hidden="true"><use href="#i-cc"/></svg>Subs</button>
    <button class="chip gloss" data-x="text" aria-pressed="false" title="Also save the caption text"><svg class="ico" aria-hidden="true"><use href="#i-text"/></svg>Caption</button>
  </div>

  <div class="row">
    <label class="sel" title="Sign in once in a private Edge window, reuse a browser you're logged in to, load a cookies.txt export, or paste a DevTools Cookie header">
      <svg class="ico" aria-hidden="true"><use href="#i-key"/></svg>
      <select id="browser" class="gloss" aria-label="Browser cookies">
        <option value="">Off</option>
        <option value="edge" id="edgeOpt">Edge (auto)</option>
        <option value="chrome">Chrome</option>
        <option value="firefox">Firefox</option>
        <option value="edge-manual">Edge (cookies)</option>
        <option value="safari">Safari</option>
        <option value="file" id="fileOpt">cookies.txt</option>
        <option value="paste" id="pasteOpt">Paste…</option>
      </select>
    </label>
    <input type="file" id="cookiesFile" accept=".txt,text/plain" hidden>
    <button id="go" class="go"><svg class="ico" aria-hidden="true"><use href="#i-download"/></svg>Download</button>
  </div>

  <div id="pasteBox" class="paste gloss" hidden>
    <div class="hint">Paste the <b>Cookie</b> request header from DevTools (Network → the page request → Request Headers), or cookies.txt text.</div>
    <textarea id="pasteText" rows="3" spellcheck="false" placeholder="Cookie: sessionid=…; csrftoken=…"></textarea>
    <div class="pasteRow">
      <button id="pasteCancel" type="button">Cancel</button>
      <button id="pasteLoad" type="button">Load cookies</button>
    </div>
  </div>

  <div id="status" role="status"></div>
</main>

<section class="works rise" style="--d:.3s"><span class="lead">Works with</span><div id="sites"></div></section>

<div class="note rise" style="--d:.4s"><svg class="ico" aria-hidden="true"><use href="#i-info"/></svg>Only save content you own or have permission to use</div>
</div>

<script>
const $ = id => document.getElementById(id);
let mode = 'video', quality = 'best', sites = [], groups = [];
const extras = {cover: false, subs: false, text: false};

/*API*/
async function api(path, body) {
  const res = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  if (!res.ok) {
    const d = await res.json().catch(() => ({}));
    throw new Error(d.error || 'Something went wrong');
  }
  return res;
}
const apiSites = async () => (await fetch('/sites')).json();
const apiInfo = async b => (await api('/info', b)).json();
const apiDownload = async b => {
  const res = await api('/download', b);
  const m = /filename="?([^";]+)"?/.exec(res.headers.get('Content-Disposition') || '');
  return {name: m ? m[1] : 'video.mp4', blob: await res.blob()};
};
const saveBlob = (blob, name) => {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob); a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
};
/*END_API*/

const getLinks = () => $('url').value.split(/\s+/).filter(Boolean);
const fmt = s => { if (!s) return '–'; s = Math.round(s); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
const busy = on => { $('go').disabled = on; $('fetch').disabled = on; };
let cookies = '', cookieSource = '', edgeTimer = null;
const browserValue = () => {
  const v = $('browser').value;
  if (v === 'edge-manual') return 'edge';
  return ['file', 'paste', 'edge'].includes(v) ? '' : v;
};
const opts = url => ({url, browser: browserValue(), quality, extras, cookies});

function setStatus(kind, msg) {
  const el = $('status');
  el.className = kind || '';
  el.textContent = '';
  if (!kind) return;
  const icon = {busy: 'i-loader', ok: 'i-check', err: 'i-alert', hint: 'i-info'}[kind];
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'ico' + (kind === 'busy' ? ' spin' : ''));
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', '#' + icon);
  svg.appendChild(use);
  const span = document.createElement('span');
  span.textContent = msg;
  el.append(svg, span);
}

function siteOf(link) {
  let host;
  try { host = new URL(/^https?:\/\//i.test(link) ? link : 'https://' + link).hostname.toLowerCase(); }
  catch { return null; }
  const hit = sites.find(s => s.domains.some(d => host === d || host.endsWith('.' + d)));
  return hit ? hit.name : null;
}

function renderSites() {
  const box = $('sites');
  box.textContent = '';
  groups.forEach(g => {
    const wrap = document.createElement('div');
    wrap.className = 'grp';
    const h = document.createElement('h3');
    h.textContent = g.group;
    const list = document.createElement('div');
    g.sites.forEach(x => {
      const el = document.createElement('span');
      el.className = 's'; el.dataset.name = x.name; el.textContent = x.name;
      list.appendChild(el);
    });
    wrap.append(h, list);
    box.appendChild(wrap);
  });
}

function updateTag() {
  const links = getLinks(), tag = $('tag');
  const ta = $('url');
  ta.style.height = '24px';
  ta.style.height = Math.min(ta.scrollHeight, 96) + 'px';
  document.querySelectorAll('.s').forEach(s => s.classList.remove('on'));
  if (!links.length) { tag.hidden = true; return; }
  const name = siteOf(links[0]);
  tag.hidden = false;
  tag.className = 'tag' + (name ? '' : ' bad');
  tag.textContent = (name || 'Not supported') + (links.length > 1 ? ' ×' + links.length : '');
  if (name) { const chip = document.querySelector('.s[data-name="' + name + '"]'); if (chip) chip.classList.add('on'); }
}

async function preview() {
  const links = getLinks();
  if (!links.length) return setStatus('err', 'Paste a link');
  busy(true); setStatus('busy', 'Looking…');
  try {
    const d = await apiInfo(opts(links[0]));
    if (d.thumb) { $('thumb').src = d.thumb; $('thumb').style.visibility = 'visible'; }
    else { $('thumb').removeAttribute('src'); $('thumb').style.visibility = 'hidden'; }
    $('site').textContent = d.site || '–';
    $('who').textContent = d.uploader || '–';
    $('dur').textContent = fmt(d.duration);
    $('cnt').textContent = d.count + ' videos';
    $('cntRow').hidden = !(d.count > 1);
    $('preview').classList.add('show');
    setStatus('');
  } catch (e) { setStatus('err', e.message); }
  finally { busy(false); }
}

async function save() {
  const links = getLinks();
  if (!links.length) return setStatus('err', 'Paste a link');
  busy(true);
  let done = 0, lastName = '', firstErr = '';
  for (let i = 0; i < links.length; i++) {
    setStatus('busy', links.length > 1 ? 'Downloading ' + (i + 1) + '/' + links.length + '…' : 'Downloading…');
    try {
      const {name, blob} = await apiDownload(opts(links[i]));
      saveBlob(blob, name); done++; lastName = name;
    } catch (e) { if (!firstErr) firstErr = e.message; }
  }
  const failed = links.length - done;
  if (!failed) setStatus('ok', done > 1 ? done + ' files saved' : lastName);
  else if (done) setStatus('err', done + ' saved, ' + failed + ' failed. ' + firstErr);
  else setStatus('err', firstErr);
  busy(false);
}

function setMode(m) {
  mode = m;
  $('mVideo').setAttribute('aria-pressed', m === 'video');
  $('mAudio').setAttribute('aria-pressed', m === 'audio');
  $('qVideo').hidden = m !== 'video';
  $('qAudio').hidden = m !== 'audio';
  pick(m === 'video' ? 'best' : 'mp3');
}
function pick(q) {
  quality = q;
  document.querySelectorAll('[data-q]').forEach(c => c.setAttribute('aria-pressed', c.dataset.q === q));
}

$('mVideo').addEventListener('click', () => setMode('video'));
$('mAudio').addEventListener('click', () => setMode('audio'));
document.querySelectorAll('[data-q]').forEach(c => c.addEventListener('click', () => pick(c.dataset.q)));
document.querySelectorAll('[data-x]').forEach(c => c.addEventListener('click', () => {
  const k = c.dataset.x; extras[k] = !extras[k];
  c.setAttribute('aria-pressed', extras[k]);
}));
$('fetch').addEventListener('click', preview);
$('go').addEventListener('click', save);
const resetCookieLabels = () => {
  $('fileOpt').textContent = 'cookies.txt';
  $('pasteOpt').textContent = 'Paste…';
  $('edgeOpt').textContent = 'Edge (auto)';
};
const cancelEdge = async () => {
  if (edgeTimer) { clearInterval(edgeTimer); edgeTimer = null; }
  try {
    await fetch('/edge/cancel', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: '{}'});
  } catch {}
};
const edgeFail = msg => {
  cookies = ''; cookieSource = ''; resetCookieLabels();
  $('browser').value = '';
  setStatus('err', msg || 'Edge sign-in failed');
};
const startEdge = async () => {
  setStatus('busy', 'Opening Edge… sign in there');
  try {
    const r = await fetch('/edge/start', {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({url: getLinks()[0] || ''})});
    const d = await r.json().catch(() => ({}));
    if (!r.ok && r.status !== 409) throw new Error(d.error || 'Could not open Edge');
  } catch (e) { edgeFail(e.message); return; }
  const deadline = Date.now() + 200000;
  setStatus('busy', 'Waiting for sign-in in Edge…');
  edgeTimer = setInterval(async () => {
    if (Date.now() > deadline) { cancelEdge(); return edgeFail('Edge sign-in timed out'); }
    try {
      const d = await (await fetch('/edge/status')).json();
      if (d.phase === 'ready' && d.cookies) {
        clearInterval(edgeTimer); edgeTimer = null;
        cookies = d.cookies; cookieSource = 'edge';
        $('edgeOpt').textContent = 'Edge ✓';
        $('browser').value = 'edge';
        setStatus('ok', 'Cookies loaded from Edge');
      } else if (d.phase === 'error' || d.phase === 'idle') {
        clearInterval(edgeTimer); edgeTimer = null;
        edgeFail(d.phase === 'error' ? d.error : 'Edge sign-in stopped. Try again');
      }
    } catch {}
  }, 2000);
};
$('browser').addEventListener('change', () => {
  const b = $('browser').value;
  $('pasteBox').hidden = true;
  if (b !== 'edge' && edgeTimer) cancelEdge();
  if (b === 'file') { $('cookiesFile').click(); return; }
  if (b === 'paste') { $('pasteBox').hidden = false; $('pasteText').focus(); return; }
  cookies = ''; cookieSource = ''; $('cookiesFile').value = '';
  resetCookieLabels();
  if (b === 'edge') { startEdge(); return; }
  if (b === 'chrome' || b === 'edge-manual') setStatus('hint', 'Windows blocks reading this browser. Use Edge (auto), paste, or Firefox');
  else setStatus('');
});
$('cookiesFile').addEventListener('cancel', () => { $('browser').value = cookieSource; });
$('cookiesFile').addEventListener('change', async () => {
  const f = $('cookiesFile').files[0];
  if (!f) { $('browser').value = cookieSource; return; }
  const bad = msg => {
    cookies = ''; cookieSource = ''; $('browser').value = ''; $('cookiesFile').value = '';
    resetCookieLabels();
    setStatus('err', msg);
  };
  if (f.size > 2000000) return bad('Cookies file is too large');
  let text;
  try { text = await f.text(); } catch { return bad("Couldn't read that file"); }
  const first = text.trim().split('\n', 1)[0].toLowerCase();
  if (!first.includes('netscape') && !first.includes('http cookie file')) return bad('Not a Netscape cookies.txt file');
  cookies = text; cookieSource = 'file';
  resetCookieLabels();
  $('fileOpt').textContent = 'cookies.txt ✓';
  $('cookiesFile').value = '';
  $('browser').value = 'file';
  setStatus('ok', 'Cookies loaded');
});
$('pasteCancel').addEventListener('click', () => {
  $('pasteBox').hidden = true;
  $('browser').value = cookieSource;
  setStatus('');
});
$('pasteLoad').addEventListener('click', () => {
  const text = $('pasteText').value.trim();
  if (!text) return setStatus('err', 'Paste a Cookie header or cookies.txt text');
  cookies = text; cookieSource = 'paste';
  resetCookieLabels();
  $('pasteOpt').textContent = 'Pasted ✓';
  $('pasteBox').hidden = true;
  $('browser').value = 'paste';
  setStatus('ok', 'Cookies loaded');
});
$('paste').addEventListener('click', async () => {
  try {
    const t = (await navigator.clipboard.readText()).trim();
    if (t) { $('url').value = t; $('url').dispatchEvent(new Event('input')); preview(); }
  } catch { setStatus('err', 'Allow clipboard access, or paste with Ctrl+V'); }
});
$('url').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); preview(); } });
$('url').addEventListener('input', () => { $('preview').classList.remove('show'); setStatus(''); updateTag(); });

apiSites().then(g => { groups = g; sites = g.flatMap(x => x.sites); renderSites(); updateTag(); }).catch(() => {});
</script>
</body>
</html>
"""

# --- Supported sites -------------------------------------------------------
# "domain": "Label". Add any site yt-dlp supports; subdomains match automatically.
SITES = {
    "instagram.com": "Instagram", "tiktok.com": "TikTok",
    "x.com": "X", "twitter.com": "X",
    "reddit.com": "Reddit", "redd.it": "Reddit",
    "youtube.com": "YouTube", "youtu.be": "YouTube",
    "facebook.com": "Facebook", "fb.watch": "Facebook",
    "threads.net": "Threads", "threads.com": "Threads", "bsky.app": "Bluesky",
    "snapchat.com": "Snapchat", "pinterest.com": "Pinterest", "pin.it": "Pinterest",
    "linkedin.com": "LinkedIn", "tumblr.com": "Tumblr",
    "vimeo.com": "Vimeo", "dailymotion.com": "Dailymotion", "dai.ly": "Dailymotion",
    "twitch.tv": "Twitch", "kick.com": "Kick", "rumble.com": "Rumble", "odysee.com": "Odysee",
    "bilibili.com": "Bilibili", "b23.tv": "Bilibili", "weibo.com": "Weibo", "vk.com": "VK", "ok.ru": "OK",
    "soundcloud.com": "SoundCloud", "bandcamp.com": "Bandcamp", "mixcloud.com": "Mixcloud",
    "streamable.com": "Streamable", "imgur.com": "Imgur", "9gag.com": "9GAG",
}

# Display order for the "Works with" list; sites not listed here go under "More".
GROUPS = {
    "Social": ["Instagram", "TikTok", "X", "Threads", "Bluesky", "Facebook", "Snapchat",
               "Reddit", "Pinterest", "LinkedIn", "Tumblr"],
    "Video": ["YouTube", "Vimeo", "Dailymotion", "Twitch", "Kick", "Rumble", "Odysee",
              "Bilibili", "Streamable"],
    "Audio": ["SoundCloud", "Bandcamp", "Mixcloud"],
}

QUALITY_FORMATS = {
    "best": "bestvideo+bestaudio/best",
    "1080": "bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
    "720": "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
    "480": "bestvideo[height<=480]+bestaudio/best[height<=480]/best",
    "360": "bestvideo[height<=360]+bestaudio/best[height<=360]/best",
    "mp3": "bestaudio/best",
    "m4a": "bestaudio[ext=m4a]/bestaudio/best",
}
AUDIO_CODECS = {"mp3": "mp3", "m4a": "m4a"}


def site_for(url: str):
    """Return the site label for a supported URL, else None."""
    try:
        p = urlparse(url)
    except ValueError:
        return None
    host = (p.hostname or "").lower()
    if p.scheme not in ("http", "https"):
        return None
    for domain, label in SITES.items():
        if host == domain or host.endswith("." + domain):
            return label
    return None


def matched_domain(url: str):
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return None
    for domain in SITES:
        if host == domain or host.endswith("." + domain):
            return domain
    return None


COOKIE_PREFIX = re.compile(r"^\s*cookie\s*:\s*", re.I)


def header_to_netscape(raw: str, domain: str):
    """Convert a DevTools 'Cookie:' header value into cookies.txt text."""
    rows = []
    for part in COOKIE_PREFIX.sub("", raw.strip()).split(";"):
        if "=" not in part:
            continue
        name, value = part.split("=", 1)
        name = re.sub(r"[\t\r\n]", "", name.strip())
        value = re.sub(r"[\t\r\n]", "", value.strip().strip('"'))
        if name:
            rows.append((name, value))
    if not rows:
        return None
    lines = ["# Netscape HTTP Cookie File"]
    lines += [f".{domain}\tTRUE\t/\tTRUE\t2147483647\t{n}\t{v}" for n, v in rows]
    return "\n".join(lines) + "\n"


def site_list():
    domains = {}
    for domain, label in SITES.items():
        domains.setdefault(label, []).append(domain)
    placed = set()
    out = []
    for group, labels in GROUPS.items():
        items = [{"name": n, "domains": domains[n]} for n in labels if n in domains]
        placed.update(n for n in labels if n in domains)
        if items:
            out.append({"group": group, "sites": items})
    rest = [{"name": n, "domains": d} for n, d in domains.items() if n not in placed]
    if rest:
        out.append({"group": "More", "sites": rest})
    return out


def is_public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    return bool(infos) and all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


COOKIE_MAX = 2_000_000  # ~2 MB is far beyond any real cookies.txt


def base_opts(browser: str, cookiefile: str | None = None) -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,   # a video inside a playlist link -> just that video
        "playlistend": 20,    # cap for real playlists / carousels
    }
    if cookiefile:
        opts["cookiefile"] = cookiefile
    elif browser:
        opts["cookiesfrombrowser"] = (browser,)
    return opts


@contextmanager
def cookie_file(cookies: str):
    """Materialise an uploaded cookies.txt for yt-dlp, then delete it."""
    path = None
    try:
        if cookies:
            fd, path = tempfile.mkstemp(prefix="aim_with_purpose_cookies_", suffix=".txt")
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(cookies if cookies.endswith("\n") else cookies + "\n")
        yield path
    finally:
        if path:
            try:
                os.remove(path)
            except OSError:
                pass


def read_request():
    """Return (url, browser, quality, extras, cookies, error)."""
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if url and "://" not in url:
        url = "https://" + url
    browser = (data.get("browser") or "").strip().lower()
    quality = (data.get("quality") or "best").strip().lower()
    raw = data.get("extras") or {}
    extras = {k: bool(raw.get(k)) for k in ("cover", "subs", "text")}
    cookies = data.get("cookies") or ""
    if not isinstance(cookies, str):
        cookies = ""
    cookies = cookies.strip()

    err = None
    if not site_for(url):
        err = "Link not supported"
    elif browser not in ("", "chrome", "firefox", "edge", "safari"):
        err = "Unsupported browser"
    elif quality not in QUALITY_FORMATS:
        err = "Unsupported quality"
    elif len(cookies) > COOKIE_MAX:
        err = "Cookies file is too large"
    elif cookies:
        first = cookies.split("\n", 1)[0].lower()
        if "netscape" not in first and "http cookie file" not in first:
            converted = (
                header_to_netscape(cookies, matched_domain(url))
                if "\n" not in cookies and "\t" not in cookies and "=" in cookies
                else None
            )
            if converted:
                cookies = converted
            else:
                err = "Not a cookies.txt file or Cookie header"
    return url, browser, quality, extras, cookies, err


def friendly(exc: Exception) -> str:
    msg = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).lower()
    if "ffmpeg" in msg:
        return "Needs ffmpeg installed"
    if "could not copy" in msg or "cookie database" in msg:
        return "Can't read Edge/Chrome cookies. Export a cookies.txt file instead"
    if "dpapi" in msg or "failed to decrypt" in msg:
        return "Chrome/Edge cookies are locked by Windows. Use Firefox, or import cookies.txt"
    if "cookie" in msg and ("load" in msg or "read" in msg or "decode" in msg):
        return "Couldn't read those cookies. Re-export cookies.txt"
    if any(k in msg for k in ("log in", "login", "sign in", "private", "not a bot", "captcha")):
        return "Needs a login. Import cookies.txt or reuse a browser login"
    return "Couldn't get that video"


# --- Edge auto-connect (Windows) -------------------------------------------
# Edge is launched with its own profile and a localhost-only debugging port, so
# Edge itself decrypts its cookies and hands them over. Your normal Edge profile
# is never touched.
EDGE_TIMEOUT = 180
EDGE_AUTH = {
    "sessionid", "auth_token", "c_user", "SAPISID", "__Secure-3PSID",
    "reddit_session", "li_at",
}
EDGE_STATE = {
    "phase": "idle", "cookies": None, "error": None,
    "running": False, "cancel": False, "port": None, "browser": None,
}
EDGE_LOCK = threading.Lock()


def edge_profile() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Aim with Purpose", "edge-profile")


def edge_exe():
    if os.name != "nt":
        return None
    for root in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                 os.environ.get("LOCALAPPDATA")):
        if root:
            path = os.path.join(root, "Microsoft", "Edge", "Application", "msedge.exe")
            if os.path.isfile(path):
                return path
    return shutil.which("msedge")


def _edge_marker() -> str:
    return os.path.join(edge_profile(), "DevToolsActivePort")


def _http_json(port: int, path: str):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as r:
        return json.load(r)


def _cdp(ws_url: str, method: str, params: dict | None = None, timeout: float = 8) -> dict:
    if websocket is None:
        raise RuntimeError("websocket-client is not installed")
    conn = websocket.create_connection(ws_url, timeout=timeout)
    try:
        conn.send(json.dumps({"id": 1, "method": method, "params": params or {}}))
        end = time.time() + timeout
        while time.time() < end:
            msg = json.loads(conn.recv())
            if msg.get("id") == 1:
                if msg.get("error"):
                    raise RuntimeError(msg["error"].get("message", "Edge error"))
                return msg.get("result") or {}
        raise RuntimeError("Edge did not respond")
    finally:
        try:
            conn.close()
        except Exception:
            pass


def _read_port():
    try:
        with open(_edge_marker(), encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        if len(lines) >= 2 and lines[0].isdigit():
            return int(lines[0]), lines[1]
    except OSError:
        pass
    return None


def _live_edge():
    parsed = _read_port()
    if not parsed:
        return None
    try:
        _http_json(parsed[0], "/json/version")
        return parsed
    except Exception:
        return None


def _page_ws(port: int) -> str:
    for target in _http_json(port, "/json/list"):
        if target.get("type") == "page" and target.get("webSocketDebuggerUrl"):
            return target["webSocketDebuggerUrl"]
    raise RuntimeError("Edge has no open page")


def _live_cookies(port: int):
    return _cdp(_page_ws(port), "Storage.getCookies").get("cookies") or []


def _cookies_for(cookies, domain: str):
    out = []
    for cookie in cookies:
        host = (cookie.get("domain") or "").lstrip(".").lower()
        if not host:
            continue
        if host == domain or host.endswith("." + domain) or domain.endswith("." + host):
            out.append(cookie)
    return out


def _has_login(cookies) -> bool:
    return any(c.get("name") in EDGE_AUTH for c in cookies)


def cdp_to_netscape(cookies) -> str:
    lines = ["# Netscape HTTP Cookie File"]
    for cookie in cookies:
        name = re.sub(r"[\t\r\n]", "", str(cookie.get("name") or ""))
        value = re.sub(r"[\t\r\n]", "", str(cookie.get("value") or ""))
        domain = str(cookie.get("domain") or "").strip()
        if not name or not domain:
            continue
        include = "TRUE" if domain.startswith(".") else "FALSE"
        secure = "TRUE" if cookie.get("secure") else "FALSE"
        expires = int(cookie.get("expires") or 0)
        if expires <= 0:
            expires = 2147483647
        path = cookie.get("path") or "/"
        lines.append(f"{domain}\t{include}\t{path}\t{secure}\t{expires}\t{name}\t{value}")
    return "\n".join(lines) + "\n"


def _close_edge(port: int, browser: str):
    try:
        _cdp(f"ws://127.0.0.1:{port}{browser}", "Browser.close", timeout=3)
    except Exception:
        pass


def _wait_port_gone(port: int, timeout: float = 4):
    end = time.time() + timeout
    while time.time() < end:
        try:
            _http_json(port, "/json/version")
        except Exception:
            return
        time.sleep(0.2)


def _launch_edge(url: str, headless: bool):
    exe = edge_exe()
    if not exe:
        raise RuntimeError("Microsoft Edge was not found")
    profile = edge_profile()
    os.makedirs(profile, exist_ok=True)
    if not _live_edge():
        try:
            os.remove(_edge_marker())
        except OSError:
            pass
    args = [exe, f"--user-data-dir={profile}", "--remote-debugging-port=0",
            "--no-first-run", "--no-default-browser-check"]
    if headless:
        args += ["--headless=new", "--disable-gpu"]
    args.append(url)
    subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _wait_port(timeout: float = 25):
    end = time.time() + timeout
    while time.time() < end:
        parsed = _read_port()
        if parsed:
            return parsed
        time.sleep(0.25)
    raise RuntimeError("Edge did not open its debugging port")


def _edge_set(phase=None, **kw):
    with EDGE_LOCK:
        if phase:
            EDGE_STATE["phase"] = phase
        EDGE_STATE.update(kw)


def _cancelled() -> bool:
    with EDGE_LOCK:
        return EDGE_STATE["cancel"]


def _ready(text: str):
    _edge_set(phase="ready", cookies=text, error=None)


def edge_worker(domain: str):
    try:
        os.makedirs(edge_profile(), exist_ok=True)

        live = _live_edge()
        if live:
            port, browser = live
            try:
                cookies = _cookies_for(_live_cookies(port), domain)
            except Exception:
                cookies = []
            if _has_login(cookies):
                _close_edge(port, browser)
                _ready(cdp_to_netscape(cookies))
                return
            _close_edge(port, browser)
            _wait_port_gone(port)

        if _cancelled():
            return

        # Quiet attempt with the saved app-profile session.
        _launch_edge("about:blank", headless=True)
        port, browser = _wait_port()
        _edge_set(port=port, browser=browser)
        try:
            cookies = _cookies_for(_live_cookies(port), domain)
        except Exception:
            cookies = []
        if _has_login(cookies):
            _close_edge(port, browser)
            _ready(cdp_to_netscape(cookies))
            return
        _close_edge(port, browser)
        _wait_port_gone(port)
        _edge_set(port=None, browser=None)

        if _cancelled():
            return

        # Visible window for a one-time sign-in.
        _launch_edge(f"https://{domain}/", headless=False)
        port, browser = _wait_port()
        _edge_set(port=port, browser=browser)
        end = time.time() + EDGE_TIMEOUT
        misses = 0
        while time.time() < end:
            if _cancelled():
                _close_edge(port, browser)
                return
            try:
                cookies = _cookies_for(_live_cookies(port), domain)
                misses = 0
            except Exception:
                misses += 1
                if misses >= 6:
                    _close_edge(port, browser)
                    raise RuntimeError("Edge was closed before sign-in finished")
                time.sleep(2)
                continue
            if _has_login(cookies):
                _close_edge(port, browser)
                _ready(cdp_to_netscape(cookies))
                return
            time.sleep(2)
        _close_edge(port, browser)
        raise RuntimeError("Sign-in wasn't detected. Try again")
    except Exception as e:
        _edge_set(phase="error", error=str(e))
    finally:
        with EDGE_LOCK:
            EDGE_STATE["running"] = False
            EDGE_STATE["port"] = None
            EDGE_STATE["browser"] = None
            if EDGE_STATE["phase"] == "waiting":
                EDGE_STATE["phase"] = "idle"


def fetch_thumb(url):
    """Download the thumbnail server-side (sites often block hotlinking) as a data URI."""
    if not url or not url.startswith("https://"):
        return None
    if not is_public_host(urlparse(url).hostname or ""):
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=8) as r:
            final = urlparse(r.geturl())
            if final.scheme != "https" or not is_public_host(final.hostname or ""):
                return None
            ctype = r.headers.get_content_type()
            if not ctype.startswith("image/"):
                return None
            raw = r.read(3_000_000)
        return f"data:{ctype};base64,{base64.b64encode(raw).decode()}"
    except Exception:
        return None


@app.get("/")
def index():
    return PAGE


@app.get("/sites")
def sites():
    return jsonify(site_list())


@app.post("/info")
def info():
    url, browser, _, _, cookies, error = read_request()
    if error:
        return jsonify(error=error), 400

    with cookie_file(cookies) as cookiefile:
        opts = base_opts(browser, cookiefile)
        opts["skip_download"] = True
        try:
            with YoutubeDL(opts) as ydl:
                meta = ydl.extract_info(url, download=False)
        except Exception as e:
            return jsonify(error=friendly(e)), 400

    entries = [e for e in (meta.get("entries") or []) if e]
    first = entries[0] if entries else meta
    return jsonify(
        site=site_for(url),
        uploader=first.get("uploader") or first.get("channel") or meta.get("uploader") or "",
        duration=first.get("duration"),
        count=len(entries) or 1,
        thumb=fetch_thumb(first.get("thumbnail") or meta.get("thumbnail")),
    )


@app.post("/download")
def download():
    url, browser, quality, extras, cookies, error = read_request()
    if error:
        return jsonify(error=error), 400

    tmp = tempfile.mkdtemp(prefix="aim_with_purpose_")
    handed_off = False
    try:
        with cookie_file(cookies) as cookiefile:
            opts = {
                **base_opts(browser, cookiefile),
                "outtmpl": os.path.join(tmp, "%(id)s.%(ext)s"),
                "format": QUALITY_FORMATS[quality],
            }
            if quality in AUDIO_CODECS:
                opts["postprocessors"] = [
                    {"key": "FFmpegExtractAudio", "preferredcodec": AUDIO_CODECS[quality], "preferredquality": "192"}
                ]
            else:
                opts["merge_output_format"] = "mp4"

            if extras["cover"]:
                opts["writethumbnail"] = True
            if extras["subs"]:
                opts.update(writesubtitles=True, writeautomaticsub=True, subtitleslangs=["en", "id"])
            if extras["text"]:
                opts["writedescription"] = True

            try:
                with YoutubeDL(opts) as ydl:
                    ydl.download([url])
            except Exception as e:
                return jsonify(error=friendly(e)), 400

        files = sorted(
            f for f in os.listdir(tmp)
            if os.path.isfile(os.path.join(tmp, f)) and not f.endswith((".part", ".ytdl"))
        )
        if not files:
            return jsonify(error="Nothing found"), 404

        if len(files) == 1:
            path = os.path.join(tmp, files[0])
            name, mimetype = files[0], None
        else:  # several files (carousel or extras) -> zip
            path = os.path.join(tmp, "aim-with-purpose.zip")
            with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as zf:
                for f in files:
                    zf.write(os.path.join(tmp, f), f)
            name, mimetype = "aim-with-purpose.zip", "application/zip"

        response = send_file(path, as_attachment=True, download_name=name, mimetype=mimetype)
        if response.status_code not in (200, 206):
            close = getattr(response.response, "close", None)
            if close:
                close()
            return response

        body = response.response

        def stream():
            try:
                yield from body
            finally:
                close = getattr(body, "close", None)
                if close:
                    close()
                shutil.rmtree(tmp, ignore_errors=True)

        response.response = stream()
        handed_off = True
        return response
    finally:
        if not handed_off:
            shutil.rmtree(tmp, ignore_errors=True)


@app.post("/edge/start")
def edge_start():
    if not request.is_json:
        return jsonify(error="JSON required"), 415
    if websocket is None:
        return jsonify(error="Install websocket-client to use Edge auto-connect"), 400
    if not edge_exe():
        return jsonify(error="Microsoft Edge was not found"), 400

    url = str((request.get_json(silent=True) or {}).get("url") or "").strip()
    if url:
        if "://" not in url:
            url = "https://" + url
        domain = matched_domain(url)
        if not domain:
            return jsonify(error="Link not supported"), 400
    else:
        domain = "instagram.com"

    with EDGE_LOCK:
        if EDGE_STATE["running"]:
            return jsonify(phase=EDGE_STATE["phase"]), 409
        EDGE_STATE.update(phase="waiting", cookies=None, error=None, running=True,
                          cancel=False, port=None, browser=None)
    threading.Thread(target=edge_worker, args=(domain,), daemon=True).start()
    return jsonify(phase="waiting")


@app.get("/edge/status")
def edge_status():
    with EDGE_LOCK:
        phase, error = EDGE_STATE["phase"], EDGE_STATE["error"]
        cookies = EDGE_STATE["cookies"]
        if phase == "ready":
            EDGE_STATE["phase"] = "idle"
            EDGE_STATE["cookies"] = None
    return jsonify(phase=phase, error=error, cookies=cookies)


@app.post("/edge/cancel")
def edge_cancel():
    if not request.is_json:
        return jsonify(error="JSON required"), 415
    with EDGE_LOCK:
        EDGE_STATE["cancel"] = True
        port, browser = EDGE_STATE["port"], EDGE_STATE["browser"]
    if port and browser:
        _close_edge(port, browser)
    return jsonify(ok=True)


if __name__ == "__main__":
    # Localhost only, so nobody else on your network can use it
    URL = "http://127.0.0.1:5000"
    print(f"Aim with Purpose is running at {URL}  (Ctrl+C to stop)")
    threading.Timer(1.0, lambda: webbrowser.open(URL)).start()
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
