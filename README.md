# Aim with Purpose

[![tests](https://github.com/ffrizzyy/aim-with-purpose/actions/workflows/tests.yml/badge.svg)](https://github.com/ffrizzyy/aim-with-purpose/actions/workflows/tests.yml)

A local downloader for Instagram, TikTok, X, Reddit, YouTube, Facebook, and 20+ other sites — plus documents (PDF, Word, Excel, slides) from journal pages, direct links, and Scribd previews. It runs entirely on your own computer — no accounts, no cloud service, no analytics.

Built by **ffrizzy** with [Flask](https://flask.palletsprojects.com/) and [yt-dlp](https://github.com/yt-dlp/yt-dlp), packaged as a single Python file with an embedded web UI.

![Aim with Purpose interface](docs/preview.png)

---

## Download for Windows

Get the latest **Aim-with-Purpose.zip** from the [Releases page](https://github.com/ffrizzyy/aim-with-purpose/releases/latest), unzip it anywhere, and double-click **Aim with Purpose.exe** inside. No Python install is needed.

- Windows 10/11, 64-bit.
- The app is a folder (the exe plus an `_internal` folder) rather than a single file — nothing unpacks on launch, so it starts in about a second. Keep the exe and `_internal` together; moving the exe alone will break it.
- The same release includes **Aim-with-Purpose-extension.zip**, the one-click Edge/Chrome extension. Unzip it, then load it unpacked from `edge://extensions` (see below).
- The build is unsigned, so SmartScreen may say *"Windows protected your PC"* — choose **More info → Run anyway**.
- **ffmpeg** must still be installed and on your `PATH` for HD video+audio merging.
- yt-dlp is bundled at build time; if a site stops working, grab the latest release (or run from source and update yt-dlp).

## Features

- **Paste one or many links** — every link downloads in parallel, always at the best available quality.
- **Pick what to save** — **Video** (best video + audio, merged to MP4), **Audio** (best m4a/audio track), **Images** (the post's pictures, or the video's cover when there are none), **Files** (documents), or **Everything** (pictures, audio tracks, video, cover, and documents, zipped together).
- **Documents too** — save PDFs, Word, Excel, PowerPoint, CSV, EPUB, and similar files. Paste a direct file link, or paste a **journal/article page** (arXiv, PubMed Central, publisher pages) and the app finds its PDFs in citation metadata and document links. **Scribd** pages are rebuilt into a PDF from the viewer's preview pages (text layers and page images) — good for study, preview-only by design.
- **Pictures too** — photo posts and carousels come down as images, an Instagram **profile link saves the profile picture**, and Instagram stories (`/stories/<name>/…`) download with a logged-in session.
- **Preview first** — fetch the site, account, duration, and thumbnail before downloading.
- **Extras** — optionally save the cover image, subtitles (English/Indonesian when available), and the post caption.
- **Edge auto-connect (Windows)** — sign in once in a separate Edge window; the app reads the session through Edge's own local debugging port and reuses it on later runs.
- **Session cookies** — reuse a browser you're already logged into, import a `cookies.txt` export, or paste a DevTools header for login-only posts, including **private Instagram accounts you follow**. On Windows, Chrome/Edge cookies are encrypted with App-Bound Encryption, so Edge auto-connect, Firefox, or a file export is the reliable route.
- **Carousels and multi-file results** — automatically bundled into a single ZIP.
- **Light and dark themes** — the sun/moon button swaps themes and remembers your choice. Black controls are glossy and white surfaces stay flat in both modes; the switch repaints every component at once.
- **Privacy-friendly** — binds to `127.0.0.1` only, deletes its temporary files after each download, and only fetches thumbnails from public hosts.
- **Live download queue** — every download appears in one list with a progress bar, percent, speed, and time left. The web UI shows it under the download card, the extension popup shows the same list, and supported pages get a slim progress bar along the bottom edge while a download runs (green when finished, red if it failed). For playlists it tracks each song (“3 of 9”) and the overall progress.
- **Stops with the tab** — close the last tab and the server shuts down within a few seconds, closing any Edge window it opened. Active downloads hold it open until they finish, so a playlist is never cut off mid-transfer.
- **One-click extension** — a toolbar popup, plus a download badge on the media of every page while the extension is enabled: point at any image or link to a document/video/audio file and a badge appears with its type already detected, and large players keep one in their corner. Each badge sends that item's own address (streaming players send the page), and items that can produce more than one format open a small list — Video/Audio/Picture/Everything for a video, Audio/Picture/Everything for a song — so you pick what to save. Links to a single YouTube video, including music.youtube.com songs, get the same badge on hover, and a music.youtube.com playlist's cover offers the whole playlist at once. Private, removed, or region-locked songs no longer cancel a playlist download — they are skipped, everything else is saved, and a `skipped songs.txt` at the top of the ZIP names each one with the reason. Badges stay clickable while earlier downloads run, so you can queue several items in a row. Badges exist only while the app is running — close it and the page is left exactly as it was. A **Run Aim with Purpose** button starts the app when it isn't running (after a one-time launcher install).
- **Single instance, always** — a Windows named mutex plus a `/health` probe make it impossible to run two servers; a second launch just opens the existing tab. Clicking **Run** in the extension repeatedly while the app boots also waits for the first launch instead of stacking new ones.
- **Windows build** — a self-contained folder for Windows 10/11: double-click the exe and the UI opens in about a second. Nothing to install but ffmpeg.
- **One-file app** — the entire front end (HTML/CSS/JS) is embedded in `app.py`.

## Requirements

Using the Windows `.exe`? You only need **ffmpeg** and an Internet connection — Python and the app's packages are bundled.

| Requirement | Notes |
|---|---|
| **Python 3.11+** | Only when running from source — https://www.python.org/downloads/ — required by current yt-dlp |
| **ffmpeg** | https://ffmpeg.org/ — required for HD video+audio merging |
| **Internet access** | Downloads go directly from the source site to your machine |

Python packages used by the source app (installed automatically by the start scripts):

```
flask>=3.1,<4
yt-dlp
websocket-client>=1.7
pillow>=10
```

Flask is capped below 4.0 so majors can't break the app silently. yt-dlp is intentionally left unpinned — site extractors change constantly, and only recent versions keep downloads working. Re-run `pip install -U yt-dlp` whenever a site stops working. `websocket-client` is used only by Edge auto-connect on Windows. Pillow (PIL) is used only to render Scribd preview pages into a PDF; everything else works without it.

## Quick start

### Windows app (.exe)

Download **`Aim-with-Purpose.zip`** from the [latest release](https://github.com/ffrizzyy/aim-with-purpose/releases/latest), unzip it, and double-click **Aim with Purpose.exe** in the unzipped folder. SmartScreen may warn because the build is unsigned — choose **More info → Run anyway**. Add `ffmpeg.exe` to your `PATH` first if you want HD video.

### Windows (from source)

Double-click **`start.bat`** — it installs dependencies and launches the app.

### macOS / Linux

```bash
chmod +x start.sh
./start.sh
```

### Manual

```bash
pip install -r requirements.txt
python app.py
```

The app opens **http://127.0.0.1:5000** in your browser automatically, and stops when you close the last tab.

> Make sure `ffmpeg` is installed and on your `PATH`, otherwise HD merging and MP3/M4A conversion will fail.

## Usage

1. **Paste a link** into the field (or several links, one per line).
2. Press **Enter** or the **→** button to **preview** the post.
3. Choose **Video**, **Audio**, **Images**, **Files**, or **Everything** — quality is always the best available.
4. Optionally enable **Cover**, **Subs**, or **Caption**.
5. **Login-only post?** Open the **key menu** and pick the browser you are already signed into, choose **Edge (auto)** on Windows, or import a `cookies.txt` / paste a Cookie header. Apart from Edge (auto), the menu does not log you in — it borrows an existing session.
6. Click **Download**. Multiple links download at the same time; anything that produces more than one file is delivered as `aim-with-purpose.zip`.

Browsers may ask permission to download multiple files when you process a long list — allow it.

The app lives only as long as its tab: closing the last open tab stops the server (and any Edge window it opened) after a few seconds — unless a download is still running, in which case the app waits for it to finish first. Reloading is fine — a reload registers the new page immediately. To start again, run `start.bat` / `start.sh` or the .exe.

The controls share one system: the **Video / Audio / Images / Files / Everything** switch picks the media kind; **Cover / Subs / Caption** are checkboxes; the **key menu** is the same dropdown component and controls session cookies.

### Browser extension (one-click)

The `extension/` folder is a Manifest V3 extension for Edge and Chrome. Click the toolbar icon to open a small window with the current page, an app status indicator, a **Save** picker (**Video · best** by default: Video, Audio, Images & covers, Files · documents, or Everything), and a **Download this page** button. Below the button, a **Downloads** list shows everything the app is working on: overall progress plus each job's title, percent, speed, and time left, turning green when done and red when a job fails. The right-click item and `Alt+Shift+D` still send the page straight to the app as Video.

While the extension is enabled, the media on every `http(s)` page gets its own download badge. Point at an image, or at a link to a PDF/Office document, video, or audio file, and a round badge appears just outside its corner — its border color and tooltip show the detected type (image, video, audio, document). Large video and audio players, and embedded YouTube/Vimeo/Twitch/Dailymotion/TikTok/Streamable/Instagram players, keep a badge in their top-left corner. One click sends that item's own address to the app — streaming players like YouTube send the page URL instead — and a message at the bottom reports progress and errors. While a download runs, a slim progress bar sits along the bottom of the page showing the current file and overall percent; it turns green when the download completes and red if it failed, then fades away after a few seconds.

When an item can produce more than one format, the click opens a small list instead of downloading immediately: a video player or video embed offers **Video, Audio, Picture** (its thumbnail or cover), and **Everything**; a song or audio page offers **Audio, Picture, Everything**. Pick one and that is what the app saves. Direct file links — an `.mp4`, `.jpg`, `.mp3`, or `.pdf` — still download in one click, as-is. The list closes when you pick, press Escape, click elsewhere, or scroll.

Links to a single YouTube video also get a hover badge — regular `watch`, `/shorts/`, `/live/`, `youtu.be`, and every song in a music.youtube.com playlist (its cover shows the same badge, not an image badge). The list there is **Audio, Picture, Everything**: Audio is the song, Picture its cover. Channel, playlist, and search links are left alone.

On a music.youtube.com playlist page, hovering the playlist's large cover shows one badge for the whole playlist: **Audio · all songs** or **Everything**. Each entry is downloaded, with no 20-item cap for an explicit playlist, and the result is saved as one ZIP when there is more than one file. If some songs are private, removed, or region-locked, the rest still download and the ZIP includes a `skipped songs.txt` listing each skipped song (title and reason); only a playlist where every song fails is reported as an error. Nothing locks while a download runs — click several songs or pages in a row and each request goes to the app immediately.

Badges exist only while the app is running: the extension asks the app's `/health` endpoint every few seconds, and when it gets no answer (app closed, or extension disabled) it removes its element from the page entirely — nothing is injected on the app's own tab, and the overlay is a zero-size fixed element, so it can't shift or reflow page content while it is up.

The extension is a remote control, not a standalone downloader: it reads the current tab's URL and that site's cookies, hands them to the local app at `127.0.0.1:5000`, and the app runs yt-dlp. Aim with Purpose must be running when you press Download. A running download keeps the app alive even if you navigate away or close the app's tab, so it is no longer cut off mid-transfer; only quitting the app itself stops it. If the app is force-quit mid-request, the browser shows a failed download (often "Couldn't download - Network issue") named after the one-time ticket code instead of the video title.

1. Start Aim with Purpose and keep its tab open — it is the local server.
2. Open `edge://extensions` (or `chrome://extensions`), enable **Developer mode**, choose **Load unpacked**, and select the `extension` folder.
3. Open a post on a supported site, click the toolbar icon, pick what to save, and press **Download this page** — or point at any image or file on the page and click its badge (large players keep one in their corner; a multi-format item opens a list, pick the format there); the right-click menu / `Alt+Shift+D` still send the page as Video.

The popup shows a green **App is running** or a red **App is not running** indicator, so you know before clicking. Downloads go to the browser's normal download folder and keep the video's title as the filename; songs from music.youtube.com are named **Artist - Title**, with YouTube's automatic "- Topic" channel suffix removed. The badge shows `…` while the request is sent, `✓` when the browser download starts, and `!` with the reason in the tooltip on errors.

**Local link lists (HTML checklists).** Open a local checklist page (for example a `redownload.html` saved on disk) and click the toolbar icon: the popup replaces the format picker with **Save N songs**. Every row that is **not** ticked as Done and has a **Play on YTM** link is sent to the app, which downloads each song as `<row name>.m4a` straight into the `_incoming` folder beside the checklist (a checklist kept in a `_work` folder saves to the sibling `_incoming` folder — e.g. `D:\Music\lagu\_work\redownload.html` → `D:\Music\lagu\_incoming`). Files already in that folder are skipped, one bad song never stops the rest, and progress plus Cancel show in the popup's Downloads list. Ticking a row as Done only affects what the extension sends, so the page stays your to-do list. The same list can be sent without the extension: paste its path (`D:\Music\lagu\_work\redownload.html` or `file:///D:/Music/lagu/_work/redownload.html`) into the app's link box and press **Download** — that saves every row with a link (it cannot see the browser's ticks). To let the extension read a local file page, turn on **Allow access to file URLs** for Aim with Purpose in `edge://extensions` and reload the page once.

The extension only contacts `127.0.0.1:5000`. Because the badge script runs on every page and reads its media addresses, Edge/Chrome will warn that it can read and change data on all websites — it only reads the current page's address, its media element addresses, and the cookies for that site. Cookies are read only for the sites listed in `extension/manifest.json` and sent only to the local app for that download; on other sites (journals, direct file links) the badges send just that item's address without cookies. Closing the app tab still stops the server, so pin the tab if you use the extension often. It requires an app build with the `/ext/ticket` endpoint (this version).

#### Run the app from the popup

When the app isn't running, the popup shows **Run Aim with Purpose** instead of the download button. A browser extension can't start programs by itself, so this uses Chrome/Edge *native messaging* with a tiny launcher that is registered once:

1. Keep `Aim with Purpose.exe` somewhere permanent.
2. Run **`native\install_launcher.bat`** from the unzipped extension folder (or `extension\native\install_launcher.bat` in the repo). It finds the exe automatically — a folder build under the extension folder, its parent folders and their `dist\` subfolders, `Downloads`, `Desktop`, a legacy single-file exe, or the path from a previous install. If your exe lives elsewhere, pass the path:
   ```
   install_launcher.bat "C:\Apps\Aim with Purpose\Aim with Purpose.exe"
   ```
3. Reload the extension on `edge://extensions`, reopen the popup, and press **Run Aim with Purpose**. The status turns green once the server answers, and the download button becomes usable.

The installer writes one manifest to `%LOCALAPPDATA%\Aim with Purpose\native\` and two `HKCU` keys (Edge and Chrome). No admin rights are needed and nothing else is touched. It computes the extension's ID from the folder path the same way Edge/Chrome do, so there is normally nothing to look up — but moving the folder later changes the ID, so re-run the installer after moving it (or pass `-ExtensionId <id>`, shown on `edge://extensions`). Remove it anytime with `install_launcher.bat -Uninstall`.

Run never creates a second server: launching the exe while one is already up just opens the existing tab, and a Windows named mutex stops two instances from ever racing for the port.

### Edge auto-connect (Windows)

This is the simplest route when Edge is your everyday browser:

1. Paste the post link, then open the **key menu** and choose **Edge (auto)**.
2. A separate Edge window opens to the site. Sign in there. This is not your normal Edge profile — the app uses its own at `%LOCALAPPDATA%\Aim with Purpose\edge-profile`.
3. Once the app sees a session cookie, it closes that window and shows **Edge ✓**. Preview and download as usual.
4. On later runs the app reuses the saved session: it opens Edge invisibly, reads the cookies, and closes it — usually in a few seconds.

It requires Microsoft Edge and `websocket-client` (installed with the other dependencies). The debugging port is localhost-only, and the app never sees your password. To sign out or start fresh, delete `%LOCALAPPDATA%\Aim with Purpose` — the next **Edge (auto)** run asks you to sign in again.

### Login-only posts (cookies)

The key menu reads cookies from your browser; it cannot sign in for you.

- **Edge auto-connect** — best on Windows; see above.
- **Firefox** works well on all platforms — sign in there, then pick Firefox in the menu.
- **Chrome / Edge on Windows** encrypt cookies with App-Bound Encryption, which yt-dlp cannot decrypt. You'll see *"Chrome/Edge cookies are locked by Windows"*. Use Edge (auto) or Firefox instead, or:
- **cookies.txt** — install a "Get cookies.txt LOCALLY"-style extension, export cookies for the site while signed in, then choose `cookies.txt` in the key menu and pick the file. It stays in memory and is written to a temporary file only for the request, then deleted.
- **Paste…** — no extension needed: copy the `cookie:` request header from your browser's DevTools and paste it into the menu (see "No extension" below).

### Using Edge (Windows)

**Start with Edge (auto)** above — it lets Edge hand over cookies from the app's own profile, so App-Bound Encryption and the locked cookie database are not a problem.

If you want to use your everyday Edge profile instead, Edge can't hand its cookies to yt-dlp directly: a running Edge locks its cookie database, and even after closing it, Windows App-Bound Encryption blocks decryption. The way around it is to let Edge export the cookies itself:

1. In Edge, install a cookies.txt exporter — search the Edge Add-ons store for `cookies.txt`, or install *Get cookies.txt LOCALLY* from the Chrome Web Store (Edge supports Chrome extensions).
2. Sign in to the site in Edge with the account that can see the post.
3. Open the site, click the extension, and export in **Netscape** format.
4. In the app's key menu choose **cookies.txt** and pick the exported file. Selecting Chrome or Edge afterwards clears it.
5. Delete the export when you're done — it grants account access until the session expires. Re-export if the session is revoked.

The app itself never stores the file; it lives in a temp file only while a request runs.

### No extension: paste the Cookie header

You can skip extensions entirely and let the browser show you its own cookies. This works in Edge, Chrome, or any browser:

1. Sign in and open the post's page — for a private account, use an account that follows it.
2. Press **F12** → **Network**, then reload the page.
3. Click the first request for the site (the page document), open **Request Headers**, and copy the whole `cookie:` value.
4. In the app's key menu choose **Paste…**, paste the header, and click **Load cookies**.

The app converts the header to cookie-file format using the domain of the link you paste, so copy it from the same site you're downloading from. The text goes only to `127.0.0.1` and its temp file is deleted after the request — but it is as sensitive as a password until the session expires.

If the Network list is empty, keep DevTools open and reload; enable **Preserve log** when the page redirects.

### Private Instagram posts

A private account's posts are visible only to its approved followers (and the owner). The app can save one only when the cookies you give it belong to a session that can already see that post. It never asks for an Instagram password.

1. Sign in to Instagram **in Firefox**, using an account that follows the private account.
2. In the key menu, choose **Firefox** — selecting a browser clears any imported `cookies.txt`.
3. Paste the post or reel URL, preview, then download.

If it still reports a login problem:

- Confirm the signed-in account follows the private account, or is its owner.
- Open `instagram.com` in that browser and clear any "suspicious login" or challenge prompt.
- Chrome/Edge cookie decryption is blocked on Windows — use Firefox, or export an `instagram.com` `cookies.txt` and import it.
- Instagram rate-limits aggressively; wait a few minutes before retrying.

Only save posts you have permission to save.

## Supported sites

Subdomains match automatically (for example, `www.` and `m.` variants). This list comes from the `SITES` dictionary in `app.py`.

### Social

Instagram, TikTok, X (Twitter), Threads, Bluesky, Facebook, Snapchat, Reddit, Pinterest, LinkedIn, Tumblr

### Video

YouTube, Vimeo, Dailymotion, Twitch, Kick, Rumble, Odysee, Bilibili, Streamable

### Audio

SoundCloud, Bandcamp, Mixcloud

### Docs

Scribd, arXiv, PubMed Central, Europe PMC

### More

Weibo, VK, OK, Imgur, 9GAG

Document mode isn't limited to the Docs list: any public `http(s)` page works in **Files** mode, so paste a journal article, a course page, or a direct `.pdf`/`.docx`/`.xlsx` link from any site.

### Domains

| Site | Domains |
|---|---|
| Instagram | `instagram.com` |
| TikTok | `tiktok.com` |
| X | `x.com`, `twitter.com` |
| Reddit | `reddit.com`, `redd.it` |
| YouTube | `youtube.com`, `youtu.be` |
| Facebook | `facebook.com`, `fb.watch` |
| Threads | `threads.net`, `threads.com` |
| Bluesky | `bsky.app` |
| Snapchat | `snapchat.com` |
| Pinterest | `pinterest.com`, `pin.it` |
| LinkedIn | `linkedin.com` |
| Tumblr | `tumblr.com` |
| Vimeo | `vimeo.com` |
| Dailymotion | `dailymotion.com`, `dai.ly` |
| Twitch | `twitch.tv` |
| Kick | `kick.com` |
| Rumble | `rumble.com` |
| Odysee | `odysee.com` |
| Bilibili | `bilibili.com`, `b23.tv` |
| Weibo | `weibo.com` |
| VK | `vk.com` |
| OK | `ok.ru` |
| SoundCloud | `soundcloud.com` |
| Bandcamp | `bandcamp.com` |
| Mixcloud | `mixcloud.com` |
| Streamable | `streamable.com` |
| Imgur | `imgur.com` |
| 9GAG | `9gag.com` |
| Scribd | `scribd.com` |
| arXiv | `arxiv.org` |
| PubMed Central | `pmc.ncbi.nlm.nih.gov` |
| Europe PMC | `europepmc.org` |

Because the engine is yt-dlp, many other sites work too — add them to `SITES` to enable them in the UI.

## Download options

| Option | Values | Behavior |
|---|---|---|
| Mode | `video` | Best video + best audio, merged to MP4 |
| | `audio` | Best audio track (M4A when offered) |
| | `image` | The post's pictures, or the video's cover when the page has none |
| | `files` | Documents: a direct file link, or every PDF/Office file linked from an article page |
| | `everything` | Best video, separate audio track, pictures, cover, and documents — zipped |
| Extras | `cover` | Saves the thumbnail/cover image |
| | `subs` | Saves subtitles + auto-captions (`en`, `id`) |
| | `text` | Saves the post caption/description |
| Browser | `off`, `chrome`, `firefox`, `edge`, `safari` | Reads cookies for login-gated posts |

Notes:

- Video output is merged to **MP4** (requires ffmpeg).
- Several links in the box download in parallel.
- Playlist links download only the linked video; multi-item posts and carousels are capped at **20 entries**.
- Files mode accepts any public page and scans it for up to **10** documents (150 MB each); a direct document link downloads immediately. Cookies are only sent to links on the same host as the page you pasted.
- **Scribd** documents are saved as a PDF of the viewer's preview pages — paste the normal document page, or its `/embeds/<id>/content?access_key=…` URL. The access key is read from the URL when present and discovered from the page otherwise. If Scribd doesn't expose the document, the app says so and asks for the embed URL.
- A download that produces more than one file (carousel, several documents, extras enabled, or Everything mode) is returned as **`aim-with-purpose.zip`**.
- Temp files are written to the OS temp directory and deleted immediately after the response.

## How it works

```
Browser (embedded UI)
   │  POST /info or /download (JSON)
   ▼
Flask app (127.0.0.1:5000)
   │  yt-dlp extracts/downloads into a temp dir
   ▼
Source site (Instagram, YouTube, …)
   │  file(s)
   ▼
Flask streams the file back (or zips multiple files)
   ▼
Browser saves it to your Downloads folder
```

- The UI sends the link, chosen media type, extras, and optional browser name to the local server.
- The browser extension does the same through a one-time ticket, then lets the browser's own download manager save the file.
- The server validates the URL against the supported-domain list and the option values before invoking yt-dlp. In **Files** and **Everything** modes any public page is accepted, because documents often live on sites that aren't in the list.
- Document links are streamed straight back (size-capped, public hosts only). Article pages are scanned for citation-metadata PDFs and document links, and Scribd documents are rebuilt page by page with Pillow into a single PDF.
- For previews, the thumbnail is downloaded server-side (many sites block hotlinking) and returned as a data URI. Only public hosts are fetched, and the response is capped at 3 MB.
- Cookies, when selected, are read from your local browser by yt-dlp for that request only and are never stored by the app.

## API reference

The local server exposes these endpoints. All request/response bodies are JSON unless noted.

### `GET /`

Returns the single-page UI (HTML), with a per-run token embedded for the tab-lifecycle calls.

### `GET /favicon.svg`

Returns the embedded app icon.

### `GET /sites`

Returns the supported sites grouped for display.

```json
[
  {
    "group": "Social",
    "sites": [
      { "name": "Instagram", "domains": ["instagram.com"] }
    ]
  }
]
```

### `POST /info`

Fetch metadata for a link without downloading.

Request:

```json
{
  "url": "https://www.instagram.com/p/...",
  "browser": "",
  "mode": "video",
  "extras": { "cover": false, "subs": false, "text": false }
}
```

Response `200`:

```json
{
  "site": "Instagram",
  "uploader": "account_name",
  "duration": 42.5,
  "count": 1,
  "thumb": "data:image/jpeg;base64,..."
}
```

Errors: `400` with `{ "error": "Link not supported" }` (also `Unsupported browser`, `Unsupported type`, or a friendly extraction error).

### `POST /download`

Download a link using the same request body as `/info`.

Response:

- `200` — attachment. A single file keeps its original name; multiple files are returned as `aim-with-purpose.zip` (`application/zip`).
- `400` — `{ "error": "..." }` for invalid input or a failed download.
- `404` — `{ "error": "Nothing found" }` if yt-dlp produced no files.

Error messages are intentionally friendly: `Needs ffmpeg installed`, `Needs a login. Try the key menu`, `Couldn't get that video`.

### `GET /health`

Returns `{ "app": "aim-with-purpose" }`. The extension popup uses it to show whether the local app is running, and the app itself uses it on startup: launching the .exe (or `app.py`) while an instance is already serving opens the existing tab and exits. A Windows named mutex backs this up, so two instances can never race for the port — only one server process ever exists.

### Browser extension endpoints

#### `POST /ext/ticket`

Used by the extension. Takes the same JSON body as `/download`, including `cookies` as a DevTools `Cookie:` header or cookies.txt text. Returns `{ "token": "...", "url": "http://127.0.0.1:5000/ext/file/<token>" }` without downloading yet. Tickets expire after 5 minutes; asking for the same URL again within that window re-serves the result instead of failing, so a browser retry never saves an error page as a file.

#### `GET /ext/file/<token>`

Consumes a ticket and returns the download (same single-file/ZIP behavior as `/download`). An unknown or already-used token returns `404 { "error": "Ticket expired" }`.

### Edge auto-connect (Windows)

#### `POST /edge/start`

Opens the app-managed Edge profile for a one-time sign-in, or harvests a session saved there. Request:

```json
{ "url": "https://www.instagram.com/p/..." }
```

Omit `url` to sign in to Instagram by default. Returns `{ "phase": "waiting" }`; `400` if Edge or `websocket-client` is missing or the link is unsupported, `409` if a run is already in progress, and `415` if the body is not JSON.

#### `GET /edge/status`

Returns `{ "phase": ..., "error": ..., "cookies": ... }`. `phase` is `waiting`, `ready`, `error`, or `idle`. The Netscape-format `cookies` string is handed out once, with the `ready` response.

#### `POST /edge/cancel`

Closes the Edge window belonging to the current run. Requires a JSON body (send `{}`).

### `POST /alive` / `POST /leave`

The page reports tab liveness so the app can stop itself. Both take `{ "token": "...", "tab": "..." }`, where the token is embedded in the page and the tab id is a per-load random string.

- `/alive` — sent every 4 seconds; keeps the app running.
- `/leave` — sent with `sendBeacon` when the page unloads; if it was the last tab, the server closes any Edge window it owns and exits after 5 seconds. A reload registers the new page in time to cancel that.

Tabs that stop heartbeating (browser crash, killed tab) are pruned after 15 seconds, and the same shutdown follows.

## Configuration

All configuration lives at the top of `app.py`.

### Add a supported site

```python
SITES = {
    # existing entries...
    "example.com": "Example",
}
```

Subdomains match automatically. To control where it appears in the "Works with" list, add the label to a group in `GROUPS`; unlisted labels fall under **More**.

### Change the port or host

At the bottom of `app.py`:

```python
URL = "http://127.0.0.1:5000"
app.run(host="127.0.0.1", port=5000, debug=False)
```

Keep the host at `127.0.0.1` unless you deliberately want other devices on your network to reach it.

### Playlist cap

`base_opts()` sets `playlistend: 20`. Adjust it if you need more entries per link.

## Troubleshooting

| Problem | Fix |
|---|---|
| `Needs ffmpeg installed` | Install ffmpeg and ensure `ffmpeg` is on your `PATH`; restart the terminal. |
| `Needs a login. Import cookies.txt or reuse a browser login` | Sign in in your browser, then pick it in the key menu — or export `cookies.txt` and import it there. |
| `Chrome/Edge cookies are locked by Windows` | Windows App-Bound Encryption blocks Chrome/Edge cookie reads. Use **Edge (auto)**, Firefox, or import a `cookies.txt` export. |
| `Microsoft Edge was not found` | Edge auto-connect is Windows-only. On macOS/Linux use Firefox, `cookies.txt`, or Paste…. |
| `Sign-in wasn't detected` | Sign in fully in the window Edge (auto) opened, then wait a few seconds. If it still fails, delete `%LOCALAPPDATA%\Aim with Purpose` and try again. |
| `Not a Netscape cookies.txt file` | Export the file in Netscape format ("Get cookies.txt LOCALLY" extensions do this by default). |
| `Couldn't get that video` / a site stopped working | Update the engine: `pip install -U yt-dlp`, then restart the app. |
| Clipboard button does nothing | Allow clipboard access in the browser, or paste manually with `Ctrl+V`. |
| Extension button shows `!` | Start Aim with Purpose and keep its tab open. The badge tooltip names the error; make sure the page is a supported site. |
| Extension download fails with `Couldn't download - Network issue` | The local app stopped before it could send the file (tab or window closed, PC slept, or the app was killed). The failed item is named after its one-time ticket, not the video. Start Aim with Purpose again, keep its tab open, and retry. |
| App disappears after I close the tab | Intended — closing the last tab stops the server and any Edge window it opened. Run `start.bat` / `start.sh` (or the .exe) to open it again. |
| SmartScreen says "Windows protected your PC" | The .exe is unsigned. Choose **More info → Run anyway**, or build it yourself with `build_exe.bat`. |
| A site stopped working in the .exe | The exe bundles yt-dlp at build time. Download the latest release, or run from source and `pip install -U yt-dlp`. |
| Port 5000 already in use | Change `port=5000` near the bottom of `app.py` (source), or close the other copy of the app. |
| Scribd says "Scribd didn't expose this document" | That page has no preview viewer. Open the document on Scribd, copy its Embed URL (the `/embeds/<id>/content?access_key=…` one) and paste that instead. |
| Files mode finds no documents | The page likely loads file links with JavaScript. Paste the direct file link (right-click the file → Copy link) instead. |
| App won't start | From source, run `pip install -r requirements.txt` and make sure Python 3.11+ is installed. For the .exe, make sure port 5000 is free and try again. |

## Building the Windows .exe

[PyInstaller](https://pyinstaller.org/) bundles the server, yt-dlp, websocket-client, and Pillow into one executable. On Windows, run:

```bat
build_exe.bat
```

Or run the steps yourself:

```bat
pip install -r requirements.txt -r requirements-build.txt
pyinstaller --noconfirm --clean --onefile --noconsole --name "Aim with Purpose" --icon packaging\awp.ico --version-file packaging\version_info.txt --collect-all yt_dlp app.py
```

The result is `dist\Aim with Purpose.exe` (about 24 MB). It is built windowless, so no console window opens — the app lives entirely in the browser tab. It includes the yt-dlp version installed at build time, so rebuild or ship a new release when a site's extractor changes. Set `AWP_NO_BROWSER=1` to start the server without opening a browser.

## Testing

The smoke tests run offline — yt-dlp downloads, thumbnail fetches, and document fetches are stubbed.

```bash
python -m unittest -v
```

Coverage: routing, input validation, media and document modes (video/audio/image/files/everything), direct-link and page-scan document downloads, Scribd preview assembly, security headers, Host checking, download streaming, ZIP output, temp-file cleanup, Edge cookie conversion/filtering, and tab-lifecycle tokens.

The same suite runs in GitHub Actions on every push and pull request against Python 3.11, 3.12, 3.13, and 3.14 (see `.github/workflows/tests.yml`).

## Privacy and security

- The server binds to `127.0.0.1` only — it is not reachable from other machines on your network.
- Requests are rejected unless the `Host` header is `localhost`, `127.0.0.1`, or `::1`, which blocks DNS-rebinding attempts.
- No telemetry, no external backend; traffic goes only between your machine and the source site.
- The page sends only a liveness heartbeat (run token + random tab id) to the local server; nothing else leaves the UI.
- The browser extension talks only to `127.0.0.1:5000`; it reads cookies for the clicked supported site and sends them only to the local app for that download, where they are held in memory for at most 5 minutes.
- Temporary downloads live in the OS temp folder and are removed after each request.
- Edge auto-connect keeps its own profile in `%LOCALAPPDATA%\Aim with Purpose\edge-profile` and uses a localhost-only debugging port that exists only while Edge is open. Your normal Edge profile is never touched, and the app closes the window after reading the session.
- Thumbnail fetching validates that the host resolves to a public IP, re-checks the final URL after redirects (basic SSRF protection), and rejects non-image content.
- Cookies live only for one request: browser cookies are read by yt-dlp, and an imported `cookies.txt` is written to a temporary file that is deleted as soon as the extraction finishes. Nothing is stored by this app.

## Legal notice

This tool is for saving content you **own** or have **permission** to save. Respect each platform's terms of service and applicable copyright law. The authors take no responsibility for misuse.

## Project structure

```
aim-with-purpose/
├── app.py                  # Flask server + embedded HTML/CSS/JS UI
├── extension/              # one-click Edge/Chrome extension (Manifest V3)
│   ├── manifest.json
│   ├── background.js
│   └── icons/              # 16/32/48/128 px
├── build_exe.bat           # builds the Windows .exe with PyInstaller
├── packaging/
│   ├── awp.ico             # app icon for the .exe
│   └── version_info.txt    # Windows file version metadata
├── requirements.txt        # runtime dependencies
├── requirements-build.txt  # PyInstaller (build only)
├── start.bat               # Windows launcher (installs deps, runs app)
├── start.sh                # macOS/Linux launcher (executable)
├── test_app.py             # offline smoke tests (unittest)
├── docs/
│   └── preview.png         # interface screenshot
├── .github/
│   └── workflows/
│       └── tests.yml       # CI: unittest on Python 3.11–3.14
├── .gitignore              # Python/OS/editor/build ignores
├── .gitattributes          # line-ending rules
├── README.md
└── LICENSE
```

## License

[MIT](LICENSE) © 2026 ffrizzy
