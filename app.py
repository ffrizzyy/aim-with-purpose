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
import gzip
import html as html_lib
import importlib.util
import io
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from urllib.parse import quote, unquote, urljoin, urlparse

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # source runs without Pillow; documents still work, Scribd does not
    Image = ImageDraw = ImageFont = None

from flask import Flask, jsonify, request, send_file

try:
    import websocket
except ImportError:
    websocket = None

if importlib.util.find_spec("yt_dlp") is None:
    raise SystemExit("yt-dlp is not installed. Run: pip install yt-dlp")


def YoutubeDL(*args, **kwargs):
    # Loaded on the first download: yt-dlp is the slowest import and nothing
    # at startup needs it, so the window opens about a second sooner.
    from yt_dlp import YoutubeDL as _YoutubeDL
    return _YoutubeDL(*args, **kwargs)

app = Flask(__name__)

CSP = (
    "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; "
    "script-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)

FAVICON = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240">'
    '<title>Aim with Purpose</title>'
    '<defs><linearGradient id="t" x1="0.15" y1="0" x2="0.85" y2="1">'
    '<stop offset="0" stop-color="#2c2c33"/><stop offset=".5" stop-color="#0e0e11"/>'
    '<stop offset="1" stop-color="#000"/></linearGradient></defs>'
    '<rect width="240" height="240" rx="48" fill="url(#t)"/>'
    '<g transform="translate(0 15.3)">'
    '<path d="M44 200L120 28L196 200" fill="none" stroke="#fff" stroke-width="18"/>'
    '<circle cx="120" cy="150" r="20" fill="#fff"/></g></svg>'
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
<script>
try {
  const t = localStorage.getItem('awp-theme');
  document.documentElement.dataset.theme = t === 'light' || t === 'dark' ? t
    : (matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark');
} catch { document.documentElement.dataset.theme = 'dark'; }
</script>
<title>Aim with Purpose</title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<style>
  * { box-sizing: border-box; }

  /* palette tokens — dark is the default */
  :root {
    color-scheme: dark;
    --bg-a: #2c2c33; --bg-b: #1c1c22; --bg-0: #050506;
    --fg: #f4f4f6; --fg-strong: #fff; --fg-mid: #d8d8de; --fg-dim: #9b9ba6;
    --fg-soft: #c9c9d0; --fg-faint: #8a8a95; --fg-ghost: #80808a;
    --card-a: #2a2a30; --card-b: #111115; --card-c: #060607;
    --card-line: rgba(255,255,255,.09); --card-gloss: rgba(255,255,255,.10);
    --card-top: rgba(255,255,255,.22); --card-bottom: rgba(0,0,0,.6); --card-shadow: rgba(0,0,0,.85);
    --inset-a: #040405; --inset-b: #101013; --inset-line: rgba(255,255,255,.08);
    --inset-shadow: rgba(0,0,0,.75); --inset-top: rgba(255,255,255,.07);
    --gloss-a: #2a2a30; --gloss-b: #0e0e11; --gloss-line: rgba(255,255,255,.09);
    --gloss-top: rgba(255,255,255,.16); --gloss-shadow: rgba(0,0,0,.45);
    --btn-a: #44444c; --btn-b: #18181c; --btn-a-h: #55555e; --btn-b-h: #202026;
    --btn-line: rgba(255,255,255,.12); --btn-top: rgba(255,255,255,.22);
    --btn-shadow: rgba(0,0,0,.5); --btn-fg: #e8e8ec;
    --primary: #fff; --primary-fg: #09090b;
    --primary-a: #fff; --primary-b: #fff; --primary-a-h: #e9e9ec; --primary-b-h: #e9e9ec;
    --primary-sheen: transparent; --primary-top: transparent;
    --primary-fill: linear-gradient(180deg, var(--primary-sheen), transparent 46%), linear-gradient(180deg, var(--primary-a), var(--primary-b));
    --primary-fill-h: linear-gradient(180deg, var(--primary-sheen), transparent 46%), linear-gradient(180deg, var(--primary-a-h), var(--primary-b-h));
    --focus: #fff; --field-focus: rgba(255,255,255,.38);
    --ok: #7ee0a1; --err: #ff8585; --err-bg: rgba(255,90,90,.14); --err-fg: #ff9a9a;
    --preview-a: rgba(255,255,255,.07); --preview-b: rgba(255,255,255,.02);
    --preview-line: rgba(255,255,255,.08); --preview-top: rgba(255,255,255,.08);
    --thumb: #0c0c0f; --option: #121215;
    --cancel-fg: #d0d0d6; --cancel-bg: #1c1c22;
    --check-line: rgba(255,255,255,.28); --check-bg: rgba(0,0,0,.35);
    --logo-a: #fff; --logo-b: #d9d9df; --logo-c: #9a9aa4;
  }
  /* light stays plain: flat fills, no gloss sheen, no inset highlights */
  :root[data-theme="light"] {
    color-scheme: light;
    --bg-a: #f4f4f7; --bg-b: #f4f4f7; --bg-0: #f4f4f7;
    --fg: #17171b; --fg-strong: #0b0b0e; --fg-mid: #34343c; --fg-dim: #666672;
    --fg-soft: #44444e; --fg-faint: #6e6e7a; --fg-ghost: #8a8a95;
    --card-a: #fff; --card-b: #fff; --card-c: #fff;
    --card-line: rgba(16,16,24,.08); --card-gloss: transparent;
    --card-top: transparent; --card-bottom: transparent; --card-shadow: rgba(16,16,24,.10);
    --inset-a: #f1f2f5; --inset-b: #f1f2f5; --inset-line: rgba(16,16,24,.08);
    --inset-shadow: transparent; --inset-top: transparent;
    --gloss-a: #fff; --gloss-b: #fff; --gloss-line: rgba(16,16,24,.09);
    --gloss-top: transparent; --gloss-shadow: rgba(16,16,24,.05);
    --btn-a: #fff; --btn-b: #fff; --btn-a-h: #f2f3f7; --btn-b-h: #f2f3f7;
    --btn-line: rgba(16,16,24,.10); --btn-top: transparent;
    --btn-shadow: rgba(16,16,24,.06); --btn-fg: #2a2a32;
    --primary: #17171b; --primary-fg: #f7f7fa;
    --primary-a: #3b3b45; --primary-b: #0b0b0e; --primary-a-h: #47474f; --primary-b-h: #141419;
    --primary-sheen: rgba(255,255,255,.18); --primary-top: rgba(255,255,255,.28);
    --primary-fill: linear-gradient(180deg, var(--primary-sheen), transparent 46%), linear-gradient(180deg, var(--primary-a), var(--primary-b));
    --primary-fill-h: linear-gradient(180deg, var(--primary-sheen), transparent 46%), linear-gradient(180deg, var(--primary-a-h), var(--primary-b-h));
    --focus: #17171b; --field-focus: rgba(16,16,24,.35);
    --ok: #157a3f; --err: #c03636; --err-bg: rgba(200,50,50,.10); --err-fg: #b02a2a;
    --preview-a: #f5f5f8; --preview-b: #f5f5f8;
    --preview-line: rgba(16,16,24,.07); --preview-top: transparent;
    --thumb: #e4e5ea; --option: #fff;
    --cancel-fg: #3a3a44; --cancel-bg: #eceef2;
    --check-line: rgba(16,16,24,.28); --check-bg: #fff;
    --logo-a: #17171b; --logo-b: #3a3a44; --logo-c: #8b8b97;
  }

  body {
    margin: 0; min-height: 100vh; min-height: 100dvh; display: grid; place-items: center; padding: 84px clamp(12px, 3vw, 32px) 2.5rem;
    color: var(--fg); font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    background:
      radial-gradient(900px 520px at 50% -10%, var(--bg-a) 0%, transparent 62%),
      radial-gradient(700px 420px at 105% 110%, var(--bg-b) 0%, transparent 60%),
      var(--bg-0);
  }
  .stack { width: 100%; max-width: 480px; display: grid; gap: 22px;
           grid-template-areas: "title" "card" "queue" "works" "note"; }
  .stack > main { grid-area: card; }
  .title { grid-area: title; }
  .queue { grid-area: queue; }
  .works { grid-area: works; }
  .note { grid-area: note; }
  .logo { position: absolute; top: 22px; left: 26px; width: 52px; height: auto; }
  #lg stop:nth-child(1) { stop-color: var(--logo-a); }
  #lg stop:nth-child(2) { stop-color: var(--logo-b); }
  #lg stop:nth-child(3) { stop-color: var(--logo-c); }

  .ico { width: 20px; height: 20px; fill: none; stroke: currentColor; stroke-width: 1.8;
         stroke-linecap: round; stroke-linejoin: round; flex: none; }
  button { font: inherit; cursor: pointer; }
  button:disabled { opacity: .55; cursor: wait; }
  button:focus-visible, select:focus-visible { outline: 2px solid var(--focus); outline-offset: 2px; }
  [hidden] { display: none !important; }

  /* glossy card */
  .card {
    position: relative; padding: clamp(16px, 4vw, 22px); border-radius: 26px; overflow: hidden;
    background: linear-gradient(160deg, var(--card-a) 0%, var(--card-b) 42%, var(--card-c) 100%);
    border: 1px solid var(--card-line);
    box-shadow: inset 0 1px 0 var(--card-top), inset 0 -1px 0 var(--card-bottom), 0 40px 90px var(--card-shadow);
  }
  .card::before {
    content: ""; position: absolute; inset: 0 0 auto 0; height: 40%; pointer-events: none;
    background: linear-gradient(180deg, var(--card-gloss), transparent);
  }
  .card > * { position: relative; }
  .card > * + * { margin-top: 14px; }

  .inset {
    background: linear-gradient(180deg, var(--inset-a), var(--inset-b));
    border: 1px solid var(--inset-line);
    box-shadow: inset 0 2px 8px var(--inset-shadow), 0 1px 0 var(--inset-top);
  }
  .gloss {
    background: linear-gradient(180deg, var(--gloss-a), var(--gloss-b));
    border: 1px solid var(--gloss-line);
    box-shadow: inset 0 1px 0 var(--gloss-top), 0 4px 12px var(--gloss-shadow);
  }

  /* link field */
  .field { display: flex; align-items: center; gap: 8px; min-height: 56px; padding: 6px 7px 6px 16px; border-radius: 18px; color: var(--fg-dim); }
  .field:focus-within { border-color: var(--field-focus); color: var(--fg-strong); }
  textarea#url {
    flex: 1; min-width: 0; height: 24px; max-height: 180px; resize: none; padding: 0; margin: 0;
    background: none; border: 0; outline: 0; color: var(--fg-strong); font: inherit; font-size: 15px; line-height: 24px;
    overflow-y: auto;
  }
  textarea#url::placeholder { color: var(--fg-ghost); }
  .tag { flex: none; max-width: 160px; padding: 4px 9px; border-radius: 999px; font-size: 11.5px; white-space: nowrap;
         overflow: hidden; text-overflow: ellipsis; color: var(--primary-fg); background: var(--primary-fill);
         box-shadow: inset 0 1px 0 var(--primary-top); }
  .tag.bad { color: var(--err-fg); background: var(--err-bg); }
  .side { display: flex; flex-direction: column; align-items: flex-end; gap: 6px; flex: none; }
  .side .btns { display: flex; gap: 8px; }
  .dark, .theme {
    display: grid; place-items: center; width: 40px; height: 40px; flex: none; border-radius: 13px; color: var(--btn-fg);
    background: linear-gradient(180deg, var(--btn-a), var(--btn-b));
    border: 1px solid var(--btn-line);
    box-shadow: inset 0 1px 0 var(--btn-top), 0 4px 12px var(--btn-shadow);
  }
  .dark:hover, .theme:hover { background: linear-gradient(180deg, var(--btn-a-h), var(--btn-b-h)); }
  .theme { position: absolute; top: 22px; right: 26px; }
  .theme .moon { display: none; }
  :root[data-theme="light"] .theme .sun { display: none; }
  :root[data-theme="light"] .theme .moon { display: block; }

  /* media type switch */
  .seg { display: grid; grid-template-columns: repeat(5, 1fr); gap: 2px; padding: 4px; border-radius: 18px; }
  .seg button { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px; height: 56px;
                padding: 0 1px; border: 0; border-radius: 14px; background: none; color: var(--fg-dim); font-size: 10.5px; line-height: 1; white-space: nowrap; }
  .seg button[aria-pressed="true"] { background: var(--primary-fill); box-shadow: inset 0 1px 0 var(--primary-top); color: var(--primary-fg); font-weight: 600; }

  /* dropdowns */
  .sel { position: relative; display: flex; align-items: center; min-width: 0; color: var(--fg-soft); }
  .sel.wide { width: 100%; }
  .sel.key { width: 164px; flex: none; }
  .sel .lead { position: absolute; left: 14px; pointer-events: none; }
  .sel .chev { position: absolute; right: 12px; width: 16px; height: 16px; color: var(--fg-faint); pointer-events: none; }
  select { appearance: none; -webkit-appearance: none; width: 100%; height: 54px; padding: 0 36px 0 42px;
           border-radius: 18px; color: var(--fg); font-size: 14px; }
  option { background: var(--option); color: var(--fg-strong); }

  /* extras: checkboxes on the same surface as the dropdowns */
  .checks { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; }
  .check { display: flex; align-items: center; gap: 7px; height: 54px; padding: 0 12px; border-radius: 16px;
           font-size: 12.5px; color: var(--fg-soft); cursor: pointer; user-select: none;
           transition: background-color .15s ease, color .15s ease; }
  .check .ico { width: 16px; height: 16px; }
  .check span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .check input { appearance: none; -webkit-appearance: none; flex: none; width: 17px; height: 17px; margin: 0 0 0 auto;
                 border-radius: 5px; border: 1px solid var(--check-line); background: var(--check-bg);
                 display: grid; place-items: center; cursor: pointer;
                 transition: background-color .15s ease, border-color .15s ease; }
  .check input::after { content: ""; width: 8px; height: 4px; border-left: 2px solid var(--primary-fg); border-bottom: 2px solid var(--primary-fg);
                        transform: rotate(-45deg) translateY(-1px) scale(0); transition: transform .12s ease; }
  .check input:checked { background: var(--primary); border-color: var(--primary); }
  .check input:checked::after { transform: rotate(-45deg) translateY(-1px) scale(1); }
  .check:has(input:checked) { background: var(--primary-fill); border-color: var(--primary); color: var(--primary-fg); box-shadow: inset 0 1px 0 var(--primary-top); }
  .check:has(input:checked) input { background: var(--primary-fg); border-color: var(--primary-fg); }
  .check:has(input:checked) input::after { border-color: var(--primary); }
  .check:has(input:focus-visible) { outline: 2px solid var(--focus); outline-offset: 2px; }

  /* preview */
  .preview { display: none; gap: 14px; align-items: center; padding: 12px; border-radius: 18px;
             background: linear-gradient(180deg, var(--preview-a), var(--preview-b));
             border: 1px solid var(--preview-line); box-shadow: inset 0 1px 0 var(--preview-top); }
  .preview.show { display: flex; }
  .thumb { width: 64px; height: 86px; border-radius: 12px; object-fit: cover; background: var(--thumb); flex: none; }
  .meta { display: grid; gap: 9px; min-width: 0; font-size: 14px; color: var(--fg-mid); }
  .meta div { display: flex; align-items: center; gap: 9px; min-width: 0; }
  .meta span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .meta .ico { width: 17px; height: 17px; color: var(--fg-faint); }

  /* action row */
  .row { display: flex; gap: 10px; }
  .go { flex: 1; height: 54px; display: flex; align-items: center; justify-content: center; gap: 10px;
        border: 0; border-radius: 18px; font-size: 16px; font-weight: 600; color: var(--primary-fg);
        background: var(--primary-fill); box-shadow: inset 0 1px 0 var(--primary-top); }
  .go:hover:not(:disabled) { background: var(--primary-fill-h); }
  .paste { padding: 12px 14px; border-radius: 18px; }
  .paste[hidden] { display: none; }
  .paste .hint { margin-bottom: 6px; font-size: 12.5px; line-height: 1.4; color: var(--fg-faint); }
  .paste textarea { display: block; width: 100%; height: 72px; resize: vertical; padding: 0; border: 0; outline: 0;
                    background: transparent; color: var(--fg); font: 12.5px/1.5 ui-monospace, Consolas, monospace;
                    overflow-wrap: anywhere; }
  .paste textarea::placeholder { color: var(--fg-ghost); }
  .pasteRow { display: flex; justify-content: flex-end; gap: 8px; margin-top: 8px; }
  .pasteRow button { height: 34px; padding: 0 14px; border: 0; border-radius: 11px; font-size: 13px; font-weight: 600; cursor: pointer; }
  #pasteCancel { color: var(--cancel-fg); background: var(--cancel-bg); }
  #pasteLoad { color: var(--primary-fg); background: var(--primary-fill); box-shadow: inset 0 1px 0 var(--primary-top); }

  #status { display: flex; align-items: center; gap: 8px; min-height: 22px; font-size: 13.5px; color: var(--fg-dim); }
  #status.ok { color: var(--ok); }
  #status.err { color: var(--err); }
  #status .ico { width: 17px; height: 17px; }
  .spin { animation: spin .9s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }

  /* supported sites: plain text, grouped */
  .works { font-size: 13px; color: var(--fg-faint); }
  .works .lead { display: block; margin-bottom: 14px; font-size: 12px; letter-spacing: .08em; text-transform: uppercase; color: var(--fg-soft); }
  .grp { margin-bottom: 16px; }
  .grp h3 { margin: 0 0 6px; font-size: 11.5px; font-weight: 500; color: var(--fg-faint); }
  .grp div { display: grid; grid-template-columns: repeat(auto-fill, minmax(104px, 1fr)); gap: 4px 10px; }
  .s { line-height: 1.7; }
  .s.on { color: var(--fg-strong); font-weight: 600; }

  .note { display: flex; align-items: center; justify-content: center; gap: 7px; font-size: 11px; color: var(--fg-faint); }
  .note .ico { width: 14px; height: 14px; }

  /* download queue */
  .queue { display: grid; gap: 10px; padding: 14px; border-radius: 20px;
           background: linear-gradient(180deg, var(--preview-a), var(--preview-b));
           border: 1px solid var(--preview-line); box-shadow: inset 0 1px 0 var(--preview-top); }
  .qhead { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
  .qhead b { font-size: 13px; font-weight: 600; color: var(--fg-mid); }
  .qhead span { font-size: 12px; color: var(--fg-faint); }
  .track { height: 6px; border-radius: 99px; overflow: hidden; background: var(--inset-a);
           box-shadow: inset 0 1px 2px var(--inset-shadow); }
  .fill { height: 100%; width: 0; border-radius: inherit; background: var(--primary-fill); transition: width .35s ease; }
  .fill.ind { width: 34%; animation: slide 1.2s ease-in-out infinite; }
  @keyframes slide { from { margin-left: -34%; } to { margin-left: 100%; } }
  .qlist { list-style: none; margin: 0; padding: 0; display: grid; gap: 8px; max-height: 264px; overflow-y: auto; }
  .qitem { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; gap: 4px 10px; padding: 9px 11px;
           border-radius: 13px; background: var(--option); border: 1px solid var(--card-line); }
  .qitem .qtitle { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12.5px; color: var(--fg); }
  .qitem .qmeta { font-size: 11px; color: var(--fg-faint); white-space: nowrap; }
  .qitem .qcancel { align-self: center; padding: 0; border: 0; background: none; color: var(--fg-faint);
                    font-size: 11px; text-decoration: underline; cursor: pointer; }
  .qitem .qcancel:hover { color: var(--fg); }
  .qitem .qcancel:disabled { color: var(--fg-ghost); cursor: default; text-decoration: none; }
  .qitem .qtrack { grid-column: 1 / -1; height: 4px; border-radius: 99px; overflow: hidden; background: var(--inset-a); }
  .qitem .qfill { height: 100%; width: 0; border-radius: inherit; background: var(--primary-fill); transition: width .3s ease; }
  .qitem .qsub { grid-column: 1 / -1; font-size: 11px; color: var(--fg-faint); overflow: hidden;
                 text-overflow: ellipsis; white-space: nowrap; }
  .qitem[data-status="done"] .qfill { background: var(--ok); }
  .qitem[data-status="error"] .qfill { background: var(--err); }
  .qitem[data-status="cancelled"] .qfill { background: var(--fg-faint); }
  .qitem[data-status="error"] .qmeta, .qitem[data-status="error"] .qsub { color: var(--err-fg); }
  .qclear { justify-self: start; padding: 0; border: 0; background: none; color: var(--fg-faint);
            font-size: 11px; text-decoration: underline; cursor: pointer; }

  /* centered, highlighted title */
  .title { margin: 0 0 4px; text-align: center; font-size: clamp(30px, 6.4vw, 46px); line-height: 1.15;
           font-weight: 700; letter-spacing: -.02em; color: var(--fg); }
  .hl { position: relative; display: inline-block; isolation: isolate; padding: 0 .3em; margin-left: .04em;
        color: var(--primary-fg); animation: ink .8s .55s both; }
  .hl::before { content: ""; position: absolute; inset: .04em 0 .02em; z-index: -1; border-radius: .22em;
                background: var(--primary-fill); box-shadow: inset 0 1px 0 var(--primary-top);
                transform-origin: left center; animation: wipe .8s .55s cubic-bezier(.7, 0, .2, 1) both; }
  @keyframes wipe { from { transform: scaleX(0); } to { transform: scaleX(1); } }
  @keyframes ink { 0%, 50% { color: var(--fg); } 70%, 100% { color: var(--primary-fg); } }

  /* motion */
  .rise { animation: rise .75s cubic-bezier(.2, .7, .2, 1) both; animation-delay: var(--d, 0s); }
  @keyframes rise { from { opacity: 0; transform: translateY(16px); } to { opacity: 1; transform: none; } }
  .preview.show { animation: pop .35s ease both; }
  @keyframes pop { from { opacity: 0; transform: translateY(6px) scale(.98); } to { opacity: 1; transform: none; } }
  button { transition: transform .12s ease, background-color .15s ease, color .15s ease; }
  button:active:not(:disabled) { transform: scale(.97); }
  .s { transition: color .2s ease; }
  /* theme flips everything at once — no per-component transitions mid-swap */
  html.swap *, html.swap *::before, html.swap *::after { transition: none !important; }

  @media (min-width: 900px) {
    .stack { max-width: 880px; grid-template-columns: minmax(0, 480px) minmax(0, 1fr); column-gap: 56px;
             grid-template-areas: "title title" "card works" "queue works" "note works"; align-items: start; }
    .works { padding-top: 6px; }
  }
  @media (max-width: 400px) {
    .check { padding: 0 9px; gap: 6px; font-size: 12px; }
    .check .ico { display: none; }
    .sel.key { width: 150px; }
  }
  @media (max-width: 380px) {
    .sel.key { width: 142px; }
    .logo { width: 44px; left: 18px; top: 18px; }
    .theme { top: 18px; right: 18px; }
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
    <symbol id="i-chev" viewBox="0 0 24 24"><path d="M7 10l5 5 5-5"/></symbol>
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
    <symbol id="i-sun" viewBox="0 0 24 24"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></symbol>
    <symbol id="i-moon" viewBox="0 0 24 24"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></symbol>
  </defs>
</svg>

<svg class="logo" viewBox="0 0 240 240" role="img" aria-label="Aim with Purpose">
  <defs>
    <linearGradient id="lg" gradientUnits="userSpaceOnUse" x1="50" y1="0" x2="190" y2="240">
      <stop offset="0" stop-color="#ffffff"/><stop offset=".55" stop-color="#d9d9df"/><stop offset="1" stop-color="#9a9aa4"/>
    </linearGradient>
  </defs>
  <g transform="translate(0 15.3)">
    <path d="M44 200L120 28L196 200" fill="none" stroke="url(#lg)" stroke-width="18" stroke-linejoin="miter" stroke-linecap="butt"/>
    <circle cx="120" cy="150" r="20" fill="url(#lg)"/>
  </g>
</svg>

<button id="theme" class="theme" aria-label="Switch to light theme" title="Switch to light theme">
  <svg class="ico sun" aria-hidden="true"><use href="#i-sun"/></svg>
  <svg class="ico moon" aria-hidden="true"><use href="#i-moon"/></svg>
</button>

<div class="stack">
<h1 class="title rise"><span>Aim with</span> <span class="hl">Purpose</span></h1>
<main class="card rise" style="--d:.15s">
  <div class="field inset">
    <svg class="ico" aria-hidden="true"><use href="#i-link"/></svg>
    <textarea id="url" rows="1" placeholder="Paste a link" autocomplete="off" spellcheck="false" aria-label="Video links, one per line"></textarea>
    <div class="side">
      <div class="btns">
        <button id="paste" class="dark" aria-label="Paste" title="Paste"><svg class="ico" aria-hidden="true"><use href="#i-clip"/></svg></button>
        <button id="fetch" class="dark" aria-label="Preview" title="Preview"><svg class="ico" aria-hidden="true"><use href="#i-arrow"/></svg></button>
      </div>
      <span id="tag" class="tag" hidden></span>
    </div>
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

  <div class="seg inset" role="group" aria-label="What to save">
    <button id="mVideo" aria-pressed="true"><svg class="ico" aria-hidden="true"><use href="#i-film"/></svg>Video</button>
    <button id="mAudio" aria-pressed="false"><svg class="ico" aria-hidden="true"><use href="#i-music"/></svg>Audio</button>
    <button id="mImage" aria-pressed="false"><svg class="ico" aria-hidden="true"><use href="#i-image"/></svg>Images</button>
    <button id="mFile" aria-pressed="false"><svg class="ico" aria-hidden="true"><use href="#i-text"/></svg>Files</button>
    <button id="mAll" aria-pressed="false"><svg class="ico" aria-hidden="true"><use href="#i-layers"/></svg>Everything</button>
  </div>

  <div class="checks" role="group" aria-label="Extras">
    <label class="check gloss" title="Also save the cover image">
      <svg class="ico" aria-hidden="true"><use href="#i-image"/></svg><span>Cover</span>
      <input type="checkbox" data-x="cover" aria-label="Cover">
    </label>
    <label class="check gloss" title="Also save subtitles when available">
      <svg class="ico" aria-hidden="true"><use href="#i-cc"/></svg><span>Subs</span>
      <input type="checkbox" data-x="subs" aria-label="Subtitles">
    </label>
    <label class="check gloss" title="Also save the caption text">
      <svg class="ico" aria-hidden="true"><use href="#i-text"/></svg><span>Caption</span>
      <input type="checkbox" data-x="text" aria-label="Caption">
    </label>
  </div>

  <div class="row">
    <label class="sel key" title="Sign in once in a private Edge window, reuse a browser you're logged in to, load a cookies.txt export, or paste a DevTools Cookie header">
      <svg class="ico lead" aria-hidden="true"><use href="#i-key"/></svg>
      <select id="browser" class="gloss" aria-label="Browser cookies">
        <option value="">Off</option>
        <option value="edge" id="edgeOpt">Edge (auto)</option>
        <option value="chrome">Chrome</option>
        <option value="firefox">Firefox</option>
        <option value="edge-manual">Edge cookies</option>
        <option value="safari">Safari</option>
        <option value="file" id="fileOpt">cookies.txt</option>
        <option value="paste" id="pasteOpt">Paste…</option>
      </select>
      <svg class="ico chev" aria-hidden="true"><use href="#i-chev"/></svg>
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

<section id="queue" class="queue rise" style="--d:.25s" hidden aria-label="Downloads">
  <div class="qhead"><b>Downloads</b><span id="qcount"></span></div>
  <div class="track"><div id="qfill" class="fill"></div></div>
  <ul id="qlist" class="qlist"></ul>
  <button id="qclear" class="qclear" type="button" hidden>Clear finished</button>
</section>

<section class="works rise" style="--d:.3s"><span class="lead">Works with</span><div id="sites"></div></section>

<div class="note rise" style="--d:.4s"><svg class="ico" aria-hidden="true"><use href="#i-info"/></svg>Only save content you own or have permission to use</div>
</div>

<script>
const $ = id => document.getElementById(id);
let mode = 'video', sites = [], groups = [];
const extras = {cover: false, subs: false, text: false};

/* Keep the tab alive; the server stops once the last tab is gone. */
const AWP_TOKEN = '__AWP_TOKEN__';
const TAB_ID = crypto.randomUUID ? crypto.randomUUID() : 'tab-' + Math.random().toString(36).slice(2);
const lifecycle = (path, body) => fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'},
  body: JSON.stringify(body), keepalive: true}).catch(() => {});
const heartbeat = () => lifecycle('/alive', {token: AWP_TOKEN, tab: TAB_ID});
heartbeat();
setInterval(heartbeat, 4000);
addEventListener('pagehide', () => {
  const body = JSON.stringify({token: AWP_TOKEN, tab: TAB_ID});
  const sent = navigator.sendBeacon && navigator.sendBeacon('/leave', new Blob([body], {type: 'application/json'}));
  if (!sent) lifecycle('/leave', {token: AWP_TOKEN, tab: TAB_ID});
});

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
  if ((res.headers.get('Content-Type') || '').includes('application/json')) return {json: await res.json()};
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
const opts = url => ({url, browser: browserValue(), mode, extras, cookies});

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

const localRef = link => /^file:/i.test(link) || /^[A-Za-z]:[\\/]/.test(link) || /^\\\\/.test(link);
function siteOf(link) {
  if (localRef(link)) return 'Local list';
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
  ta.style.height = Math.min(ta.scrollHeight, 180) + 'px';
  document.querySelectorAll('.s').forEach(s => s.classList.remove('on'));
  if (!links.length) { tag.hidden = true; return; }
  const name = siteOf(links[0]);
  tag.hidden = false;
  tag.className = 'tag' + (name ? '' : ' bad');
  tag.textContent = (name || 'Not supported') + (links.length > 1 ? ' ×' + links.length : '');
  if (name) { const chip = document.querySelector('.s[data-name="' + name + '"]'); if (chip) chip.classList.add('on'); }
}

const checkDocs = async link => {
  const res = await fetch('/ext/check', {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({url: link, mode: 'files', browser: browserValue(), cookies}),
  });
  const d = await res.json();
  if (!res.ok) throw new Error(d.error || 'Could not check that link');
};

async function preview() {
  const links = getLinks();
  if (!links.length) return setStatus('err', 'Paste a link');
  busy(true); setStatus('busy', 'Looking…');
  if (mode === 'files' && !localRef(links[0])) {
    try { await checkDocs(links[0]); $('preview').classList.remove('show'); setStatus('ok', 'Document ready — press Download'); }
    catch (e) { setStatus('err', e.message); }
    finally { busy(false); }
    return;
  }
  try {
    const d = await apiInfo(opts(links[0]));
    if (d.thumb) { $('thumb').src = d.thumb; $('thumb').style.visibility = 'visible'; }
    else { $('thumb').removeAttribute('src'); $('thumb').style.visibility = 'hidden'; }
    $('site').textContent = d.site || '–';
    $('who').textContent = d.uploader || '–';
    $('dur').textContent = fmt(d.duration);
    $('cnt').textContent = d.count + (d.count > 1 ? ' items' : ' item');
    $('cntRow').hidden = !(d.count > 1);
    $('preview').classList.add('show');
    setStatus('');
  } catch (e) {
    if (mode === 'everything') {
      try { await checkDocs(links[0]); $('preview').classList.remove('show'); setStatus('ok', 'Documents ready — press Download'); }
      catch { setStatus('err', e.message); }
    } else setStatus('err', e.message);
  } finally { busy(false); }
}

async function save() {
  const links = getLinks();
  if (!links.length) return setStatus('err', 'Paste a link');
  busy(true);
  setStatus('busy', links.length > 1 ? 'Downloading ' + links.length + ' files…' : 'Downloading…');
  const results = await Promise.all(links.map(async link => {
    try {
      const {name, blob, json} = await apiDownload(opts(link));
      if (json) return {ok: true, list: json};
      saveBlob(blob, name);
      return {ok: true, name};
    } catch (e) { return {ok: false, error: e.message}; }
  }));
  const saved = results.filter(r => r.ok);
  const failed = results.length - saved.length;
  const firstErr = (results.find(r => !r.ok) || {}).error || '';
  const list = saved.find(r => r.list);
  if (list) {
    const j = list.list, n = j.total || 0, already = j.already || 0;
    const msg = n
      ? 'Saving ' + n + ' song' + (n === 1 ? '' : 's') + ' into ' + j.folder + (already ? ' (' + already + ' already there)' : '') + ' — progress below'
      : 'Already there — ' + already + ' song' + (already === 1 ? '' : 's') + ' in ' + j.folder;
    setStatus(failed ? 'err' : 'ok', failed ? msg + '. ' + firstErr : msg);
    busy(false);
    return;
  }
  if (!failed) setStatus('ok', saved.length > 1 ? saved.length + ' files saved' : saved[0].name);
  else if (saved.length) setStatus('err', saved.length + ' saved, ' + failed + ' failed. ' + firstErr);
  else setStatus('err', firstErr);
  busy(false);
}

/* download queue + overall progress bar */
const rateText = bps => !bps ? '' :
  bps >= 1048576 ? (bps / 1048576).toFixed(1) + ' MB/s' : Math.max(1, Math.round(bps / 1024)) + ' KB/s';
const etaText = s => s == null ? '' :
  s >= 60 ? Math.floor(s / 60) + 'm ' + String(Math.round(s % 60)).padStart(2, '0') + 's' : Math.round(s) + 's';
const hostOf = u => { try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return ''; } };
const ended = s => s === 'done' || s === 'error' || s === 'cancelled';
let lastJobs = [];
let hiddenDone = new Set();

function jobRow(j) {
  const li = document.createElement('li');
  li.className = 'qitem';
  li.dataset.status = j.status;
  const title = document.createElement('div');
  title.className = 'qtitle';
  title.textContent = j.title || hostOf(j.url) || 'Download';
  title.title = j.url || '';
  const meta = document.createElement('div');
  meta.className = 'qmeta';
  const pct = typeof j.progress === 'number' ? Math.round(j.progress * 100) + '%' : '';
  if (j.status === 'queued') meta.textContent = 'Queued';
  else if (j.status === 'done') meta.textContent = 'Done';
  else if (j.status === 'error') meta.textContent = 'Failed';
  else if (j.status === 'cancelled') meta.textContent = 'Cancelled';
  else meta.textContent = [pct, rateText(j.speed), j.eta != null ? 'ETA ' + etaText(j.eta) : '']
    .filter(Boolean).join(' · ') || 'Working…';
  const track = document.createElement('div');
  track.className = 'qtrack';
  const fill = document.createElement('div');
  fill.className = 'qfill';
  fill.style.width = ended(j.status) ? '100%'
    : typeof j.progress === 'number' ? Math.round(j.progress * 100) + '%' : '0%';
  track.appendChild(fill);
  if (j.status === 'queued' || j.status === 'running') {
    const cancel = document.createElement('button');
    cancel.className = 'qcancel';
    cancel.type = 'button';
    cancel.textContent = 'Cancel';
    cancel.title = 'Stop this download';
    cancel.addEventListener('click', async () => {
      cancel.disabled = true;
      cancel.textContent = 'Cancelling…';
      try {
        await fetch('/cancel', {method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({id: j.id})});
      } catch {}
    });
    li.append(title, meta, cancel, track);
  } else li.append(title, meta, track);
  const parts = [];
  if (j.item && j.item !== j.title) parts.push(j.item);
  if (j.entries_total) parts.push(j.entries_done + ' of ' + j.entries_total);
  if (j.skipped) parts.push(j.skipped + ' skipped');
  if (j.note) parts.push(j.note);
  if (j.status === 'error' && j.error) parts.push(j.error);
  if (j.status === 'done' && j.file) parts.push(j.file);
  if (parts.length) {
    const sub = document.createElement('div');
    sub.className = 'qsub';
    sub.textContent = parts.join(' · ');
    sub.title = sub.textContent;
    li.appendChild(sub);
  }
  return li;
}

function renderQueue(jobs) {
  lastJobs = jobs;
  hiddenDone = new Set([...hiddenDone].filter(id =>
    jobs.some(j => j.id === id && ended(j.status))));
  const shown = jobs.filter(j => !(ended(j.status) && hiddenDone.has(j.id)));
  $('queue').hidden = !shown.length;
  if (!shown.length) return;
  const active = shown.filter(j => j.status === 'queued' || j.status === 'running');
  const doneN = shown.filter(j => j.status === 'done').length;
  const errN = jobs.filter(j => j.status === 'error').length;
  const cancelN = shown.filter(j => j.status === 'cancelled').length;
  const nums = active.map(j => j.progress).filter(p => typeof p === 'number');
  const overall = !active.length ? 1
    : nums.length === active.length ? nums.reduce((a, b) => a + b, 0) / active.length : null;
  $('qcount').textContent = [
    active.length ? active.length + ' running' : '',
    doneN ? doneN + ' done' : '',
    errN ? errN + ' failed' : '',
    cancelN ? cancelN + ' cancelled' : '',
  ].filter(Boolean).join(' · ');
  const fill = $('qfill');
  fill.classList.toggle('ind', overall === null);
  fill.style.width = overall === null ? '' : Math.round(overall * 100) + '%';
  $('qlist').textContent = '';
  shown.slice(0, 6).forEach(j => $('qlist').appendChild(jobRow(j)));
  $('qclear').hidden = !(doneN || errN || cancelN);
}

async function pollQueue() {
  try {
    const res = await fetch('/jobs', {cache: 'no-store'});
    if (!res.ok) return;
    renderQueue(((await res.json()) || {}).jobs || []);
  } catch {}
}
setInterval(pollQueue, 1000);
pollQueue();
$('qclear').addEventListener('click', () => {
  lastJobs.filter(j => ended(j.status)).forEach(j => hiddenDone.add(j.id));
  renderQueue(lastJobs);
});

const MODE_BUTTONS = {video: 'mVideo', audio: 'mAudio', image: 'mImage', files: 'mFile', everything: 'mAll'};
function setMode(m) {
  mode = m;
  Object.entries(MODE_BUTTONS).forEach(([key, id]) => $(id).setAttribute('aria-pressed', key === m));
}

Object.entries(MODE_BUTTONS).forEach(([m, id]) => $(id).addEventListener('click', () => setMode(m)));
document.querySelectorAll('[data-x]').forEach(input => input.addEventListener('change', () => {
  extras[input.dataset.x] = input.checked;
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

/* theme */
const themeBtn = $('theme');
function paintTheme() {
  const label = document.documentElement.dataset.theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme';
  themeBtn.setAttribute('aria-label', label);
  themeBtn.title = label;
}
themeBtn.addEventListener('click', () => {
  const root = document.documentElement;
  root.classList.add('swap');
  root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light';
  try { localStorage.setItem('awp-theme', root.dataset.theme); } catch {}
  paintTheme();
  requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove('swap')));
});
paintTheme();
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
    "scribd.com": "Scribd", "arxiv.org": "arXiv",
    "pmc.ncbi.nlm.nih.gov": "PubMed Central", "europepmc.org": "Europe PMC",
}

# Display order for the "Works with" list; sites not listed here go under "More".
GROUPS = {
    "Social": ["Instagram", "TikTok", "X", "Threads", "Bluesky", "Facebook", "Snapchat",
               "Reddit", "Pinterest", "LinkedIn", "Tumblr"],
    "Video": ["YouTube", "Vimeo", "Dailymotion", "Twitch", "Kick", "Rumble", "Odysee",
              "Bilibili", "Streamable"],
    "Audio": ["SoundCloud", "Bandcamp", "Mixcloud"],
    "Docs": ["Scribd", "arXiv", "PubMed Central", "Europe PMC"],
}

MODES = {"video", "audio", "image", "files", "everything"}
# Best rendition of each kind; the everything pass also matches image-only posts.
VIDEO_FORMAT = "bestvideo*+bestaudio/best"
EVERY_FORMAT = "bestvideo*+bestaudio/best*"
AUDIO_FORMAT = "bestaudio[ext=m4a]/bestaudio/best"
IMAGE_EXTS = {"jpg", "jpeg", "png", "webp", "heic", "avif", "gif"}
IMAGE_FORMAT = "/".join(f"best[ext={ext}]" for ext in ("jpg", "jpeg", "png", "webp", "heic", "avif", "gif"))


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


JS_RUNTIMES = None


def js_runtimes() -> dict:
    """Runtimes yt-dlp may use to solve YouTube's player JavaScript."""
    global JS_RUNTIMES
    if JS_RUNTIMES is None:
        found = {"deno": {}}
        for name in ("node", "bun", "quickjs"):
            path = shutil.which(name)
            if path:
                found[name] = {"path": path}
        JS_RUNTIMES = found
    return JS_RUNTIMES


def base_opts(browser: str, cookiefile: str | None = None) -> dict:
    opts = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,   # a video inside a playlist link -> just that video
        "playlistend": 20,    # cap for real playlists / carousels
        "js_runtimes": js_runtimes(),
        # Without a timeout a stalled connection hangs the job forever.
        "socket_timeout": 20,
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
    """Return (url, browser, mode, extras, cookies, error)."""
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if url and "://" not in url and not is_local_ref(url):
        url = "https://" + url
    browser = (data.get("browser") or "").strip().lower()
    mode = (data.get("mode") or "video").strip().lower()
    raw = data.get("extras") or {}
    extras = {k: bool(raw.get(k)) for k in ("cover", "subs", "text")}
    cookies = data.get("cookies") or ""
    if not isinstance(cookies, str):
        cookies = ""
    cookies = cookies.strip()

    err = None
    parsed = urlparse(url)
    doc_page = (mode in ("files", "everything") and parsed.scheme in ("http", "https")
                and bool(parsed.hostname))
    media_link = parsed.scheme in ("http", "https") and bool(parsed.hostname) and is_media_url(url)
    local = is_local_ref(url)
    if local and not list_path(url):
        err = "That file wasn't found" if not local_path(url) else "That file isn't an HTML list"
    elif not local and not site_for(url) and not is_doc_url(url) and not doc_page and not media_link:
        err = "Link not supported"
    elif browser not in ("", "chrome", "firefox", "edge", "safari"):
        err = "Unsupported browser"
    elif mode not in MODES:
        err = "Unsupported type"
    elif len(cookies) > COOKIE_MAX:
        err = "Cookies file is too large"
    elif cookies:
        first = cookies.split("\n", 1)[0].lower()
        if "netscape" not in first and "http cookie file" not in first:
            domain = matched_domain(url) or (urlparse(url).hostname or "")
            converted = (
                header_to_netscape(cookies, domain)
                if "\n" not in cookies and "\t" not in cookies and "=" in cookies and domain
                else None
            )
            if converted:
                cookies = converted
            else:
                err = "Not a cookies.txt file or Cookie header"
    return url, browser, mode, extras, cookies, err


def what_for(url: str) -> str:
    return "song" if (urlparse(url).hostname or "").lower() == "music.youtube.com" else "video"


def is_youtube_playlist(url: str) -> bool:
    """True for an explicit YouTube playlist page (music. or regular)."""
    try:
        p = urlparse(url)
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    if host != "youtube.com" and not host.endswith(".youtube.com"):
        return False
    return p.path.rstrip("/") == "/playlist" and "list=" in (p.query or "")


def tidy_song_names(folder: str):
    """Turn 'Singer - Topic - Title' into 'Singer - Title' after a song download."""
    for name in os.listdir(folder):
        fixed = re.sub(r"^(.*?) - Topic - ", r"\1 - ", name)
        if fixed == name:
            continue
        src, dst = os.path.join(folder, name), os.path.join(folder, fixed)
        if not os.path.exists(dst):
            try:
                os.replace(src, dst)
            except OSError:
                pass


class PlaylistAuthError(Exception):
    """A playlist-wide login problem, not one dead entry."""


_PLAYLIST_AUTH_CLS = None

PLAYLIST_LOGIN_MSG = ("That playlist needs a fresh YouTube login — sign in to the "
                      "account that can open it, or import cookies.txt from it")
PLAYLIST_PRIVATE_MSG = ("That playlist is private — sign in to the account that "
                        "can open it, or import cookies.txt from it")
PLAYLIST_EMPTY_MSG = ("None of that playlist's songs are available — they are private "
                      "or removed. Sign in to the account that can open it, or import cookies.txt")


def _playlist_auth_error(message: str) -> Exception:
    """Build an error that yt-dlp re-raises through ignoreerrors.

    Any other exception raised from the logger would be swallowed as one
    skipped entry, so the playlist would keep grinding through every song.
    """
    global _PLAYLIST_AUTH_CLS
    if _PLAYLIST_AUTH_CLS is None:
        from yt_dlp.utils import DownloadCancelled
        _PLAYLIST_AUTH_CLS = type("PlaylistAuthCancelled", (DownloadCancelled, PlaylistAuthError), {})
    return _PLAYLIST_AUTH_CLS(message)


def _playlist_fatal(msg: str) -> str:
    """User-facing message when this error means the whole playlist is locked."""
    low = str(msg).lower().replace("\u2019", "'")
    if "not a bot" in low or "captcha" in low:
        return PLAYLIST_LOGIN_MSG
    if any(k in low for k in ("playlist is private", "playlist does not exist",
                              "requires authentication")):
        return PLAYLIST_PRIVATE_MSG
    return ""


_DEBUG_ID = re.compile(r"^\[[^\]]+\]\s+([0-9A-Za-z_-]{11}):\s")
_ERROR_HAS_ID = re.compile(r"\[[^\]]*\]\s*[0-9A-Za-z_-]{6,}:")


class _YtdlErrors:
    """Collects yt-dlp error lines instead of printing them.

    Used with ignoreerrors on playlists so one private or region-locked
    entry doesn't cancel the rest; the lines become the skipped list.
    """

    def __init__(self, sink: list):
        self.sink = sink
        self.entry_id = ""

    def debug(self, msg):
        # Screen output names the song being handled; remember it so an
        # error line without a video id can still be retried by id.
        match = _DEBUG_ID.match(str(msg))
        if match:
            self.entry_id = match.group(1)

    def info(self, msg):
        pass

    def warning(self, msg):
        pass

    def error(self, msg):
        text = str(msg)
        fatal = _playlist_fatal(text)
        if fatal:
            self.sink.append(text)
            raise _playlist_auth_error(fatal)
        if self.entry_id and not _ERROR_HAS_ID.search(text):
            text = f"ERROR: [youtube] {self.entry_id}: {re.sub(r'^ERROR:\s*', '', text)}"
        self.sink.append(text)


def playlist_probe(url: str, browser: str, cookies: str, job=None):
    """Flat-check a playlist before downloading it: (songs, problem, title).

    A private, deleted or empty playlist is caught here in seconds, so the
    job warns instead of downloading nothing for minutes.
    """
    def probe(b, c):
        with cookie_file(c) as cookiefile:
            opts = {**base_opts(b, cookiefile), "skip_download": True,
                    "extract_flat": "in_playlist", "playlistend": 50, "socket_timeout": 20,
                    "extractor_retries": 1}
            if job is not None:
                opts["match_filter"] = _cancel_filter(job)
            with YoutubeDL(opts) as ydl:
                return ydl.extract_info(url, download=False)

    try:
        meta = probe(browser, cookies)
    except Exception as e:
        if _is_cancelled(job):
            raise JobCancelled()
        if is_youtube(url) and (cookies or browser):
            try:
                meta = probe("", "")
            except Exception:
                return {}, friendly(e, "playlist"), ""
        return {}, friendly(e, "playlist"), ""
    songs = {}
    for entry in (meta or {}).get("entries") or []:
        if entry and entry.get("id"):
            songs[entry["id"]] = {
                "title": entry.get("title") or entry["id"],
                "uploader": entry.get("uploader") or entry.get("channel") or "",
                "duration": entry.get("duration") or 0,
            }
    title = (meta or {}).get("title") or ""
    if "entries" in (meta or {}) and not songs:
        return {}, "That playlist has no visible songs — it is private or empty", ""
    placeholders = {"[private video]", "[deleted video]"}
    if songs and all((v["title"] or "").strip().lower() in placeholders for v in songs.values()):
        return {}, PLAYLIST_EMPTY_MSG, ""
    return songs, None, title


def playlist_titles(url: str, browser: str, cookies: str, job=None) -> dict:
    """Cheap flat listing of a playlist: video id -> title, uploader, duration."""
    songs, _problem, _title = playlist_probe(url, browser, cookies, job)
    return songs


def short_reason(msg: str) -> str:
    text = msg.strip()
    low = text.lower()
    if "private" in low:
        return "Private video"
    if "country" in low or "region" in low or "geo" in low:
        return "Not available in your region"
    if "members-only" in low or "join this channel" in low:
        return "Members-only video"
    if "age" in low and ("restrict" in low or "confirm" in low):
        return "Age-restricted"
    if "sign in" in low or "login" in low or "logged in" in low:
        return "Needs a login"
    if "removed" in low or "deleted" in low or "terminated" in low or "unavailable" in low:
        return "Unavailable"
    return re.sub(r"^ERROR:\s*", "", text)[:120]


LOCKED_REASONS = ("Needs a login", "Private video", "Members-only video", "Age-restricted")


def _locked_out(errors: list) -> bool:
    """True when every skipped entry failed for a login/private reason.

    No retry pass or re-upload search can fix that, so the playlist should
    warn right away instead of grinding through every song.
    """
    reasons = [short_reason(reason) for _vid, reason in parse_skips(errors)]
    return bool(reasons) and all(r in LOCKED_REASONS for r in reasons)


def _finished(folder: str) -> bool:
    return any(os.path.isfile(os.path.join(folder, f)) and not f.endswith((".part", ".ytdl"))
               for f in os.listdir(folder))


def parse_skips(errors: list) -> list:
    """Unique (video id, reason) pairs from collected yt-dlp error lines."""
    out, seen = [], set()
    for raw in errors:
        msg = re.sub(r"^ERROR:\s*", "", str(raw)).strip()
        match = re.search(r"\[[^\]]*\]\s*([\w-]{6,}):\s*(.*)$", msg)
        vid, reason = (match.group(1), match.group(2)) if match else ("", msg)
        key = vid or msg
        if key in seen:
            continue
        seen.add(key)
        out.append((vid, reason))
    return out


SEARCH_BANNED = ("cover", "live at", "live from", "(live", "remix", "instrumental",
                 "karaoke", "reaction", "slowed", "nightcore", "8d audio", "mashup",
                 "tutorial", "guitar lesson", "piano version", "1 hour", "10 hours",
                 "loop", "live lounge")
MAX_ALTERNATES = 30
SKIP_RETRY_COOLDOWN = 20


def song_tokens(text: str) -> list:
    return [t for t in re.findall(r"[a-z0-9]+", (text or "").lower())]


def pick_alternate(entries: list, title: str, artist: str, duration: float):
    """Best alternate upload for a dead song, or None.

    Keeps only clips whose title contains the whole song name, rejects
    covers/live/loops, and prefers official channels and matching lengths.
    """
    want = song_tokens(title)
    if not want:
        return None
    best = None
    for entry in entries or []:
        if not entry or not entry.get("title"):
            continue
        low = entry["title"].lower()
        if any(b in low for b in SEARCH_BANNED):
            continue
        have = set(song_tokens(entry["title"]))
        if not all(t in have for t in want):
            continue
        secs = entry.get("duration") or 0
        if secs and not 60 <= secs <= 900:
            continue
        if duration and secs and abs(secs - duration) > 30:
            continue
        uploader = (entry.get("uploader") or entry.get("channel") or "").lower()
        score = 0
        if uploader.endswith("- topic"):
            score += 30
        if "vevo" in uploader:
            score += 20
        if artist and artist.lower() in uploader:
            score += 10
        if duration and secs and abs(secs - duration) <= 5:
            score += 5
        if best is None or score > best[0]:
            best = (score, entry)
    return best[1] if best else None


def write_skipped(folder: str, errors: list, titles: dict, replaced=()):
    """Add 'skipped songs.txt' so the user sees what the playlist left out.

    Every line carries the video link, so the exact song can be retried later
    even when another artist has a song with the same title.
    """
    lines = []
    for vid, reason in parse_skips(errors):
        info = titles.get(vid) or {}
        label = info.get("title") if isinstance(info, dict) else info
        if not vid:
            lines.append(f"Unknown song — {short_reason(reason)}")
        elif label:
            lines.append(f"{label} — {short_reason(reason)} — https://music.youtube.com/watch?v={vid}")
        else:
            lines.append(f"https://music.youtube.com/watch?v={vid} — {short_reason(reason)}")
    done = sum(1 for f in os.listdir(folder)
               if os.path.isfile(os.path.join(folder, f)) and not f.endswith((".part", ".ytdl", ".txt")))
    header = f"Downloaded {done} of {done + len(lines)} songs; skipped {len(lines)}:\n\n"
    text = header + "\n".join(lines) + "\n"
    if replaced:
        text += "\nReplaced with an alternate upload:\n\n"
        text += "\n".join(f"{title} — {uploader or 'alternate upload'} — {found}"
                          for title, uploader, found in replaced) + "\n"
    with open(os.path.join(folder, "skipped songs.txt"), "w", encoding="utf-8") as fh:
        fh.write(text)
    return len(lines)


def is_youtube(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in ("youtube.com", "youtu.be"))


def friendly(exc: Exception, what: str = "video", mode: str = "video") -> str:
    if isinstance(exc, DocError):
        return str(exc)
    msg = re.sub(r"\x1b\[[0-9;]*m", "", str(exc)).lower()
    if "ffmpeg" in msg:
        return "Needs ffmpeg installed"
    if "could not copy" in msg or "cookie database" in msg:
        return "Can't read Edge/Chrome cookies. Export a cookies.txt file instead"
    if "dpapi" in msg or "failed to decrypt" in msg:
        return "Chrome/Edge cookies are locked by Windows. Use Firefox, or import cookies.txt"
    if "cookie" in msg and ("load" in msg or "read" in msg or "decode" in msg):
        return "Couldn't read those cookies. Re-export cookies.txt"
    if "instagram" in msg:
        return "Instagram needs a login. Import cookies.txt or reuse a browser login"
    if "drm protected" in msg:
        if what == "song":
            return "That song is DRM-protected on YouTube Music. Try its regular YouTube video instead"
        return "That video is DRM-protected"
    if "requested format is not available" in msg:
        if mode == "audio":
            return f"That {what} has no separate audio track"
        if mode == "image":
            return "No pictures on this page"
        if what == "song":
            return "That song has no downloadable video. Choose Audio instead"
        return f"That {what} has no downloadable video"
    if "available in your country" in msg or "geo restricted" in msg or "geo-restricted" in msg:
        return f"That {what} isn't available in your country"
    if "rate-limited" in msg or "isn't available, try again later" in msg:
        return "YouTube is rate-limiting this browser login. Try again later, or sign out of YouTube in Edge"
    if "members-only" in msg or "join this channel" in msg:
        return "That's a members-only upload — it needs the matching YouTube login"
    if "video unavailable" in msg or "this video is unavailable" in msg or "has been removed" in msg or "no longer available" in msg:
        return f"That {what} is private, removed, or region-locked"
    if what == "playlist" and any(k in msg for k in ("private", "sign in", "login", "log in",
                                                     "not a bot", "captcha", "members-only")):
        return "That playlist is private — sign in to the account that can open it, or import cookies.txt"
    if what == "playlist" and any(k in msg for k in ("does not exist", "unavailable", "removed",
                                                     "deleted", "404")):
        return "That playlist is private or deleted — check the link, or import cookies.txt from the owner's account"
    if any(k in msg for k in ("log in", "login", "sign in", "private", "not a bot", "captcha")):
        return "Needs a login. Import cookies.txt or reuse a browser login"
    return f"Couldn't get that {what}"


def media_kinds(info) -> set:
    """Which media kinds a yt-dlp info dict offers."""
    kinds = set()
    for f in info.get("formats") or []:
        ext = (f.get("ext") or "").lower()
        vcodec, acodec = f.get("vcodec"), f.get("acodec")
        if ext in IMAGE_EXTS:
            kinds.add("image")
        elif vcodec not in (None, "none"):
            kinds.add("video")
        elif acodec not in (None, "none"):
            kinds.add("audio")
    return kinds


def page_kinds(meta) -> set:
    entries = [e for e in (meta or {}).get("entries") or [] if e]
    kinds = set()
    for info in entries or [meta or {}]:
        kinds |= media_kinds(info)
    return kinds


def safe_name(text: str, fallback: str = "cover") -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", text or "").strip()
    return name[:120].strip() or fallback


# --- Documents -------------------------------------------------------------
# Direct file links, documents linked from any page (journals, course sites),
# and Scribd previews assembled from the viewer's own page images.
DOC_EXTS = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
            ".csv", ".txt", ".rtf", ".odt", ".ods", ".odp", ".epub"}
DOC_TYPES = {
    "application/pdf": ".pdf",
    "application/msword": ".doc",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.ms-excel": ".xls",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-powerpoint": ".ppt",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "text/csv": ".csv",
    "text/plain": ".txt",
    "application/epub+zip": ".epub",
    "application/rtf": ".rtf",
    "application/vnd.oasis.opendocument.text": ".odt",
    "application/vnd.oasis.opendocument.spreadsheet": ".ods",
    "application/vnd.oasis.opendocument.presentation": ".odp",
}
DOC_HTML_TYPES = {"text/html", "application/xhtml+xml"}
DOC_LIMIT = 150_000_000
DOC_MAX_LINKS = 10
DOC_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0")
LINK_ATTR = re.compile(r'(?:href|content)\s*=\s*["\']([^"\']+)["\']', re.I)
HTML_TOKEN = re.compile(r"<(/?)(\w+)([^>]*)>", re.S)


class DocError(Exception):
    """A document failure whose message is already user-facing."""


def is_doc_url(url: str) -> bool:
    try:
        return os.path.splitext(urlparse(url).path)[1].lower() in DOC_EXTS
    except ValueError:
        return False


MEDIA_EXTS = {
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".heic", ".bmp", ".svg",
    ".mp4", ".webm", ".mov", ".mkv", ".m4v", ".avi",
    ".mp3", ".m4a", ".wav", ".ogg", ".oga", ".flac", ".opus", ".aac",
}
MEDIA_TYPES = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif",
    "image/webp": ".webp", "image/avif": ".avif", "image/heic": ".heic",
    "image/bmp": ".bmp", "image/svg+xml": ".svg",
    "video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov",
    "video/x-matroska": ".mkv", "video/x-msvideo": ".avi",
    "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/x-m4a": ".m4a",
    "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/ogg": ".ogg",
    "audio/flac": ".flac", "audio/aac": ".aac", "audio/opus": ".opus",
}
MEDIA_LIMIT = 2_000_000_000


def is_media_url(url: str) -> bool:
    try:
        return os.path.splitext(urlparse(url).path)[1].lower() in MEDIA_EXTS
    except ValueError:
        return False


def is_scribd(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host == "scribd.com" or host.endswith(".scribd.com")


def _public_url(url: str) -> bool:
    try:
        p = urlparse(url)
    except ValueError:
        return False
    return p.scheme in ("http", "https") and bool(p.hostname) and is_public_host(p.hostname)


def _cookie_header(cookies: str, url: str, page_url: str) -> str:
    """Cookies for url, but never for a third-party host linked off the page."""
    jar = netscape_cookies(cookies)
    host = (urlparse(url).hostname or "").lower()
    page = (urlparse(page_url).hostname or "").lower()
    if not jar or not host or not page:
        return ""
    if host == page or host.endswith("." + page) or page.endswith("." + host):
        return "; ".join(f"{k}={v}" for k, v in jar.items())
    return ""


def _get(url, cookies="", referer=None, timeout=40):
    if not _public_url(url):
        raise DocError("That link isn't on a public host")
    headers = {"User-Agent": DOC_UA, "Accept": "*/*"}
    if cookies:
        headers["Cookie"] = cookies
    if referer:
        headers["Referer"] = referer
    try:
        return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)
    except urllib.error.HTTPError as e:
        if e.code in (401, 402, 403):
            raise DocError("That file needs a login or isn't shared publicly")
        if e.code == 404:
            raise DocError("That file was not found")
        raise DocError("That site refused the download")
    except DocError:
        raise
    except Exception:
        raise DocError("Couldn't reach that site")


def _read(resp, limit: int):
    """Read a whole response (gzip-aware), enforcing the size cap. Closes it."""
    try:
        final = resp.geturl()
        if not _public_url(final):
            raise DocError("That link redirected off a public host")
        chunks, total = [], 0
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise DocError("That file is too large")
            chunks.append(chunk)
        raw = b"".join(chunks)
        if "gzip" in (resp.headers.get("Content-Encoding") or "").lower():
            raw = gzip.decompress(raw)
        return raw, final, (resp.headers.get_content_type() or "").lower()
    finally:
        resp.close()


def _cd_filename(header: str) -> str:
    m = re.search(r"filename\*\s*=\s*(?:UTF-8'')?([^;]+)", header or "", re.I)
    if not m:
        m = re.search(r'filename\s*=\s*"?([^";]+)"?', header or "", re.I)
    return m.group(1).strip().strip('"') if m else ""


def _doc_name(url: str, ctype: str, cd: str) -> str:
    cand = urllib.parse.unquote(_cd_filename(cd)) or urllib.parse.unquote(
        os.path.basename(urlparse(url).path))
    ext = os.path.splitext(cand)[1].lower()
    if ext in DOC_EXTS:
        return safe_name(cand, "document" + ext)
    guessed = DOC_TYPES.get(ctype) or ext
    if not guessed:
        return ""
    return safe_name(os.path.splitext(cand)[0] + guessed, "document" + guessed)


def _unique_path(path: str) -> str:
    base, ext = os.path.splitext(path)
    n = 1
    while os.path.exists(path):
        path = f"{base}-{n}{ext}"
        n += 1
    return path


def fetch_document(url: str, page_url: str, cookies: str, out_dir: str):
    """Save one document. Returns ("file", name) or ("page", html, final_url)."""
    resp = _get(url, _cookie_header(cookies, url, page_url),
                referer=page_url if page_url != url else None)
    ctype = (resp.headers.get_content_type() or "").lower()
    if not ctype or ctype in DOC_HTML_TYPES:
        raw, final, _ = _read(resp, 8_000_000)
        return ("page", raw.decode("utf-8", "replace"), final)
    name = _doc_name(resp.geturl(), ctype, resp.headers.get("Content-Disposition"))
    if not name:
        resp.close()
        raise DocError("That link isn't a document")
    raw, _, _ = _read(resp, DOC_LIMIT)
    path = _unique_path(os.path.join(out_dir, name))
    with open(path, "wb") as fh:
        fh.write(raw)
    return ("file", os.path.basename(path))


def _media_name(url: str, ctype: str, cd: str) -> str:
    if (ctype or "").split(";", 1)[0].strip().lower() in DOC_HTML_TYPES:
        return ""
    cand = urllib.parse.unquote(_cd_filename(cd)) or urllib.parse.unquote(
        os.path.basename(urlparse(url).path))
    ext = os.path.splitext(cand)[1].lower()
    if ext in MEDIA_EXTS:
        return safe_name(cand, "media" + ext)
    guessed = MEDIA_TYPES.get(ctype.split(";", 1)[0].strip())
    if not guessed:
        return ""
    return safe_name(os.path.splitext(cand)[0] + guessed, "media" + guessed)


def save_media(url: str, cookies: str, out_dir: str) -> str:
    """Download one media file exactly as-is (badges on images, clips, audio)."""
    resp = _get(url, _cookie_header(cookies, url, url))
    try:
        final = resp.geturl()
        if not _public_url(final):
            raise DocError("That link redirected off a public host")
        ctype = resp.headers.get_content_type() or ""
        name = _media_name(final, ctype, resp.headers.get("Content-Disposition"))
        if not name:
            raise DocError("That link isn't a media file")
        path = _unique_path(os.path.join(out_dir, name))
        total = 0
        with open(path, "wb") as fh:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MEDIA_LIMIT:
                    fh.close()
                    os.remove(path)
                    raise DocError("That file is too large")
                fh.write(chunk)
        return os.path.basename(path)
    finally:
        resp.close()


def _arxiv_pdf(url: str) -> bool:
    p = urlparse(url)
    return (p.hostname or "").lower() == "arxiv.org" and p.path.startswith("/pdf/")


def find_doc_links(page_url: str, page_html: str):
    """Document links on a page: hrefs, meta citation_pdf_url, arXiv PDFs."""
    found = []
    for m in LINK_ATTR.finditer(page_html or ""):
        raw = html_lib.unescape(m.group(1)).strip()
        if not raw or raw.startswith(("#", "javascript:", "mailto:", "data:")):
            continue
        try:
            target = urljoin(page_url, raw)
        except ValueError:
            continue
        if urlparse(target).scheme not in ("http", "https"):
            continue
        if (is_doc_url(target) or _arxiv_pdf(target)) and target not in found:
            found.append(target)
    return found[:DOC_MAX_LINKS]


def collect_documents(url: str, cookies: str, out_dir: str):
    """Save every document reachable from url into out_dir. Error message or None."""
    if is_scribd(url):
        try:
            scribd_pdf(url, cookies, out_dir)
        except DocError as e:
            return str(e)
        except Exception:
            return "Couldn't get that Scribd document"
        return None
    try:
        first = fetch_document(url, url, cookies, out_dir)
    except DocError as e:
        return str(e)
    if first[0] == "file":
        return None
    links = find_doc_links(first[2], first[1])
    if not links:
        return "No documents on this page"
    saved, first_error = 0, None
    for link in links:
        try:
            got = fetch_document(link, first[2], cookies, out_dir)
        except DocError as e:
            first_error = first_error or str(e)
            continue
        except Exception:
            continue
        if got[0] == "file":
            saved += 1
    if not saved:
        return first_error or "No documents on this page"
    return None


def check_documents(url: str, cookies: str):
    """Preflight for the extension: raise DocError unless something is downloadable."""
    if is_scribd(url):
        scribd_probe(url, cookies)
        return
    resp = _get(url, _cookie_header(cookies, url, url))
    ctype = (resp.headers.get_content_type() or "").lower()
    if ctype and ctype not in DOC_HTML_TYPES:
        resp.close()
        return
    raw, final, _ = _read(resp, 6_000_000)
    if not find_doc_links(final, raw.decode("utf-8", "replace")):
        raise DocError("No documents on this page")


# Scribd's viewer keeps every page in the embed HTML: image pages link full
# page scans, text pages ship a positioned text layer. Both become a PDF.
SCRIBD_ID = re.compile(r"scribd\.com/(?:document|embeds)/(\d+)", re.I)
SCRIBD_KEY = re.compile(r"access_key=(key-[A-Za-z0-9]+)")
SCRIBD_PAGE_KEY = re.compile(r'access_?key["\']?\s*[:=]\s*["\'](key-[A-Za-z0-9]+)')
SCRIBD_TITLE = re.compile(r'"document":\{"id":\d+,"page_count":\d+,"title":"((?:[^"\\]|\\.)*)"')
SCRIBD_COUNT = re.compile(r'"page_count":(\d+)')
SCRIBD_CONTENT = re.compile(
    r'contentUrl:\s*"(?:https?:)?//html\.scribd(?:assets)?\.com/([^"]+?/pages/(\d+)-[0-9a-f]+)\.jsonp"',
    re.I)
SCRIBD_MISSING = ("Scribd didn't expose this document. Open it, copy its Embed URL "
                  "(the /embeds/... one with access_key), and paste that here")


def _scribd_text(raw: str) -> str:
    text = html_lib.unescape(raw or "")
    return re.sub(r"[\ufffd\uf0b7]", "", text).strip()


def scribd_embed(url: str, cookies: str):
    """Fetch the embed viewer HTML, finding the access key when it isn't in url."""
    m = SCRIBD_ID.search(url)
    if not m:
        raise DocError("That link isn't a Scribd document")
    doc_id = m.group(1)
    key = SCRIBD_KEY.search(url)
    if not key:
        try:
            page_url = url if "/document/" in url else f"https://www.scribd.com/document/{doc_id}"
            raw, _, _ = _read(_get(page_url, _cookie_header(cookies, page_url, page_url)), 12_000_000)
            body = raw.decode("utf-8", "replace")
            key = SCRIBD_PAGE_KEY.search(body) or SCRIBD_KEY.search(body)
        except DocError:
            key = None
    params = "start_page=1&view_mode=scroll"
    if key:
        params += "&access_key=" + key.group(1)
    embed = f"https://www.scribd.com/embeds/{doc_id}/content?{params}"
    raw, _, ctype = _read(_get(embed, _cookie_header(cookies, embed, embed),
                               referer=embed), 25_000_000)
    if not ctype or ctype in DOC_HTML_TYPES:
        return raw.decode("utf-8", "replace")
    raise DocError("Scribd didn't return a viewer for that document")


def _scribd_spans(html):
    """Text spans with nesting intact: nested <span>s sit inside a positioned one."""
    spans, active, size, pos = [], [], 0, 0
    for m in HTML_TOKEN.finditer(html or ""):
        chunk = html[pos:m.start()]
        if chunk:
            for sp in active:
                if sp.get("open"):
                    sp["text"].append(chunk)
        pos = m.end()
        closing, tag, attrs = m.group(1), m.group(2).lower(), m.group(3) or ""
        if tag == "div":
            fs = re.search(r"font-size:\s*(\d+)px", attrs)
            if fs and not closing:
                size = int(fs.group(1))
            continue
        if tag != "span":
            continue
        if closing:
            if active:
                sp = active.pop()
                if sp.get("open"):
                    text = _scribd_text("".join(sp["text"]))
                    if text and text != "\xa0":
                        spans.append((sp["x"], sp["y"], sp["size"], re.sub(r"\s+", " ", text)))
            continue
        sm = re.search(r'left:\s*(\d+)px;top:\s*(\d+)px', attrs)
        if sm and len(active) < 8:
            active.append({"x": int(sm.group(1)), "y": int(sm.group(2)),
                           "size": size, "text": [], "open": True})
        else:
            active.append({})
    return spans


def _scribd_page(html):
    """(page number, text spans, image strips) for one page's HTML."""
    num_m = re.search(r'id="page(\d+)"', html or "")
    if not num_m:
        return None
    spans = _scribd_spans(html)
    strips = []
    for im in re.finditer(
            r'<img[^>]*style="([^"]*)"[^>]*orig="(?:https?:)?//html\.scribd(?:assets)?\.com/'
            r'([^"]+?/images/[^"]+?\.(?:jpe?g|png|webp))"', html or "", re.I):
        style, path = im.group(1), im.group(2)

        def px(prop):
            m = re.search(prop + r":\s*(\d+)px", style)
            return int(m.group(1)) if m else 0

        left, top, w, h = px("left"), px("top"), px("width"), px("height")
        # Small strips are rules/decoration; wide bands are scan slices.
        if w > 1 and h > 1 and w * h >= 10_000:
            url = "https://html.scribdassets.com/" + path
            if (left, top, w, h, url) not in strips:
                strips.append((left, top, w, h, url))
    return int(num_m.group(1)), spans, strips


def _scribd_jsonp_html(text: str) -> str:
    """Page assets are JSONP with the page HTML as a JSON string."""
    start = text.find('["')
    if start < 0:
        return text
    payload = text[start + 1:]
    end = payload.rfind('"')
    if end < 0:
        return text
    try:
        return json.loads(payload[:end + 1])
    except ValueError:
        return text.replace('\\"', '"')


def scribd_pages(body: str):
    """Map page number -> {'spans', 'strips', 'jsonp', 'ok'}."""
    pages = {}

    def entry(num):
        return pages.setdefault(num, {"spans": [], "strips": [], "jsonp": None, "ok": False})

    for part in re.split(r'<div class="outer_page', body or "")[1:]:
        got = _scribd_page(part)
        if not got:
            continue
        num, spans, strips = got
        e = entry(num)
        e["spans"] = spans or e["spans"]
        e["strips"] = strips or e["strips"]
        e["ok"] = True
    for m in SCRIBD_CONTENT.finditer(body or ""):
        entry(int(m.group(2)))["jsonp"] = "https://html.scribdassets.com/" + m.group(1) + ".jsonp"
    return pages


def _font(size: int):
    for name in ("arial.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def scribd_page_image(entry, tiles):
    """Draw one page: image strips first (z-index 1), then the text layer."""
    if not Image:
        return None
    im = Image.new("RGB", (902, 1167), "white")
    scale = 0.2  # the viewer lays text out on a 5x grid and scales it down
    for left, top, w, h, url in entry["strips"]:
        raw = tiles.get(url)
        if raw is None:
            try:
                raw, _, _ = _read(_get(url, timeout=30), 30_000_000)
            except Exception:
                raw = b""
            tiles[url] = raw
        if not raw:
            continue
        try:
            tile = Image.open(io.BytesIO(raw))
            tile.load()
        except Exception:
            continue
        size = (max(1, int(w * scale)), max(1, int(h * scale)))
        tile = tile.convert("RGB")
        if tile.size != size:
            tile = tile.resize(size, Image.LANCZOS)
        im.paste(tile, (int(left * scale), int(top * scale)))
    draw = ImageDraw.Draw(im)
    fonts = {}
    for x, y, size, text in entry["spans"]:
        px = max(7, int(size * scale))
        font = fonts.get(px)
        if font is None:
            font = fonts[px] = _font(px)
        draw.text((int(x * scale), int(y * scale)), text, fill="black", font=font, anchor="la")
    return im


def _jpeg_from_image(im) -> bytes:
    buf = io.BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=80, optimize=True)
    return buf.getvalue()


def write_pdf(path: str, pages):
    """Minimal PDF, one full-page JPEG per page. pages: [(raw, w, h, space)]."""
    count = len(pages)
    base = 3
    kids = " ".join(f"{base + i * 3} 0 R" for i in range(count))
    offsets = {}
    with open(path, "wb") as out:
        def put(num: int, body: bytes):
            offsets[num] = out.tell()
            out.write(f"{num} 0 obj\n".encode() + body + b"\nendobj\n")

        out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        put(1, b"<</Type /Catalog /Pages 2 0 R>>")
        put(2, f"<</Type /Pages /Count {count} /Kids[{kids}]>>".encode())
        for i, (raw, w, h, space) in enumerate(pages):
            page_n, content_n, image_n = base + i * 3, base + i * 3 + 1, base + i * 3 + 2
            stream = f"q {w} 0 0 {h} 0 0 cm /Im0 Do Q".encode()
            put(page_n, (f"<</Type /Page /Parent 2 0 R /MediaBox[0 0 {w} {h}] "
                         f"/Resources<</XObject<</Im0 {image_n} 0 R>>>> "
                         f"/Contents {content_n} 0 R>>").encode())
            put(content_n, f"<</Length {len(stream)}>>\nstream\n".encode() + stream + b"\nendstream")
            put(image_n, (f"<</Type /XObject /Subtype /Image /Width {w} /Height {h} "
                          f"/ColorSpace {space} /BitsPerComponent 8 /Filter /DCTDecode "
                          f"/Length {len(raw)}>>\nstream\n").encode() + raw + b"\nendstream")
        xref = out.tell()
        out.write(f"xref\n0 {base + count * 3}\n".encode())
        out.write(b"0000000000 65535 f \n")
        for n in range(1, base + count * 3):
            out.write(f"{offsets[n]:010d} 00000 n \n".encode())
        out.write(f"trailer\n<</Size {base + count * 3} /Root 1 0 R>>\n"
                  f"startxref\n{xref}\n%%EOF\n".encode())


def scribd_pdf(url: str, cookies: str, out_dir: str):
    if not Image:
        raise DocError("Saving Scribd previews needs Pillow. Install it or use the packaged app")
    body = scribd_embed(url, cookies)
    pages = scribd_pages(body)
    if not pages:
        raise DocError(SCRIBD_MISSING)
    title_m = SCRIBD_TITLE.search(body)
    title = ""
    if title_m:
        try:
            title = _scribd_text(json.loads('"' + title_m.group(1) + '"'))
        except ValueError:
            title = ""
    if not title:
        t = re.search(r"<title>(.*?)</title>", body, re.S)
        title = _scribd_text(re.sub(r"\s*\|\s*Scribd.*$", "", t.group(1))) if t else ""
    lazy = [(num, e["jsonp"]) for num, e in pages.items() if not e["ok"] and e["jsonp"]]

    def one(item):
        try:
            raw, _, _ = _read(_get(item[1]), 6_000_000)
            return item[0], _scribd_page(_scribd_jsonp_html(raw.decode("utf-8", "replace")))
        except Exception:
            return item[0], None

    if lazy:
        with ThreadPoolExecutor(max_workers=6) as pool:
            for num, got in pool.map(one, lazy):
                if got:
                    pages[num]["spans"], pages[num]["strips"] = got[1], got[2]
                    pages[num]["ok"] = True
    frames, tiles = [], {}
    for num in sorted(pages):
        entry = pages[num]
        if not entry["ok"]:
            continue
        im = scribd_page_image(entry, tiles)
        if im is not None:
            frames.append((_jpeg_from_image(im), im.size[0], im.size[1], "/DeviceRGB"))
    if not frames:
        raise DocError("Scribd didn't expose this document's pages")
    path = _unique_path(os.path.join(out_dir, safe_name(title or "Scribd document") + ".pdf"))
    write_pdf(path, frames)
    return os.path.basename(path)


def scribd_probe(url: str, cookies: str):
    body = scribd_embed(url, cookies)
    if not scribd_pages(body):
        raise DocError(SCRIBD_MISSING)


# --- Instagram profile pictures --------------------------------------------
# yt-dlp only lists an account's posts; the profile picture itself needs the
# web_profile_info endpoint that the site's own frontend calls.
IG_PROFILE_RE = re.compile(
    r"^https?://(?:www\.)?instagram\.com/(?P<user>[A-Za-z0-9._]{1,30})/?(?:[?#].*)?$", re.I
)
IG_RESERVED = {
    "p", "reel", "reels", "tv", "stories", "explore", "accounts", "direct",
    "about", "api", "graphql", "challenge", "developer", "legal", "privacy",
    "terms", "session", "web", "emails", "s", "share", "invites",
}
IG_APP_ID = "936619743392459"
IG_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36 Edg/131.0.0.0"
)


class ProfileError(Exception):
    pass


def instagram_username(url: str):
    m = IG_PROFILE_RE.match((url or "").strip())
    if not m:
        return None
    user = m.group("user")
    return None if user.lower() in IG_RESERVED else user


def netscape_cookies(text: str) -> dict:
    jar = {}
    for line in (text or "").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) >= 7:
            jar[parts[5]] = parts[6]
    return jar


def instagram_pic_url(username: str, cookies: str) -> str:
    """Return the HD profile picture URL for a public Instagram account."""
    headers = {
        "User-Agent": IG_UA,
        "x-ig-app-id": IG_APP_ID,
        "Accept": "*/*",
        "Referer": f"https://www.instagram.com/{username}/",
    }
    jar = netscape_cookies(cookies)
    if jar:
        headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in jar.items())
    api = f"https://www.instagram.com/api/v1/users/web_profile_info/?username={quote(username)}"
    try:
        req = urllib.request.Request(api, headers=headers)
        with urllib.request.urlopen(req, timeout=20) as r:
            data = json.loads(r.read(2_000_000))
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise ProfileError("Instagram is rate-limiting right now. Try again in a few minutes")
        if e.code == 404:
            raise ProfileError("Username not found")
        if e.code in (401, 403):
            raise ProfileError("Instagram needs a login. Import cookies.txt or reuse a browser login")
        raise ProfileError("Couldn't get that profile")
    except ValueError:
        raise ProfileError("Instagram needs a login. Import cookies.txt or reuse a browser login")
    except Exception:
        raise ProfileError("Couldn't get that profile")
    user = ((data or {}).get("data") or {}).get("user") or {}
    pic = user.get("profile_pic_url_hd") or user.get("profile_pic_url")
    if not pic:
        raise ProfileError("Username not found" if not user else "This profile has no public picture")
    return pic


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
    "running": False, "cancel": False, "port": None, "browser": None, "pid": None,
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
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    _edge_set(pid=proc.pid)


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


# --- page lifecycle: closing the last tab stops the app and its Edge --------
TAB_STALE = 15  # a tab that stops sending heartbeats was closed or crashed
TAB_GRACE = 5   # brief wait so a reload can register the new page first
PAGE_TOKEN = secrets.token_urlsafe(18)
TABS = {}
TABS_SEEN = False
STOP_AT = None
TABS_LOCK = threading.Lock()


def tab_alive(tab: str):
    global STOP_AT, TABS_SEEN
    with TABS_LOCK:
        TABS[tab] = time.time()
        TABS_SEEN = True
        STOP_AT = None


def tab_leave(tab: str):
    global STOP_AT
    with TABS_LOCK:
        TABS.pop(tab, None)
        STOP_AT = None if TABS else time.time() + TAB_GRACE


def stop_edge():
    live = _live_edge()
    if live:
        _close_edge(*live)
    with EDGE_LOCK:
        port, browser = EDGE_STATE["port"], EDGE_STATE["browser"]
        pid = EDGE_STATE["pid"] if EDGE_STATE["running"] else None
    if port and browser:
        _close_edge(port, browser)
    if pid and os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        )


def stop_for_good():
    try:
        stop_edge()
    finally:
        os._exit(0)


def reap_tabs():
    """Stop the server once the last browser tab is gone."""
    global STOP_AT
    while True:
        time.sleep(0.75)
        drain_kills()
        now = time.time()
        with EXT_BUSY_LOCK:
            busy = EXT_BUSY > 0 and now - EXT_BUSY_AT < 3600
        if busy or jobs_busy():
            continue
        due = False
        with TABS_LOCK:
            stale = [k for k, seen in TABS.items() if now - seen > TAB_STALE]
            for tab in stale:
                del TABS[tab]
            if stale and not TABS and STOP_AT is None:
                STOP_AT = now + TAB_GRACE
            if not TABS and TABS_SEEN and STOP_AT is not None and now >= STOP_AT:
                due = True
        if due:
            stop_for_good()


def fetch_image(url, limit: int):
    """Download an image from a public https host. Returns (bytes, mime) or None."""
    if not url or not url.startswith("https://"):
        return None
    if not is_public_host(urlparse(url).hostname or ""):
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20) as r:
            final = urlparse(r.geturl())
            if final.scheme != "https" or not is_public_host(final.hostname or ""):
                return None
            ctype = r.headers.get_content_type()
            if not ctype.startswith("image/"):
                return None
            return r.read(limit), ctype
    except Exception:
        return None


def fetch_thumb(url):
    """Download the thumbnail server-side (sites often block hotlinking) as a data URI."""
    got = fetch_image(url, 3_000_000)
    if not got:
        return None
    raw, ctype = got
    return f"data:{ctype};base64,{base64.b64encode(raw).decode()}"


@app.get("/")
def index():
    return PAGE.replace("__AWP_TOKEN__", PAGE_TOKEN)


@app.get("/favicon.svg")
def favicon():
    return FAVICON, 200, {"Content-Type": "image/svg+xml"}


@app.post("/alive")
def alive():
    if not request.is_json:
        return jsonify(error="JSON required"), 415
    data = request.get_json(silent=True) or {}
    if data.get("token") != PAGE_TOKEN:
        return jsonify(error="Forbidden"), 403
    tab = str(data.get("tab") or "")[:64]
    if not tab:
        return jsonify(error="Missing tab"), 400
    tab_alive(tab)
    return jsonify(ok=True)


@app.post("/leave")
def leave():
    if not request.is_json:
        return jsonify(error="JSON required"), 415
    data = request.get_json(silent=True) or {}
    if data.get("token") != PAGE_TOKEN:
        return jsonify(error="Forbidden"), 403
    tab_leave(str(data.get("tab") or "")[:64])
    return jsonify(ok=True)


@app.get("/sites")
def sites():
    return jsonify(site_list())


@app.post("/info")
def info():
    url, browser, _, _, cookies, error = read_request()
    if error:
        return jsonify(error=error), 400

    path = list_path(url)
    if path:
        try:
            rows = list_rows(read_list_file(path))
        except OSError:
            return jsonify(error="Couldn't read that list"), 400
        return jsonify(site="Local list", uploader=os.path.basename(path), duration=None,
                       count=len(rows), thumb=None)

    user = instagram_username(url)
    if user:
        try:
            pic = instagram_pic_url(user, cookies)
        except ProfileError as e:
            return jsonify(error=str(e)), 400
        return jsonify(site=site_for(url), uploader="@" + user, duration=None, count=1, thumb=fetch_thumb(pic))

    def once(b, c):
        with cookie_file(c) as cookiefile:
            opts = base_opts(b, cookiefile)
            opts["skip_download"] = True
            with YoutubeDL(opts) as ydl:
                return ydl.extract_info(url, download=False)

    try:
        meta = once(browser, cookies)
    except Exception as e:
        if is_youtube(url) and (cookies or browser):
            try:
                meta = once("", "")
            except Exception:
                return jsonify(error=friendly(e, what_for(url))), 400
        else:
            return jsonify(error=friendly(e, what_for(url))), 400

    entries = [e for e in (meta.get("entries") or []) if e]
    first = entries[0] if entries else meta
    return jsonify(
        site=site_for(url),
        uploader=first.get("uploader") or first.get("channel") or meta.get("uploader") or "",
        duration=first.get("duration"),
        count=len(entries) or 1,
        thumb=fetch_thumb(first.get("thumbnail") or meta.get("thumbnail")),
    )


# --- download queue: one record per download, shown in the app and extension --
JOBS = {}
JOBS_LOCK = threading.Lock()
JOB_KEEP = 900        # finished jobs stay visible for 15 minutes
JOB_ACTIVE = ("queued", "running")
JOB_STALE = 7200      # a running job that stopped reporting is not kept alive
JOB_QUEUE_TTL = 600   # a ticket that never started is dropped after 10 minutes
JOB_STALL = 300       # a running job with no progress for 5 minutes is marked failed


def job_new(url, mode, source):
    now = time.time()
    job = {
        "id": secrets.token_hex(5), "url": url, "mode": mode, "source": source,
        "title": "", "item": "", "status": "queued", "progress": None,
        "speed": None, "eta": None, "entries_done": 0, "entries_total": None,
        "skipped": 0, "note": "", "error": "", "file": "", "cancel": False,
        "started": now, "updated": now, "finished": None,
    }
    with JOBS_LOCK:
        for old in [k for k, j in JOBS.items()
                    if j["finished"] and now - j["finished"] > JOB_KEEP]:
            del JOBS[old]
        JOBS[job["id"]] = job
    return job


def job_set(job, **fields):
    if job is None:
        return
    with JOBS_LOCK:
        job.update(fields)
        job["updated"] = time.time()


def job_done(job, file_name=""):
    job_set(job, status="done", progress=1.0, speed=None, eta=None,
            note="", file=file_name, finished=time.time())


def job_fail(job, message):
    job_set(job, status="error", error=message, note="", speed=None, eta=None,
            finished=time.time())


def job_cancelled(job):
    job_set(job, status="cancelled", error="Cancelled", note="", speed=None, eta=None,
            finished=time.time())


class JobCancelled(Exception):
    """Raised from progress hooks so yt-dlp aborts the running download."""


def _is_cancelled(job) -> bool:
    return bool(job and job.get("cancel"))


def _abort_ytdl():
    # yt-dlp re-raises this one through ignoreerrors, so a playlist stops at
    # the current song instead of failing its way through every entry.
    from yt_dlp.utils import DownloadCancelled
    return DownloadCancelled("Cancelled")


def _cancel_filter(job):
    """match_filter that aborts a flat playlist listing on cancel."""
    def match(*_args, **_kwargs):
        if _is_cancelled(job):
            raise _abort_ytdl()
        return None
    return match


def _as_int(value):
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def _job_progress(job):
    """yt-dlp progress hook -> queue record (bytes, percent, song x of y)."""
    def hook(d):
        if _is_cancelled(job):
            raise _abort_ytdl()
        if job is None or job.get("status") == "error":
            return
        try:
            info = d.get("info_dict") or {}
            title = info.get("title") or ""
            playlist = info.get("playlist_title") or info.get("playlist") or ""
            idx = _as_int(info.get("playlist_index"))
            n = _as_int(info.get("n_entries") or info.get("playlist_count"))
            fields = {}
            if playlist:
                fields["title"] = playlist
                fields["item"] = title
            elif title:
                fields["title"] = title
            if n:
                fields["entries_total"] = n
            status = d.get("status")
            if status == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                got = d.get("downloaded_bytes") or 0
                frac = (got / total) if total else None
                fields.update(status="running", speed=d.get("speed"), eta=d.get("eta"))
                if idx and n:
                    fields.update(entries_done=idx - 1,
                                  progress=min(1.0, (idx - 1 + (frac or 0)) / n))
                else:
                    fields["progress"] = frac
            elif status == "finished":
                fields.update(status="running", speed=None, eta=None)
                if idx and n:
                    fields.update(entries_done=idx, progress=min(1.0, idx / n))
            if fields:
                job_set(job, **fields)
        except Exception:
            pass
    return hook


def _job_pp(job):
    def hook(d):
        if _is_cancelled(job):
            raise _abort_ytdl()
        if job is None or job.get("status") == "error":
            return
        try:
            name = (d.get("postprocessor") or "").lower()
            if d.get("status") == "started" and name:
                job_set(job, note="Converting…" if "ffmpeg" in name else "Finishing…")
            elif d.get("status") == "finished":
                job_set(job, note="")
        except Exception:
            pass
    return hook


def _job_expire_queued(now):
    for j in JOBS.values():
        if j["status"] == "queued" and now - j["started"] > JOB_QUEUE_TTL:
            j.update(status="error", error="Never started", finished=now, updated=now)


WORKERS = {}          # job id -> temp folder of its running download
WORKERS_LOCK = threading.Lock()
KILL_QUEUE = []       # stalled job ids waiting for their child processes to be killed
KILL_LOCK = threading.Lock()


def _job_stall(now):
    # A dead connection can leave a worker thread hung with no progress hook
    # ever firing; without this the row says "Downloading…" forever.
    for j in JOBS.values():
        if j["status"] == "running" and now - j["updated"] > JOB_STALL:
            j.update(status="error", note="", speed=None, eta=None, finished=now, updated=now,
                     error=f"Download stalled — no progress for {JOB_STALL // 60} minutes")
            with KILL_LOCK:
                KILL_QUEUE.append(j["id"])


def _kill_worker(job_id):
    """Tree-kill the child processes (ffmpeg etc.) of one stalled job.

    Python can't cancel a thread, but the heavy children are subprocesses and
    their command line carries this job's unique temp folder — so only this
    job's processes match, never another concurrent download's.
    """
    if os.name != "nt" or not job_id:
        return
    with WORKERS_LOCK:
        tmp = WORKERS.get(job_id)
        if not tmp:
            return
        WORKERS.pop(job_id, None)
    # -Command ignores trailing argv, so the values travel as environment vars.
    script = (
        "$app = [int]$env:AWP_APP_PID; $mark = $env:AWP_MARK; "
        "Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -eq $app -and "
        "$_.CommandLine -and $_.CommandLine.Contains($mark) } | "
        "ForEach-Object { taskkill /F /T /PID $_.ProcessId }"
    )
    env = dict(os.environ, AWP_APP_PID=str(os.getpid()), AWP_MARK=tmp)
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
            check=False,
        )
    except Exception:
        pass


def drain_kills():
    """Run queued stalls outside JOBS_LOCK: killing a process can take seconds."""
    with KILL_LOCK:
        ids = list(KILL_QUEUE)
        KILL_QUEUE.clear()
    for job_id in ids:
        _kill_worker(job_id)


def jobs_public():
    now = time.time()
    with JOBS_LOCK:
        _job_expire_queued(now)
        _job_stall(now)
        for k in [k for k, j in JOBS.items()
                  if j["finished"] and now - j["finished"] > JOB_KEEP]:
            del JOBS[k]
        items = [dict(j) for j in JOBS.values()]
    items.sort(key=lambda j: (j["status"] not in JOB_ACTIVE,
                              j["started"] if j["status"] in JOB_ACTIVE else -j["started"]))
    return items


def jobs_busy():
    now = time.time()
    with JOBS_LOCK:
        _job_expire_queued(now)
        _job_stall(now)
        return any(j["status"] in JOB_ACTIVE and now - j["updated"] < JOB_STALE
                   for j in JOBS.values())


def download_response(url, browser, mode, extras, cookies, done=None, job=None, keep=None):
    tmp = tempfile.mkdtemp(prefix="aim_with_purpose_")
    handed_off = False
    failure = None
    what = what_for(url)
    whole = False
    playlist_title = ""
    if _is_cancelled(job):
        job_cancelled(job)
        shutil.rmtree(tmp, ignore_errors=True)
        if done:
            done()
        return jsonify(error="Cancelled"), 409
    job_set(job, status="running", error="", finished=None, note="Reading…")
    worker_key = job.get("id") if job else None
    if worker_key:
        with WORKERS_LOCK:
            WORKERS[worker_key] = tmp

    def retire_worker():
        if worker_key:
            with WORKERS_LOCK:
                WORKERS.pop(worker_key, None)

    try:
        user = instagram_username(url)
        if user:
            # A profile link means "give me this account's picture".
            job_set(job, note="Profile picture")
            try:
                pic = instagram_pic_url(user, cookies)
            except ProfileError as e:
                job_fail(job, str(e))
                return jsonify(error=str(e)), 400
            got = fetch_image(pic, 15_000_000)
            if not got:
                job_fail(job, "Couldn't download that profile picture")
                return jsonify(error="Couldn't download that profile picture"), 400
            raw, ctype = got
            ext = {"image/png": "png", "image/webp": "webp"}.get(ctype, "jpg")
            with open(os.path.join(tmp, f"{user}.{ext}"), "wb") as fh:
                fh.write(raw)
        elif is_media_url(url):
            job_set(job, note="Saving file")
            try:
                save_media(url, cookies, tmp)
            except DocError as e:
                failure = e
        elif mode == "files" or ((is_doc_url(url) or is_scribd(url)) and mode != "everything"):
            job_set(job, note="Collecting files")
            doc_error = collect_documents(url, cookies, tmp)
            if doc_error:
                failure = DocError(doc_error)
        else:
            def extract(b, c):
                with cookie_file(c) as cookiefile:
                    opts = {**base_opts(b, cookiefile), "skip_download": True, "socket_timeout": 20}
                    with YoutubeDL(opts) as ydl:
                        return ydl.extract_info(url, download=False)

            def extract_any():
                try:
                    return extract(browser, cookies)
                except Exception:
                    if is_youtube(url) and (cookies or browser):
                        return extract("", "")
                    raise

            def first_info(meta):
                entries = [e for e in (meta or {}).get("entries") or [] if e]
                return entries[0] if entries else (meta or {})

            def fetch_cover(info) -> bool:
                thumb = (info or {}).get("thumbnail")
                got = fetch_image(thumb, 15_000_000) if thumb else None
                if not got:
                    return False
                raw, ctype = got
                ext = {"image/png": "png", "image/webp": "webp"}.get(ctype, "jpg")
                with open(os.path.join(tmp, f"{safe_name(info.get('title'))}.{ext}"), "wb") as fh:
                    fh.write(raw)
                return True

            def run(b, c, fmt, *, merge=False, thumbnail=False, subs=False, text=False,
                    ignore=False, title_name=False, skip=None):
                with cookie_file(c) as cookiefile:
                    opts = {
                        **base_opts(b, cookiefile),
                        "outtmpl": os.path.join(
                            tmp,
                            "%(artist,uploader)s - %(title)s.%(ext)s" if title_name
                            else "%(id)s.%(ext)s",
                        ),
                        "format": fmt,
                        # A dead connection otherwise hangs this job forever.
                        "socket_timeout": 30,
                    }
                    if is_youtube_playlist(url):
                        opts["playlistend"] = None  # an explicit playlist means every song
                        # Process entries as they arrive: a 300-song playlist
                        # otherwise lists every song before the first download.
                        opts["lazy_playlist"] = True
                        # Fail each entry quickly; our own passes handle real retries.
                        opts["extractor_retries"] = 1
                    if merge:
                        opts["merge_output_format"] = "mp4"
                    if thumbnail:
                        opts["writethumbnail"] = True
                    if subs:
                        opts.update(writesubtitles=True, writeautomaticsub=True, subtitleslangs=["en", "id"])
                    if text:
                        opts["writedescription"] = True
                    if skip is not None:
                        # One bad entry must not cancel the whole playlist.
                        opts["ignoreerrors"] = True
                        opts["logger"] = _YtdlErrors(skip)
                    elif ignore:
                        opts["ignoreerrors"] = True
                    if job is not None:
                        opts["progress_hooks"] = [_job_progress(job)]
                        opts["postprocessor_hooks"] = [_job_pp(job)]
                        # Without this, a cancel placed while an entry is being
                        # extracted only takes effect after the song downloads.
                        opts["match_filter"] = _cancel_filter(job)
                    if _is_cancelled(job):
                        raise JobCancelled()
                    with YoutubeDL(opts) as ydl:
                        ydl.download([url])

            def run_any(*args, **kw):
                # YouTube stalls player requests made with a forwarded browser
                # session, so try anonymously first and keep the login for the
                # entries that actually need it.
                passes = [(browser, cookies)]
                if browser or cookies:
                    passes = ([("", ""), (browser, cookies)] if is_youtube(url)
                              else [(browser, cookies), ("", "")])
                first = None
                for b, c in passes:
                    try:
                        return run(b, c, *args, **kw)
                    except PlaylistAuthError:
                        raise  # a locked playlist won't unlock without cookies
                    except Exception as e:
                        if first is None:
                            first = e
                raise first

            def song_outtmpl():
                return os.path.join(tmp, "%(artist,uploader)s - %(title)s.%(ext)s"
                                    if what == "song" else "%(id)s.%(ext)s")

            def retry_skips(errors):
                # YouTube's "Video unavailable" is often transient throttling
                # after a big batch; retrying the exact ids usually recovers it.
                for _attempt in range(2):
                    if _is_cancelled(job):
                        raise JobCancelled()
                    ids, seen = [], set()
                    for vid, _reason in parse_skips(errors):
                        # Only real video ids are worth retrying; a playlist id
                        # or channel handle in the same error shape is not.
                        if len(vid) == 11 and vid not in seen:
                            seen.add(vid)
                            ids.append(vid)
                    if not ids:
                        return errors
                    job_set(job, note=f"Retrying {len(ids)} skipped song{'s' if len(ids) != 1 else ''}…")
                    if len(ids) >= SKIP_RETRY_COOLDOWN:
                        time.sleep(30)
                    again: list = []
                    try:
                        # A fresh anonymous session retries YouTube's transient
                        # throttling better than the stalled logged-in one.
                        rb, rc = ("", "") if is_youtube(url) else (browser, cookies)
                        with cookie_file(rc) as cookiefile:
                            opts = {
                                **base_opts(rb, cookiefile),
                                "outtmpl": song_outtmpl(),
                                "format": AUDIO_FORMAT,
                                "socket_timeout": 30,
                                "ignoreerrors": True,
                                "logger": _YtdlErrors(again),
                                # Slightly spaced-out requests read as human, not a bot.
                                "sleep_interval": 1,
                                "max_sleep_interval": 3,
                            }
                            if extras["cover"]:
                                opts["writethumbnail"] = True
                            if extras["text"]:
                                opts["writedescription"] = True
                            if job is not None:
                                opts["progress_hooks"] = [_job_progress(job)]
                                opts["postprocessor_hooks"] = [_job_pp(job)]
                            with YoutubeDL(opts) as ydl:
                                ydl.download([f"https://www.youtube.com/watch?v={vid}" for vid in ids])
                    except Exception:
                        return errors  # the retry itself broke; keep the original report
                    # A pass that recovers nothing won't get luckier on a repeat.
                    if not again or len(again) >= len(ids):
                        return again
                    errors = again
                return errors

            def alternate_skips(errors, info_by_id):
                # Last resort for truly dead entries: an official re-upload.
                left, replaced, tried = [], [], 0
                for vid, reason in parse_skips(errors):
                    if _is_cancelled(job):
                        raise JobCancelled()
                    info = info_by_id.get(vid) or {}
                    title = info.get("title") or ""
                    artist = info.get("uploader") or ""
                    cand = None
                    if title and tried < MAX_ALTERNATES:
                        tried += 1
                        job_set(job, note=f"Trying another upload of {title[:48]}…")
                        try:
                            with YoutubeDL({"quiet": True, "no_warnings": True,
                                            "skip_download": True, "extract_flat": True,
                                            "socket_timeout": 20}) as ydl:
                                meta = ydl.extract_info(f"ytsearch8:{artist} {title}".strip(),
                                                        download=False)
                            cand = pick_alternate((meta or {}).get("entries"), title, artist,
                                                  info.get("duration") or 0)
                        except Exception:
                            cand = None
                    ok = False
                    if cand and cand.get("id"):
                        try:
                            cb, cc = ("", "") if is_youtube(url) else (browser, cookies)
                            with cookie_file(cc) as cookiefile:
                                opts = {**base_opts(cb, cookiefile),
                                        "outtmpl": song_outtmpl(),
                                        "format": AUDIO_FORMAT, "socket_timeout": 30}
                                if job is not None:
                                    opts["progress_hooks"] = [_job_progress(job)]
                                    opts["postprocessor_hooks"] = [_job_pp(job)]
                                with YoutubeDL(opts) as ydl:
                                    ydl.download([f"https://www.youtube.com/watch?v={cand['id']}"])
                            ok = True
                        except Exception:
                            ok = False
                    if ok:
                        replaced.append((title or cand.get("title") or vid,
                                         cand.get("uploader") or cand.get("channel") or "",
                                         cand.get("title") or cand["id"]))
                    elif vid:
                        left.append(f"ERROR: [youtube] {vid}: {reason}")
                    else:
                        left.append(f"ERROR: {reason}")
                return left, replaced

            whole = is_youtube_playlist(url)
            skipped = [] if whole else None
            replaced: list = []
            details = None

            try:
                job_set(job, note="Downloading…")
                if mode == "image":
                    meta = extract_any()
                    info = first_info(meta)
                    if "image" in page_kinds(meta):
                        run_any(IMAGE_FORMAT, text=extras["text"], ignore=True)
                    elif not fetch_cover(info):
                        job_fail(job, "No pictures on this page")
                        return jsonify(error="No pictures on this page"), 400
                elif mode == "everything":
                    meta = extract_any()
                    kinds = page_kinds(meta)
                    run_any(EVERY_FORMAT, merge=True,
                            thumbnail=("video" in kinds) or extras["cover"],
                            subs=extras["subs"], text=extras["text"], ignore=True,
                            skip=skipped)
                    if "audio" in kinds:
                        run_any(AUDIO_FORMAT, ignore=True, skip=skipped)
                elif mode == "audio":
                    if whole:
                        job_set(job, note="Checking the playlist…")
                        details, problem, playlist_title = playlist_probe(url, browser, cookies, job)
                        if problem:
                            job_fail(job, problem)
                            return jsonify(error=problem), 400
                        job_set(job, note="Downloading songs…")
                    run_any(AUDIO_FORMAT, thumbnail=extras["cover"], text=extras["text"],
                            title_name=what == "song", skip=skipped)
                    if whole and skipped and not _finished(tmp) and (cookies or browser):
                        if is_youtube(url) and _locked_out(skipped):
                            # The anonymous pass could not open these; the
                            # signed-in account might. Only the skipped ids
                            # run with the login, so a slow session cannot
                            # stall the whole batch.
                            ids, seen = [], set()
                            for vid, _reason in parse_skips(skipped):
                                if len(vid) == 11 and vid not in seen:
                                    seen.add(vid)
                                    ids.append(vid)
                            if ids:
                                job_set(job, note=f"Signing in for {len(ids)} song"
                                                  f"{'s' if len(ids) != 1 else ''}…")
                                again: list = []
                                try:
                                    with cookie_file(cookies) as cookiefile:
                                        opts = {**base_opts(browser, cookiefile),
                                                "outtmpl": song_outtmpl(),
                                                "format": AUDIO_FORMAT,
                                                "socket_timeout": 30,
                                                "ignoreerrors": True,
                                                "logger": _YtdlErrors(again)}
                                        if extras["cover"]:
                                            opts["writethumbnail"] = True
                                        if extras["text"]:
                                            opts["writedescription"] = True
                                        if job is not None:
                                            opts["progress_hooks"] = [_job_progress(job)]
                                            opts["postprocessor_hooks"] = [_job_pp(job)]
                                        with YoutubeDL(opts) as ydl:
                                            ydl.download([f"https://www.youtube.com/watch?v={vid}"
                                                          for vid in ids])
                                    skipped = again
                                except Exception:
                                    pass  # keep the anonymous skip report
                        elif not is_youtube(url) and not _locked_out(skipped):
                            # Cookies failed everywhere; an anonymous run
                            # might still work, as for single videos.
                            skipped.clear()
                            try:
                                run("", "", AUDIO_FORMAT, thumbnail=extras["cover"],
                                    text=extras["text"], title_name=what == "song", skip=skipped)
                            except Exception as e:
                                failure = failure or e
                    if whole and skipped:
                        if not _finished(tmp) and _locked_out(skipped):
                            # Nothing downloaded and every song needs a login:
                            # retries and re-upload searches cannot fix that.
                            failure = PlaylistAuthError(PLAYLIST_PRIVATE_MSG)
                        else:
                            if details is None:
                                details = playlist_titles(url, browser, cookies, job)
                            skipped = retry_skips(skipped)
                            # Re-upload searches only recover a few dead songs
                            # in a playlist that otherwise worked.
                            if skipped and details and _finished(tmp):
                                skipped, replaced = alternate_skips(skipped, details)
                    if what == "song":
                        tidy_song_names(tmp)
                else:
                    if whole:
                        job_set(job, note="Checking the playlist…")
                        _probe, problem, playlist_title = playlist_probe(url, browser, cookies, job)
                        if problem:
                            job_fail(job, problem)
                            return jsonify(error=problem), 400
                        job_set(job, note="Downloading videos…")
                    run_any(VIDEO_FORMAT, merge=True, thumbnail=extras["cover"],
                            subs=extras["subs"], text=extras["text"])
            except Exception as e:
                failure = e
            if _is_cancelled(job):
                job_cancelled(job)
                return jsonify(error="Cancelled"), 409
            if isinstance(failure, PlaylistAuthError):
                message = str(failure)
                job_fail(job, message)
                return jsonify(error=message), 400
            if mode == "everything":
                doc_error = collect_documents(url, cookies, tmp)
                if doc_error and failure is None and not os.listdir(tmp):
                    failure = DocError(doc_error)
            if whole and (skipped or replaced):
                if _finished(tmp):
                    titles = (details if details is not None
                              else playlist_titles(url, browser, cookies, job))
                    job_set(job, skipped=write_skipped(tmp, skipped, titles, replaced))
                elif failure is None:
                    failure = DocError(
                        "Every song in that playlist was skipped — private, removed, or region-locked")

        files = sorted(
            f for f in os.listdir(tmp)
            if os.path.isfile(os.path.join(tmp, f)) and not f.endswith((".part", ".ytdl"))
        )
        if not files:
            msg = friendly(failure, what, mode) if failure is not None else "Nothing found"
            job_fail(job, msg)
            return jsonify(error=msg), 400 if failure is not None else 404

        job_set(job, note="Packaging…", progress=1.0)
        if len(files) == 1:
            path = os.path.join(tmp, files[0])
            name, mimetype = files[0], None
        else:  # several files (carousel or extras) -> zip
            # A playlist's zip carries the playlist's name, not the app's.
            base = safe_name(playlist_title or (job or {}).get("title") or "", "") if whole else ""
            zname = f"{base}.zip" if base else "aim-with-purpose.zip"
            path = os.path.join(tmp, zname)
            with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as zf:
                for f in files:
                    zf.write(os.path.join(tmp, f), f)
            name, mimetype = zname, "application/zip"

        if keep is not None:
            # Extension flow: hold the package on disk so the browser only ever
            # downloads a file that is already complete.
            keep(tmp, path, name, mimetype)
            job_done(job, name)
            retire_worker()
            handed_off = True
            return "kept"

        response = send_file(path, as_attachment=True, download_name=name, mimetype=mimetype)
        if response.status_code not in (200, 206):
            close = getattr(response.response, "close", None)
            if close:
                close()
            job_fail(job, "Could not send the file")
            return response
        job_done(job, name)

        body = response.response

        def stream():
            try:
                yield from body
            finally:
                close = getattr(body, "close", None)
                if close:
                    close()
                shutil.rmtree(tmp, ignore_errors=True)
                retire_worker()
                if done:
                    done()

        response.response = stream()
        handed_off = True
        return response
    finally:
        if not handed_off:
            shutil.rmtree(tmp, ignore_errors=True)
            retire_worker()
            if done:
                done()


# --- link lists: a local HTML checklist saved to an _incoming folder --------
LIST_EXTS = (".html", ".htm")
ANCHOR_LINK = re.compile(r'<a\b[^>]*?\bhref\s*=\s*["\']([^"\']+)["\']', re.I)


def is_local_ref(url: str) -> bool:
    """True for a file:// link or a pasted Windows path."""
    url = (url or "").strip().strip('"')
    return bool(url) and (url.lower().startswith("file:") or bool(re.match(r"^[A-Za-z]:[\\/]", url))
                          or url.startswith("\\\\"))


def local_path(url: str):
    """Filesystem path an existing local link points at, else None."""
    url = (url or "").strip().strip('"')
    if not is_local_ref(url):
        return None
    if url.lower().startswith("file:"):
        try:
            p = urlparse(url)
        except ValueError:
            return None
        raw = unquote(p.path or "")
        if p.netloc and p.netloc.lower() != "localhost":
            raw = (p.netloc + raw) if re.match(r"^[A-Za-z]:$", p.netloc) else ("//" + p.netloc + raw)
        if re.match(r"^/[A-Za-z]:", raw):
            raw = raw[1:]
        path = raw
    else:
        path = url
    path = os.path.normpath(path)
    return path if os.path.isfile(path) else None


def list_path(url: str):
    """Existing HTML checklist file a link points at, else None."""
    path = local_path(url)
    if path and os.path.splitext(path)[1].lower() in LIST_EXTS:
        return path
    return None


def read_list_file(path: str):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        return fh.read(20_000_000)


def is_search_url(url: str) -> bool:
    """Search-results links are pages to pick from, not songs."""
    try:
        p = urlparse(url)
    except ValueError:
        return False
    host = (p.hostname or "").lower()
    path = (p.path or "").lower()
    return ((host == "youtube.com" or host.endswith(".youtube.com")) and path.startswith("/results")) \
        or (host == "music.youtube.com" and path.startswith("/search"))


def list_stem(dest: str) -> str:
    stem = os.path.splitext(re.split(r"[\\/]", dest or "")[-1])[0]
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", stem).strip().rstrip(". ")[:180]


def list_rows(html: str) -> list:
    """Songs listed in a checklist page: [{url, name, dest}] (name = dest stem)."""
    rows, seen = [], set()

    def add(url, dest=""):
        url = (url or "").strip()
        if not url or not site_for(url) or is_search_url(url):
            return
        key = (url, list_stem(dest))
        if key in seen:
            return
        seen.add(key)
        rows.append({"url": url, "name": key[1], "dest": dest or ""})

    m = re.search(r"\b(?:const|let|var)\s+ITEMS\s*=\s*", html)
    items = None
    if m:
        try:
            items, _end = json.JSONDecoder().raw_decode(html, m.end())
        except ValueError:
            items = None
    if isinstance(items, list):
        # A generated checklist: every row carries its pick and destination.
        for it in items:
            if not isinstance(it, dict):
                continue
            url = next((str(it.get(k) or "").strip() for k in ("ytm", "watch", "url", "link", "yt")
                        if str(it.get(k) or "").strip()), "")
            add(url, str(it.get("dest") or ""))
        return rows
    for href in ANCHOR_LINK.findall(html):
        add(html_lib.unescape(href))
    return rows


def incoming_dir(html_path: str, dests=()) -> str:
    """The _incoming folder that belongs next to a checklist file."""
    folder = os.path.dirname(os.path.abspath(html_path))
    base = os.path.basename(folder).lower()
    if base == "_incoming":
        return folder
    if base == "_work":
        return os.path.join(os.path.dirname(folder), "_incoming")
    sib = os.path.join(os.path.dirname(folder), "_incoming")
    if os.path.isdir(os.path.join(folder, "_incoming")):
        return os.path.join(folder, "_incoming")
    if os.path.isdir(sib):
        return sib
    for dest in dests:
        if dest:
            cand = os.path.join(os.path.dirname(os.path.dirname(os.path.normpath(dest))), "_incoming")
            if os.path.isdir(cand):
                return cand
    return os.path.join(folder, "_incoming")


def _list_hook(job, index, total):
    def hook(d):
        if _is_cancelled(job):
            raise _abort_ytdl()
        if job is None or job.get("status") == "error":
            return
        try:
            status = d.get("status")
            if status == "downloading":
                size = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                frac = (d.get("downloaded_bytes") or 0) / size if size else 0
                job_set(job, status="running", speed=d.get("speed"), eta=d.get("eta"),
                        progress=min(1.0, (index + frac) / max(1, total)))
            elif status == "finished":
                job_set(job, status="running", speed=None, eta=None,
                        progress=min(1.0, (index + 0.99) / max(1, total)))
        except Exception:
            pass
    return hook


def _media_files(folder: str) -> list:
    return sorted(os.path.join(folder, f) for f in os.listdir(folder)
                  if os.path.isfile(os.path.join(folder, f))
                  and not f.endswith((".part", ".ytdl", ".temp")))


def _list_fetch(url, outdir, outtmpl, job, index, total, browser, cookies):
    """Download one row's audio into outdir; returns the media file path."""
    def attempt(b, c):
        with cookie_file(c) as cookiefile:
            opts = {
                **base_opts(b, cookiefile),
                "outtmpl": outtmpl,
                "format": AUDIO_FORMAT,
                "socket_timeout": 30,
            }
            if job is not None:
                opts["progress_hooks"] = [_list_hook(job, index, total)]
                opts["match_filter"] = _cancel_filter(job)
                if _is_cancelled(job):
                    raise JobCancelled()
            with YoutubeDL(opts) as ydl:
                ydl.download([url])

    passes = [("", "")]
    if browser or cookies:
        # Same rule as playlists: YouTube stalls a forwarded session, so the
        # login is only kept as a second try for songs that need it.
        passes = ([("", ""), (browser, cookies)] if is_youtube(url)
                  else [(browser, cookies), ("", "")])
    last = None
    # One extra run of the first pass recovers YouTube's transient throttling.
    for n, (b, c) in enumerate(passes + passes[:1]):
        if _is_cancelled(job):
            raise JobCancelled()
        if job is not None and job.get("status") == "error":
            raise JobCancelled()
        if n:
            time.sleep(1.5)
        try:
            attempt(b, c)
        except Exception as e:
            last = e
        files = _media_files(outdir)
        if files:
            return files[0]
        if _is_cancelled(job) or (job is not None and job.get("status") == "error"):
            raise JobCancelled()
    raise last or RuntimeError("Nothing downloaded")


def _as_m4a(src: str, dst: str):
    """Place src at dst as m4a; only non-m4a audio needs ffmpeg to transcode."""
    part = dst + ".part"
    try:
        if src.lower().endswith(".m4a"):
            shutil.copyfile(src, part)
        else:
            ffmpeg = shutil.which("ffmpeg")
            if not ffmpeg:
                return False
            done = subprocess.run(
                [ffmpeg, "-y", "-loglevel", "error", "-i", src, "-vn", "-c:a", "aac",
                 "-b:a", "256k", "-movflags", "+faststart", "-f", "mp4", part],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600,
                check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if done.returncode != 0:
                raise RuntimeError("ffmpeg failed")
        os.replace(part, dst)
        return True
    except Exception:
        try:
            os.remove(part)
        except OSError:
            pass
        raise


def list_worker(job, todo, incoming, browser, cookies, already):
    """Save each pending row as <incoming>/<name>.m4a; one bad song never stops the rest."""
    tmp = tempfile.mkdtemp(prefix="aim_with_purpose_")
    worker_key = job.get("id")
    if worker_key:
        with WORKERS_LOCK:
            WORKERS[worker_key] = tmp
    total = len(todo)
    saved, failed, last_err = 0, 0, None
    try:
        os.makedirs(incoming, exist_ok=True)
        job_set(job, status="running", error="", finished=None, item="", note="",
                entries_total=total, entries_done=0, progress=0.0)
        for i, row in enumerate(todo):
            if _is_cancelled(job):
                job_cancelled(job)
                return
            if job.get("status") == "error":
                return
            stem = row.get("name") or ""
            job_set(job, item=stem or row["url"], entries_done=i)
            row_dir = os.path.join(tmp, f"r{i}")
            os.makedirs(row_dir, exist_ok=True)
            try:
                outtmpl = os.path.join(row_dir, "track.%(ext)s" if stem
                                       else "%(artist,uploader)s - %(title)s.%(ext)s")
                src = _list_fetch(row["url"], row_dir, outtmpl, job, i, total, browser, cookies)
                if not stem:
                    tidy_song_names(row_dir)
                    src = _media_files(row_dir)[0]
                    stem = list_stem(os.path.splitext(os.path.basename(src))[0]) or f"Track {i + 1}"
                _as_m4a(src, os.path.join(incoming, stem + ".m4a"))
                saved += 1
            except Exception as e:
                if _is_cancelled(job):
                    job_cancelled(job)
                    return
                failed += 1
                last_err = e
            finally:
                shutil.rmtree(row_dir, ignore_errors=True)
            job_set(job, entries_done=i + 1, progress=min(1.0, (i + 1) / max(1, total)),
                    speed=None, eta=None)
        if _is_cancelled(job):
            job_cancelled(job)
            return
        if job.get("status") == "error":
            return
        if not saved and not already and failed:
            job_fail(job, friendly(last_err, "song", "audio") if last_err else "Download failed")
            return
        bits = [f"{saved} saved into {incoming}"]
        if already:
            bits.append(f"{already} already there")
        if failed:
            bits.append(f"{failed} failed")
        job_done(job, " · ".join(bits))
        job_set(job, skipped=failed)
    finally:
        if worker_key:
            with WORKERS_LOCK:
                WORKERS.pop(worker_key, None)
        shutil.rmtree(tmp, ignore_errors=True)


def start_list_job(url, path, rows, browser, cookies, source):
    """Queue a checklist for the _incoming folder; returns the JSON response."""
    incoming = incoming_dir(path, [r.get("dest") or "" for r in rows])
    todo, already = [], 0
    for row in rows:
        if row.get("name") and os.path.exists(os.path.join(incoming, row["name"] + ".m4a")):
            already += 1
        else:
            todo.append(row)
    title = os.path.basename(path)
    with JOBS_LOCK:
        for j in JOBS.values():
            if j["status"] in JOB_ACTIVE and j.get("list") == path:
                return jsonify(ok=True, id=j["id"], total=j.get("entries_total") or 0,
                               already=already, folder=incoming, title=title, running=True)
    job = job_new(url, "audio", source)
    job["list"] = path
    job_set(job, title=title, entries_total=len(todo), entries_done=0,
            progress=0.0 if todo else 1.0)
    if not todo:
        job_done(job, f"{already} already in {incoming}")
        return jsonify(ok=True, id=job["id"], total=0, already=already,
                       folder=incoming, title=title)
    threading.Thread(target=list_worker,
                     args=(job, todo, incoming, browser, cookies, already),
                     daemon=True).start()
    return jsonify(ok=True, id=job["id"], total=len(todo), already=already,
                   folder=incoming, title=title)


@app.post("/download")
def download():
    url, browser, mode, extras, cookies, error = read_request()
    if error:
        return jsonify(error=error), 400
    path = list_path(url)
    if path:
        try:
            rows = list_rows(read_list_file(path))
        except OSError:
            return jsonify(error="Couldn't read that list"), 400
        if not rows:
            return jsonify(error="No links found in that list"), 400
        return start_list_job(url, path, rows, browser, cookies, "web")
    job = job_new(url, mode, "web")
    return download_response(url, browser, mode, extras, cookies, job=job)


@app.post("/ext/checklist")
def ext_checklist():
    """Songs checked off on a local checklist page in the extension -> _incoming."""
    if not request.is_json:
        return jsonify(error="JSON required"), 415
    data = request.get_json(silent=True) or {}
    url = str(data.get("url") or "").strip()
    path = list_path(url)
    if not path:
        return jsonify(error="Open the checklist file from disk first"), 400
    items = data.get("items")
    if not isinstance(items, list):
        return jsonify(error="No songs selected"), 400
    rows, seen = [], set()
    for it in items[:2000]:
        if not isinstance(it, dict):
            continue
        u = str(it.get("u") or it.get("url") or "").strip()
        if not u.startswith(("http://", "https://")) or not site_for(u) or is_search_url(u):
            continue
        dest = str(it.get("d") or it.get("dest") or "")
        key = (u, list_stem(dest))
        if key in seen:
            continue
        seen.add(key)
        rows.append({"url": u, "name": key[1], "dest": dest})
    if not rows:
        return jsonify(error="No songs with a downloadable link were selected"), 400
    return start_list_job(url, path, rows, "", "", "ext")


@app.get("/jobs")
def jobs():
    return jsonify(jobs=jobs_public())


@app.post("/cancel")
def cancel():
    """Stop one download: the progress hooks raise, ffmpeg children get killed."""
    if not request.is_json:
        return jsonify(error="JSON required"), 415
    job_id = str((request.get_json(silent=True) or {}).get("id") or "")
    with JOBS_LOCK:
        job = JOBS.get(job_id)
        if job is None:
            return jsonify(error="Unknown download"), 404
        if job["status"] not in JOB_ACTIVE:
            return jsonify(error="That download already finished"), 409
        job.update(cancel=True, note="Cancelling…", updated=time.time())
        if job["status"] == "queued":
            job.update(status="cancelled", error="Cancelled", note="",
                       speed=None, eta=None, finished=job["updated"])
    with KILL_LOCK:
        # No worker thread to notice the flag yet, or it is stuck in ffmpeg.
        KILL_QUEUE.append(job_id)
    return jsonify(ok=True)


EXT_TTL = 300
EXT_JOBS = {}
EXT_LOCK = threading.Lock()
EXT_BUSY = 0
EXT_BUSY_AT = 0.0
EXT_BUSY_LOCK = threading.Lock()


def _ext_drop(entry):
    tmp = entry.get("tmp")
    if tmp:
        shutil.rmtree(tmp, ignore_errors=True)


def _ext_prune():
    now = time.time()
    with EXT_LOCK:
        for token, entry in list(EXT_JOBS.items()):
            # A prepared package sits on disk for a few minutes so browser
            # retries can re-fetch it; a job still preparing gets longer.
            limit = 3600 if entry.get("status") == "working" else EXT_TTL
            if now - entry.get("at", 0) > limit:
                _ext_drop(entry)
                del EXT_JOBS[token]


@app.post("/ext/check")
def ext_check():
    """Catch download failures before the browser starts one.

    The extension asks this first: Chrome's download can't be recalled once it
    starts, so a late failure would land in Downloads as a stray JSON file.
    """
    if not request.is_json:
        return jsonify(error="JSON required"), 415
    url, browser, mode, extras, cookies, error = read_request()
    if error:
        return jsonify(error=error), 400

    user = instagram_username(url)
    if user:
        try:
            instagram_pic_url(user, cookies)
        except ProfileError as e:
            return jsonify(error=str(e)), 400
        return jsonify(ok=True)

    if is_media_url(url):
        try:
            resp = _get(url, _cookie_header(cookies, url, url))
            try:
                ctype = resp.headers.get_content_type() or ""
                if not _media_name(resp.geturl(), ctype, resp.headers.get("Content-Disposition")):
                    raise DocError("That link isn't a media file")
            finally:
                resp.close()
        except DocError as e:
            return jsonify(error=str(e)), 400
        return jsonify(ok=True)

    if mode == "files" or (mode != "everything" and (is_doc_url(url) or is_scribd(url))):
        try:
            check_documents(url, cookies)
        except DocError as e:
            return jsonify(error=str(e)), 400
        return jsonify(ok=True)

    # YouTube often rejects a forwarded browser session; the same link works
    # anonymously, so a failure with cookies is retried without them.
    def probe(b, c):
        with cookie_file(c) as cookiefile:
            opts = {
                **base_opts(b, cookiefile),
                "skip_download": True,
                "socket_timeout": 20,
            }
            if mode == "video" or is_youtube_playlist(url):
                opts["extract_flat"] = "in_playlist"  # page-level check, no per-entry fetch
                opts["extractor_retries"] = 1
            with YoutubeDL(opts) as ydl:
                return ydl.extract_info(url, download=False)

    what = "playlist" if is_youtube_playlist(url) else what_for(url)
    first, second = (browser, cookies), None
    if browser or cookies:
        if is_youtube(url):
            # YouTube stalls requests that carry a forwarded browser session.
            first, second = ("", ""), (browser, cookies)
        else:
            second = ("", "")
    try:
        meta = probe(*first)
    except Exception as e:
        if mode == "everything":
            try:
                check_documents(url, cookies)
            except DocError:
                pass
            else:
                return jsonify(ok=True)
        if second:
            try:
                meta = probe(*second)
            except Exception:
                return jsonify(error=friendly(e, what, mode)), 400
        else:
            return jsonify(error=friendly(e, what, mode)), 400
    if not meta:
        return jsonify(error="Nothing found"), 404

    if is_youtube_playlist(url):
        # Flat entries carry no format info; a private song inside must not
        # fail the check. Per-song failures are reported after the download.
        if not any(e for e in meta.get("entries") or []):
            return jsonify(error="Nothing found"), 404
        return jsonify(ok=True)

    if mode in ("image", "audio"):
        kinds = page_kinds(meta)
        if mode == "image" and "image" not in kinds:
            entries = [e for e in meta.get("entries") or [] if e]
            if not (entries[0] if entries else meta).get("thumbnail"):
                return jsonify(error="No pictures on this page"), 400
        if mode == "audio" and not ({"audio", "video"} & kinds):
            return jsonify(error="No audio on this page"), 400
    return jsonify(ok=True)


def _ext_prepare(token):
    """Build the package in the background, before any browser download starts."""
    with EXT_LOCK:
        entry = EXT_JOBS.get(token)
    if not entry:
        return

    # Keep the server alive while preparing, even if the app tab is in the
    # background and its heartbeat is throttled.
    global EXT_BUSY, EXT_BUSY_AT
    with EXT_BUSY_LOCK:
        EXT_BUSY += 1
        EXT_BUSY_AT = time.time()

    def keep(tmp, path, name, mimetype):
        with EXT_LOCK:
            entry.update(status="ready", tmp=tmp, path=path, name=name,
                         mimetype=mimetype, at=time.time())

    try:
        message = "Download failed"
        try:
            with app.test_request_context():
                result = download_response(
                    entry["url"], entry["browser"], entry["mode"], entry["extras"],
                    entry["cookies"], job=entry.get("job"), keep=keep,
                )
            if result == "kept":
                return
            if isinstance(result, tuple):
                body, _status = result
                message = (body.get_json(silent=True) or {}).get("error") or message
        except Exception as e:
            message = str(e) or message
        with EXT_LOCK:
            entry.update(status="error", error=message, at=time.time())
        job = entry.get("job")
        if job and job.get("status") in JOB_ACTIVE:
            job_fail(job, message)
    finally:
        with EXT_BUSY_LOCK:
            EXT_BUSY = max(0, EXT_BUSY - 1)


@app.post("/ext/ticket")
def ext_ticket():
    if not request.is_json:
        return jsonify(error="JSON required"), 415
    url, browser, mode, extras, cookies, error = read_request()
    if error:
        return jsonify(error=error), 400

    _ext_prune()
    base = request.host_url.rstrip("/")

    # A double click must not run the same playlist twice: YouTube throttles
    # concurrent batch downloads and then every entry fails.
    with EXT_LOCK:
        for tok, entry in EXT_JOBS.items():
            if entry.get("status") == "working" and entry.get("url") == url and entry.get("mode") == mode:
                return jsonify(token=tok, url=f"{base}/ext/file/{tok}")

    token = secrets.token_urlsafe(24)
    job = job_new(url, mode, "ext")
    with EXT_LOCK:
        EXT_JOBS[token] = {
            "url": url,
            "browser": browser,
            "mode": mode,
            "extras": extras,
            "cookies": cookies,
            "job": job,
            "status": "working",
            "error": None,
            "tmp": None,
            "path": None,
            "name": None,
            "mimetype": None,
            "at": time.time(),
        }
    threading.Thread(target=_ext_prepare, args=(token,), daemon=True).start()
    return jsonify(token=token, url=f"{base}/ext/file/{token}")


@app.get("/ext/ready/<token>")
def ext_ready(token):
    """Poll target for the extension: never hand Chrome an unfinished file."""
    _ext_prune()
    with EXT_LOCK:
        entry = EXT_JOBS.get(token)
        if entry is None:
            return jsonify(error="Ticket expired"), 404
        status = entry.get("status") or "working"
        error = entry.get("error") or ""
        job = entry.get("job")
    # The prep thread can be stuck inside yt-dlp where it cannot be killed;
    # the job's own watchdog still marks it failed, so report that at once.
    if status == "working" and job and job.get("status") in ("error", "cancelled"):
        return jsonify(status="error",
                       error=job.get("error") or ("Cancelled" if job.get("status") == "cancelled"
                                                  else "Download failed"))
    if status == "ready":
        return jsonify(status="ready",
                       url=request.host_url.rstrip("/") + f"/ext/file/{token}")
    if status == "error":
        return jsonify(status="error", error=error or "Download failed")
    return jsonify(status="working")


@app.get("/ext/file/<token>")
def ext_file(token):
    _ext_prune()
    # Older extensions hit this URL straight after /ext/ticket; wait for the
    # package instead of streaming it while it is still being built.
    deadline = time.time() + 300
    while True:
        with EXT_LOCK:
            entry = EXT_JOBS.get(token)
            if entry is None:
                return jsonify(error="Ticket expired"), 404
            status = entry.get("status") or "working"
            if status == "ready":
                path, name = entry["path"], entry["name"]
                mimetype = entry.get("mimetype")
                break
            if status == "error":
                return jsonify(error=entry.get("error") or "Download failed"), 409
            job = entry.get("job")
            if job and job.get("status") in ("error", "cancelled"):
                return jsonify(error=job.get("error") or "Download failed"), 409
        if time.time() > deadline:
            return jsonify(error="The app is still preparing this file — try again"), 504
        time.sleep(0.4)
    # Not popped: a browser retry re-fetches the same finished file; the
    # package is deleted by the TTL prune instead.
    return send_file(path, as_attachment=True, download_name=name, mimetype=mimetype)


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


@app.get("/health")
def health():
    return jsonify(app="aim-with-purpose")


def already_running(url):
    # A fast TCP check first: on some Windows setups connecting to a closed
    # loopback port blocks for seconds before refusing, so a full HTTP probe
    # with a timeout would stall startup. A live app accepts instantly.
    parts = urlparse(url)
    try:
        with socket.create_connection((parts.hostname, parts.port or 80), timeout=0.25):
            pass
    except OSError:
        return False
    try:
        with urllib.request.urlopen(url + "/health", timeout=1.0) as r:
            return json.loads(r.read()).get("app") == "aim-with-purpose"
    except Exception:
        return False


MUTEX_HANDLE = None


def single_instance():
    """Windows named mutex, so two launches can never both become the server."""
    if os.name != "nt":
        return True
    try:
        import ctypes
        global MUTEX_HANDLE
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        MUTEX_HANDLE = kernel32.CreateMutexW(None, False, "Local\\AimWithPurpose.Server")
        if not MUTEX_HANDLE:
            return True
        return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS
    except Exception:
        return True


def _read_exact(fd, size):
    data = b""
    while len(data) < size:
        chunk = os.read(fd, size - len(data))
        if not chunk:
            break
        data += chunk
    return data


def _native_read():
    head = _read_exact(0, 4)
    if len(head) < 4:
        return None
    (size,) = struct.unpack("<I", head)
    try:
        return json.loads(_read_exact(0, size).decode("utf-8"))
    except Exception:
        return None


def _native_write(message):
    data = json.dumps(message).encode("utf-8")
    os.write(1, struct.pack("<I", len(data)) + data)


def launch_app():
    if getattr(sys, "frozen", False):
        cmd = [sys.executable]
    else:
        cmd = [sys.executable, os.path.abspath(__file__)]
    # PyInstaller tags its unpacked child with _PYI_* variables; a fresh
    # launch that inherits them reuses the old temp dir instead of starting.
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("_PYI_") and not k.startswith("_MEIPASS")}
    # Also detach from the browser's native-messaging pipes, or the server
    # would hold Chrome's stdout open after this host process exits.
    subprocess.Popen(
        cmd,
        close_fds=True,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


LAUNCH_MARK = os.path.join(tempfile.gettempdir(), "aim-with-purpose-launch")
LAUNCH_GRACE = 8  # a launch this recent is probably still starting


def _claim_launch():
    """One launch at a time: repeated Run clicks must not pile up processes."""
    for _ in range(2):
        try:
            fd = os.open(LAUNCH_MARK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                if time.time() - os.path.getmtime(LAUNCH_MARK) < LAUNCH_GRACE:
                    return False
                os.unlink(LAUNCH_MARK)
            except OSError:
                return False
            continue
        except OSError:
            return True  # can't mark it; better to try starting than not
        try:
            os.write(fd, str(int(time.time())).encode())
        finally:
            os.close(fd)
        return True
    return False


def native_host(url):
    """Chrome/Edge native messaging host: start the app, then reply."""
    _native_read()
    running = False
    for _ in range(2):  # a busy app can answer /health slowly; ask twice before launching
        running = already_running(url)
        if running:
            break
        time.sleep(0.15)
    if not running and _claim_launch():
        launch_app()
    _native_write({"ok": True, "running": running})


if __name__ == "__main__":
    # Localhost only, so nobody else on your network can use it
    URL = "http://127.0.0.1:5000"
    # Chrome/Edge native messaging host: argv[1] is the calling extension origin
    if len(sys.argv) > 1 and sys.argv[1].startswith("chrome-extension://"):
        native_host(URL)
        sys.exit(0)
    # Windowed builds have no console, so stdout/stderr may be missing
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    # The named mutex is the single-instance gate, and it is instant. Only a
    # second launch waits for the running server; the first one starts at once.
    if not single_instance():
        for _ in range(30):
            if already_running(URL):
                break
            time.sleep(0.5)
        print("Aim with Purpose is already running; opening its tab instead.")
        if not os.environ.get("AWP_NO_BROWSER"):
            webbrowser.open(URL)
        sys.exit(0)
    print(f"Aim with Purpose is running at {URL}  (close the tab to stop)")
    threading.Thread(target=reap_tabs, daemon=True).start()
    if not os.environ.get("AWP_NO_BROWSER"):
        def open_tab():
            for _ in range(60):
                if already_running(URL):
                    break
                time.sleep(0.05)
            webbrowser.open(URL)
        threading.Thread(target=open_tab, daemon=True).start()
    try:
        app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
    finally:
        stop_edge()
