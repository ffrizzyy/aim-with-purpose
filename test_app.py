"""Offline smoke tests for Aim with Purpose. Run: python -m unittest -v"""

import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
import urllib.error
import zipfile
from contextlib import contextmanager
from unittest import mock

import app

LAST = {}


class FakeYDL:
    files = ["mp4"]
    info = None

    def __init__(self, opts):
        self.opts = opts
        cookiefile = opts.get("cookiefile")
        LAST["cookiefile"] = cookiefile
        LAST["cookie_exists"] = bool(cookiefile) and os.path.exists(cookiefile)
        LAST["cookie_text"] = None
        if LAST["cookie_exists"]:
            with open(cookiefile, encoding="utf-8") as fh:
                LAST["cookie_text"] = fh.read()
        LAST["cookies_from_browser"] = opts.get("cookiesfrombrowser")
        LAST["ydl"] = self
        LAST.setdefault("passes", []).append(opts)
        self.tmp = os.path.dirname(opts["outtmpl"]) if "outtmpl" in opts else None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def extract_info(self, url, download=False):
        info = {"title": "x", "uploader": "someone", "duration": 3, "thumbnail": None, "formats": []}
        info.update(type(self).info or {})
        return info

    def download(self, urls):
        for ext in type(self).files:
            path = self.opts["outtmpl"] % {
                "id": "abc123", "title": "x", "ext": ext,
                "artist,uploader": "Singer", "artist": "Singer", "uploader": "Singer",
            }
            with open(path, "wb") as fh:
                fh.write(b"payload-" + ext.encode())


class FailYDL(FakeYDL):
    def download(self, urls):
        raise RuntimeError("boom")


class HoldYDL(FakeYDL):
    gate = threading.Event()

    def download(self, urls):
        type(self).gate.wait(5)
        super().download(urls)


class InfoFailYDL(FakeYDL):
    def extract_info(self, url, download=False):
        raise RuntimeError("ERROR: [instagram:user] nasa: Unable to extract data")


class CookieFailYDL(FakeYDL):
    """Fails whenever browser cookies are supplied, like YouTube's session checks."""

    def extract_info(self, url, download=False):
        if self.opts.get("cookiefile") or self.opts.get("cookiesfrombrowser"):
            raise RuntimeError("HTTP Error 403: Forbidden")
        return super().extract_info(url, download)

    def download(self, urls):
        if self.opts.get("cookiefile") or self.opts.get("cookiesfrombrowser"):
            raise RuntimeError("HTTP Error 403: Forbidden")
        super().download(urls)


class HalfListYDL(FakeYDL):
    """Fails for any URL containing 'bad', like one dead song in a checklist."""

    def download(self, urls):
        if any("v=bad" in u for u in urls):
            raise RuntimeError("ERROR: [youtube] bad: Video unavailable")
        super().download(urls)


class FakeHeaders:
    def __init__(self, ctype):
        self.ctype = ctype

    def get_content_type(self):
        return self.ctype


class FakeResponse:
    def __init__(self, url, ctype="image/jpeg", body=b"img"):
        self.url = url
        self.headers = FakeHeaders(ctype)
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def geturl(self):
        return self.url

    def read(self, size):
        return self.body


class DocHeaders:
    def __init__(self, ctype, cd="", encoding=""):
        self.map = {"Content-Disposition": cd, "Content-Encoding": encoding}
        self.ctype = ctype

    def get(self, name, default=None):
        return self.map.get(name) or default

    def get_content_type(self):
        return self.ctype


class DocResponse:
    def __init__(self, url, ctype, body, cd="", encoding=""):
        self.url, self.body, self.pos = url, body, 0
        self.headers = DocHeaders(ctype, cd, encoding)

    def geturl(self):
        return self.url

    def read(self, size=65536):
        chunk = self.body[self.pos:self.pos + size]
        self.pos += len(chunk)
        return chunk

    def close(self):
        pass


def jpeg_bytes(w=40, h=60, color=(200, 200, 200)):
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "JPEG")
    return buf.getvalue()


def doc_get(mapping):
    """side_effect for app._get: URL -> DocResponse, unknown URL -> 404."""
    def getter(url, cookies="", referer=None, timeout=40):
        if url not in mapping:
            raise app.DocError("That file was not found")
        return mapping[url]
    return getter


@contextmanager
def doc_mocks(mapping):
    with mock.patch.object(app, "_get", side_effect=doc_get(mapping)), \
            mock.patch.object(app, "is_public_host", return_value=True):
        yield


SCRIBD_SPANS = ('<div class="ff1" style="font-size:64px">'
                '<span class=a style="left:100px;top:200px">Hello <span class=l6>page</span></span>'
                "</div>")


def scribd_body(pages, count=None, title="Test Doc"):
    count = len(pages) if count is None else count
    parts = [f'<script>new Scribd.EmbedsShow("#x", {{"document":{{"id":123,'
             f'"page_count":{count},"title":"{title}"}}}});</script>']
    for num, html in pages.items():
        parts.append(f'<div class="outer_page only_ie6_border " id="outer_page_{num}">'
                     f'<div class="newpage" id="page{num}">{html}</div></div>')
    return "".join(parts)


class AppTests(unittest.TestCase):
    def setUp(self):
        self.client = app.app.test_client()
        LAST.clear()
        with app.TABS_LOCK:
            app.TABS.clear()
        with app.EXT_LOCK:
            app.EXT_JOBS.clear()
        with app.EXT_BUSY_LOCK:
            app.EXT_BUSY = 0
            app.EXT_BUSY_AT = 0.0
        with app.JOBS_LOCK:
            app.JOBS.clear()
        with app.WORKERS_LOCK:
            app.WORKERS.clear()
        with app.KILL_LOCK:
            app.KILL_QUEUE.clear()
        app.STOP_AT = None
        try:
            os.unlink(app.LAUNCH_MARK)
        except OSError:
            pass
        app.TABS_SEEN = False

    def test_index_renders_with_security_headers(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Aim with Purpose", r.data)
        self.assertIsNotNone(r.headers.get("Content-Security-Policy"))
        self.assertEqual(r.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(r.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(r.headers.get("Referrer-Policy"), "no-referrer")

    def test_site_groups(self):
        groups = {g["group"]: len(g["sites"]) for g in self.client.get("/sites").get_json()}
        self.assertEqual(groups, {"Social": 11, "Video": 9, "Audio": 3, "Docs": 4, "More": 5})

    def test_validation_errors(self):
        cases = [
            ({}, "Link not supported"),
            ({"url": "https://example.com/x"}, "Link not supported"),
            ({"url": "https://x.com/a", "browser": "netscape"}, "Unsupported browser"),
            ({"url": "https://x.com/a", "mode": "4k"}, "Unsupported type"),
        ]
        for body, error in cases:
            with self.subTest(body=body):
                r = self.client.post("/info", json=body)
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.get_json()["error"], error)

        r = self.client.post("/download", json={"url": "https://example.com/x"})
        self.assertEqual(r.status_code, 400)

    def test_site_matching(self):
        self.assertEqual(app.site_for("https://www.instagram.com/p/x"), "Instagram")
        self.assertEqual(app.site_for("https://redd.it/x"), "Reddit")
        self.assertEqual(app.site_for("https://x.com/a"), "X")
        self.assertIsNone(app.site_for("https://evilinstagram.com/x"))
        self.assertIsNone(app.site_for("ftp://youtube.com/x"))

    def test_friendly_login_errors(self):
        for msg in ("please log in", "sign in to confirm", "not a bot", "login required", "private"):
            with self.subTest(msg=msg):
                self.assertEqual(
                    app.friendly(Exception(msg)),
                    "Needs a login. Import cookies.txt or reuse a browser login",
                )
        self.assertEqual(app.friendly(Exception("boom")), "Couldn't get that video")
        self.assertIn(
            "Chrome/Edge cookies are locked by Windows",
            app.friendly(Exception("ERROR: Failed to decrypt with DPAPI")),
        )
        self.assertIn(
            "Export a cookies.txt file",
            app.friendly(Exception("ERROR: Could not copy Chrome cookie database.")),
        )

    def test_cookies_file_used_and_removed(self):
        cookies = (
            "# Netscape HTTP Cookie File\n"
            ".x.com\tTRUE\t/\tFALSE\t1999999999\tauth_token\tabc\n"
        )
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post("/info", json={"url": "https://x.com/a", "cookies": cookies})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(LAST["cookie_exists"])
        self.assertFalse(os.path.exists(LAST["cookiefile"]))
        self.assertIsNone(LAST["cookies_from_browser"])

    def test_cookies_file_overrides_browser(self):
        cookies = "# HTTP Cookie File\n.x.com\tTRUE\t/\tFALSE\t1999999999\ta\tb\n"
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post(
                "/download",
                json={"url": "https://x.com/a", "mode": "video", "browser": "firefox", "cookies": cookies},
            )
            r.get_data()
        self.assertEqual(r.status_code, 200)
        self.assertTrue(LAST["cookie_exists"])
        self.assertFalse(os.path.exists(LAST["cookiefile"]))
        r.close()

    def test_cookie_header_is_converted(self):
        header = "Cookie: sessionid=abc; csrftoken=def=ghi; empty="
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post(
                "/info",
                json={"url": "https://www.instagram.com/p/abc/", "cookies": header},
            )
        self.assertEqual(r.status_code, 200)
        text = LAST["cookie_text"]
        self.assertTrue(text.startswith("# Netscape HTTP Cookie File"))
        self.assertIn(".instagram.com\tTRUE\t/\tTRUE\t2147483647\tsessionid\tabc", text)
        self.assertIn("\tcsrftoken\tdef=ghi", text)
        self.assertIn("\tempty\t", text)
        self.assertFalse(os.path.exists(LAST["cookiefile"]))

    def test_cookie_validation(self):
        cases = [
            ({"url": "https://x.com/a", "cookies": "not a cookie file"},
             "Not a cookies.txt file or Cookie header"),
            ({"url": "https://x.com/a", "cookies": "# Netscape HTTP Cookie File\n" + "x" * 2_000_001},
             "Cookies file is too large"),
        ]
        for body, error in cases:
            with self.subTest(error=error):
                r = self.client.post("/info", json=body)
                self.assertEqual(r.status_code, 400)
                self.assertEqual(r.get_json()["error"], error)

    def test_untrusted_host_rejected(self):
        for base in ("http://evil.example", "http://evil.example:5000", "http://127.0.0.2:5000"):
            with self.subTest(base=base):
                self.assertEqual(self.client.get("/", base_url=base).status_code, 403)
        for base in ("http://127.0.0.1:5000", "http://localhost:5000", "http://[::1]:5000"):
            with self.subTest(base=base):
                self.assertEqual(self.client.get("/", base_url=base).status_code, 200)

    def test_single_download_streams_and_cleans_up(self):
        FakeYDL.files = ["mp4"]
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post("/download", json={"url": "https://x.com/a"})
            data = r.get_data()
            self.assertEqual(r.status_code, 200)
            self.assertIn("abc123.mp4", r.headers.get("Content-Disposition"))
            self.assertEqual(data, b"payload-mp4")
            self.assertFalse(os.path.exists(LAST["ydl"].tmp))
            r.close()

    def test_multi_file_download_returns_zip_and_cleans_up(self):
        FakeYDL.files = ["mp4", "webp"]
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post("/download", json={"url": "https://x.com/a"})
            data = r.get_data()
            self.assertEqual(r.status_code, 200)
            self.assertIn("aim-with-purpose.zip", r.headers.get("Content-Disposition"))
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                self.assertEqual(sorted(zf.namelist()), ["abc123.mp4", "abc123.webp"])
            self.assertFalse(os.path.exists(LAST["ydl"].tmp))
            r.close()

    def test_failed_download_cleans_temp(self):
        with mock.patch.object(app, "YoutubeDL", FailYDL):
            r = self.client.post("/download", json={"url": "https://x.com/a"})
            self.assertEqual(r.status_code, 400)
            self.assertFalse(os.path.exists(LAST["ydl"].tmp))

    def _wait_ext(self, token, timeout=10):
        deadline = time.time() + timeout
        body = None
        while time.time() < deadline:
            r = self.client.get("/ext/ready/" + token)
            if r.status_code == 200:
                body = r.get_json()
                if body["status"] != "working":
                    break
            time.sleep(0.02)
        self.assertIsNotNone(body, "extension package did not finish")
        while time.time() < deadline and app.EXT_BUSY:
            time.sleep(0.02)
        return body

    def test_extension_ticket_downloads_once(self):
        FakeYDL.files = ["mp4"]
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post("/ext/ticket", json={"url": "https://x.com/a"})
            self.assertEqual(r.status_code, 200)
            ticket = r.get_json()
            self.assertTrue(ticket["url"].endswith("/ext/file/" + ticket["token"]))
            self.assertEqual(len(app.EXT_JOBS), 1)
            ready = self._wait_ext(ticket["token"])
            self.assertEqual(ready["status"], "ready")
            self.assertTrue(ready["url"].endswith("/ext/file/" + ticket["token"]))
            entry = app.EXT_JOBS[ticket["token"]]
            tmp = entry["tmp"]
            self.assertTrue(os.path.exists(entry["path"]))

            # Chrome only gets this URL once the file exists; serving is instant.
            f = self.client.get("/ext/file/" + ticket["token"])
            body = f.get_data()
            self.assertEqual(f.status_code, 200)
            self.assertIn("abc123.mp4", f.headers.get("Content-Disposition"))
            f.close()
            self.assertEqual(body, b"payload-mp4")
            self.assertEqual(app.EXT_BUSY, 0)

            # A browser retry re-serves the finished file instead of saving a 404.
            f = self.client.get("/ext/file/" + ticket["token"])
            self.assertEqual(f.status_code, 200)
            self.assertEqual(f.get_data(), b"payload-mp4")
            f.close()

            app.EXT_JOBS[ticket["token"]]["at"] = 0
            app._ext_prune()
        self.assertFalse(os.path.exists(tmp))
        self.assertEqual(self.client.get("/ext/file/" + ticket["token"]).status_code, 404)

    def test_extension_failure_never_starts_a_browser_download(self):
        with mock.patch.object(app, "YoutubeDL", FailYDL):
            r = self.client.post("/ext/ticket", json={"url": "https://x.com/a"})
            self.assertEqual(r.status_code, 200)
            token = r.get_json()["token"]
            ready = self._wait_ext(token)
        self.assertEqual(ready["status"], "error")
        self.assertIn("error", ready)

    def test_ext_ready_reports_a_stalled_job_at_once(self):
        # The prep thread can be stuck inside yt-dlp where it cannot be
        # cancelled; the job watchdog marks it failed and the extension must
        # hear that instead of polling "working" forever.
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post("/ext/ticket", json={"url": "https://x.com/a"})
            token = r.get_json()["token"]
            self._wait_ext(token)
        entry = app.EXT_JOBS[token]
        entry["status"] = "working"
        entry["job"]["status"] = "error"
        entry["job"]["error"] = "Download stalled — no progress for 5 minutes"
        body = self.client.get("/ext/ready/" + token).get_json()
        self.assertEqual(body["status"], "error")
        self.assertEqual(body["error"], "Download stalled — no progress for 5 minutes")
        self.assertEqual(self.client.get("/ext/file/" + token).status_code, 409)

    def test_extension_ticket_reuses_active_job(self):
        HoldYDL.files = ["mp4"]
        HoldYDL.gate.clear()
        try:
            with mock.patch.object(app, "YoutubeDL", HoldYDL):
                one = self.client.post("/ext/ticket", json={"url": "https://x.com/a"}).get_json()
                two = self.client.post("/ext/ticket", json={"url": "https://x.com/a"}).get_json()
                self.assertEqual(one["token"], two["token"])
                self.assertEqual(len(app.EXT_JOBS), 1)
                HoldYDL.gate.set()
                self._wait_ext(one["token"])
        finally:
            HoldYDL.gate.set()

    def test_extension_ticket_converts_cookies(self):
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post(
                "/ext/ticket",
                json={
                    "url": "https://www.instagram.com/p/abc/",
                    "cookies": "Cookie: sessionid=abc; csrftoken=def",
                },
            )
            self.assertEqual(r.status_code, 200)
            self._wait_ext(r.get_json()["token"])
        self.assertIn(".instagram.com\tTRUE\t/\tTRUE\t2147483647\tsessionid\tabc", LAST["cookie_text"])

    def test_extension_ticket_validation_and_expiry(self):
        plain = self.client.post("/ext/ticket", data="{}", content_type="text/plain")
        self.assertEqual(plain.status_code, 415)

        r = self.client.post("/ext/ticket", json={"url": "https://example.com/x"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], "Link not supported")
        self.assertEqual(self.client.get("/ext/file/missing").status_code, 404)
        self.assertEqual(self.client.get("/ext/ready/missing").status_code, 404)

        app.EXT_JOBS["old"] = {"at": 0}
        app._ext_prune()
        self.assertNotIn("old", app.EXT_JOBS)

    def test_extension_preflight_check(self):
        plain = self.client.post("/ext/check", data="{}", content_type="text/plain")
        self.assertEqual(plain.status_code, 415)

        r = self.client.post("/ext/check", json={"url": "https://example.com/x"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], "Link not supported")

        with mock.patch.object(app, "YoutubeDL", InfoFailYDL):
            r = self.client.post("/ext/check", json={"url": "https://www.instagram.com/p/CxPTtJCPir6/"})
            self.assertEqual(r.status_code, 400)
            self.assertEqual(
                r.get_json()["error"],
                "Instagram needs a login. Import cookies.txt or reuse a browser login",
            )

        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post("/ext/check", json={"url": "https://x.com/a"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_json(), {"ok": True})
        opts = LAST["ydl"].opts
        self.assertTrue(opts.get("skip_download"))
        self.assertEqual(opts.get("extract_flat"), "in_playlist")

    def test_media_modes_pick_formats(self):
        FakeYDL.files = ["mp4"]
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/watch?v=abc", "mode": "audio"}
            )
            r.get_data()
            r.close()
        opts = LAST["ydl"].opts
        self.assertEqual(opts["format"], app.AUDIO_FORMAT)
        self.assertTrue(opts["outtmpl"].endswith("%(artist,uploader)s - %(title)s.%(ext)s"))
        self.assertEqual(opts["socket_timeout"], 30)
        self.assertNotIn("merge_output_format", opts)
        self.assertNotIn("postprocessors", opts)

        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post(
                "/download", json={"url": "https://www.youtube.com/watch?v=abc", "mode": "audio"}
            )
            r.get_data()
            r.close()
        self.assertTrue(LAST["ydl"].opts["outtmpl"].endswith("%(id)s.%(ext)s"))

        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post(
                "/download", json={"url": "https://www.youtube.com/watch?v=abc", "mode": "video"}
            )
            r.get_data()
            r.close()
        opts = LAST["ydl"].opts
        self.assertEqual(opts["format"], app.VIDEO_FORMAT)
        self.assertEqual(opts["merge_output_format"], "mp4")

    def test_whole_playlist_downloads_every_entry(self):
        self.assertTrue(app.is_youtube_playlist("https://music.youtube.com/playlist?list=PLabc"))
        self.assertFalse(app.is_youtube_playlist("https://music.youtube.com/watch?v=abc&list=PLabc"))
        self.assertTrue(app.is_youtube_playlist("https://www.youtube.com/playlist?list=PLabc"))
        self.assertFalse(app.is_youtube_playlist("https://www.youtube.com/watch?v=abc&list=PLabc"))

        FakeYDL.files = ["m4a"]
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio"}
            )
            r.get_data()
            r.close()
        self.assertEqual(r.status_code, 200)
        opts = LAST["ydl"].opts
        self.assertIsNone(opts["playlistend"])
        self.assertEqual(opts["format"], app.AUDIO_FORMAT)

        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/watch?v=abc", "mode": "audio"}
            )
            r.get_data()
            r.close()
        self.assertEqual(LAST["ydl"].opts["playlistend"], 20)

    def test_playlist_skips_bad_entries_and_reports(self):
        class PartialYDL(FakeYDL):
            files = ["m4a"]

            def download(self, urls):
                super().download(urls)
                self.opts["logger"].error(
                    "ERROR: [youtube] rawsong0001: Private video. Sign in if you've been granted access")

        with mock.patch.object(app, "YoutubeDL", PartialYDL):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio"}
            )
            data = r.get_data()
            self.assertEqual(r.status_code, 200)
            self.assertIn("filename=x.zip", r.headers.get("Content-Disposition"))
            r.close()
        down = [o for o in LAST["passes"] if "format" in o][0]
        self.assertTrue(down.get("ignoreerrors"))
        self.assertIn("logger", down)

        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = zf.namelist()
            self.assertIn("Singer - x.m4a", names)
            self.assertIn("skipped songs.txt", names)
            report = zf.read("skipped songs.txt").decode("utf-8")
        self.assertIn("Downloaded 1 of 2 songs", report)
        self.assertIn("https://music.youtube.com/watch?v=rawsong0001", report)
        self.assertIn("Private video", report)

    def test_playlist_all_skipped_returns_error(self):
        class AllBadYDL(FakeYDL):
            def download(self, urls):
                self.opts["logger"].error("ERROR: [youtube] gone1234: Video unavailable")

        with mock.patch.object(app, "YoutubeDL", AllBadYDL):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio"}
            )
        self.assertEqual(r.status_code, 400)
        self.assertIn("skipped", r.get_json()["error"])

    def test_private_playlist_warns_immediately(self):
        class PrivateYDL(FakeYDL):
            def extract_info(self, url, download=False):
                raise RuntimeError(
                    "ERROR: [youtube:tab] PLabc: This playlist is private. Sign in if you've been granted access")

            def download(self, urls):
                raise AssertionError("download must not start")

        with mock.patch.object(app, "YoutubeDL", PrivateYDL):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio"}
            )
        self.assertEqual(r.status_code, 400)
        self.assertIn("private", r.get_json()["error"].lower())
        self.assertFalse([o for o in LAST["passes"] if "format" in o])

    def test_empty_playlist_warns_instead_of_downloading(self):
        class EmptyYDL(FakeYDL):
            def extract_info(self, url, download=False):
                return {"entries": []}

            def download(self, urls):
                raise AssertionError("download must not start")

        with mock.patch.object(app, "YoutubeDL", EmptyYDL):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio"}
            )
        self.assertEqual(r.status_code, 400)
        self.assertIn("no visible songs", r.get_json()["error"])
        self.assertFalse([o for o in LAST["passes"] if "format" in o])

    def test_playlist_bot_check_aborts_the_whole_playlist(self):
        class BotYDL(FakeYDL):
            def download(self, urls):
                # Exactly what yt-dlp does on a stale YouTube session: the
                # error goes through the logger, then the next entry starts.
                self.opts["logger"].error(
                    "ERROR: [youtube] abc12345678: Sign in to confirm you're not a bot. "
                    "Use --cookies-from-browser or --cookies for the authentication")

        started = time.time()
        with mock.patch.object(app, "YoutubeDL", BotYDL):
            r = self.client.post(
                "/download",
                json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio",
                      "cookies": "Cookie: SID=abc"},
            )
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], app.PLAYLIST_LOGIN_MSG)
        self.assertLess(time.time() - started, 5)
        # One playlist pass only: no retry pass, no re-upload searches.
        self.assertEqual(len([o for o in LAST["passes"] if "format" in o]), 1)
        self.assertFalse([o for o in LAST["passes"] if o.get("sleep_interval")])
        job = self.client.get("/jobs").get_json()["jobs"][0]
        self.assertEqual(job["status"], "error")
        self.assertEqual(job["error"], app.PLAYLIST_LOGIN_MSG)

    def test_locked_playlist_fails_fast_without_retries(self):
        class LockedYDL(FakeYDL):
            def download(self, urls):
                self.opts["logger"].error(
                    "ERROR: [youtube] rawsong0001: Private video. Sign in if you've been granted access")

        with mock.patch.object(app, "YoutubeDL", LockedYDL):
            r = self.client.post(
                "/download",
                json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio",
                      "cookies": "Cookie: SID=abc"},
            )
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], app.PLAYLIST_PRIVATE_MSG)
        # Anonymous pass first, then the skipped ids with the signed-in
        # session; the retry pass and alternate-upload searches are all
        # pointless here.
        formatted = [o for o in LAST["passes"] if "format" in o]
        self.assertEqual(len(formatted), 2)
        self.assertFalse(formatted[0].get("cookiefile"))
        self.assertTrue(formatted[1].get("cookiefile"))
        self.assertFalse([o for o in LAST["passes"] if o.get("sleep_interval")])

    def test_playlist_fatal_messages(self):
        self.assertEqual(app._playlist_fatal("Sign in to confirm you\u2019re not a bot"),
                         app.PLAYLIST_LOGIN_MSG)
        self.assertEqual(app._playlist_fatal("ERROR: This playlist is private."),
                         app.PLAYLIST_PRIVATE_MSG)
        self.assertEqual(app._playlist_fatal("ERROR: [youtube] abc12345678: Video unavailable"), "")
        from yt_dlp.utils import DownloadCancelled
        err = app._playlist_auth_error("locked")
        self.assertIsInstance(err, app.PlaylistAuthError)
        self.assertIsInstance(err, DownloadCancelled)

    def test_locked_out_reasons(self):
        self.assertTrue(app._locked_out([
            "ERROR: [youtube] rawsong0001: Private video. Sign in if you've been granted access",
            "ERROR: [youtube] rawsong0002: Sign in to confirm your age",
        ]))
        self.assertFalse(app._locked_out([
            "ERROR: [youtube] rawsong0001: Video unavailable",
        ]))
        self.assertFalse(app._locked_out([]))

    def test_logger_attributes_idless_errors_to_current_entry(self):
        sink = []
        log = app._YtdlErrors(sink)
        log.debug("[youtube] abc12345678: Downloading webpage")
        log.error("ERROR: unable to download video data: HTTP Error 403: Forbidden")
        self.assertEqual(sink, ["ERROR: [youtube] abc12345678: unable to download "
                                "video data: HTTP Error 403: Forbidden"])
        vid, reason = app.parse_skips(sink)[0]
        self.assertEqual(vid, "abc12345678")
        self.assertIn("403", reason)

    def test_ytdlp_logger_fatal_aborts_playlist(self):
        from yt_dlp import YoutubeDL
        from yt_dlp.extractor.common import InfoExtractor
        from yt_dlp.utils import ExtractorError

        class BoomIE(InfoExtractor):
            _VALID_URL = r"boom:(?P<id>\w+)"

            def _real_extract(self, url):
                if self._match_id(url) == "fatal":
                    raise ExtractorError("Sign in to confirm you're not a bot", expected=True)
                raise ExtractorError("Video unavailable", expected=True)

        def run(urls):
            sink = []
            ie = BoomIE()
            with mock.patch.object(YoutubeDL, "get_info_extractor", lambda self, key: ie):
                with YoutubeDL({"quiet": True, "no_warnings": True, "ignoreerrors": True,
                                "logger": app._YtdlErrors(sink)}) as ydl:
                    ie.set_downloader(ydl)
                    try:
                        ydl.download(urls)
                        return None, sink
                    except Exception as e:
                        return e, sink

        # The real library re-raises our logger error through ignoreerrors,
        # so a bot check ends the playlist instead of grinding every song.
        err, sink = run(["boom:fatal", "boom:two", "boom:three"])
        self.assertIsInstance(err, app.PlaylistAuthError)
        self.assertEqual(len(sink), 1)

        # Ordinary dead entries still skip and let the rest continue.
        err, sink = run(["boom:one", "boom:two", "boom:three"])
        self.assertIsNone(err)
        self.assertEqual(len(sink), 3)

    def test_skip_report_names_song_with_link(self):
        class TitledYDL(FakeYDL):
            files = ["m4a"]

            def extract_info(self, url, download=False):
                if url.startswith("ytsearch"):
                    return {"entries": []}
                return {"entries": [{"id": "rawsong0001", "title": "Lost Song",
                                     "uploader": "Artist", "duration": 200}]}

            def download(self, urls):
                if any("rawsong0001" in u for u in urls):
                    self.opts["logger"].error("ERROR: [youtube] rawsong0001: Video unavailable")
                    return
                super().download(urls)
                self.opts["logger"].error("ERROR: [youtube] rawsong0001: Video unavailable")

        with mock.patch.object(app, "YoutubeDL", TitledYDL):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio"}
            )
            data = r.get_data()
            self.assertEqual(r.status_code, 200)
            r.close()
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            report = zf.read("skipped songs.txt").decode("utf-8")
        self.assertIn("Lost Song — Unavailable — https://music.youtube.com/watch?v=rawsong0001", report)

    def test_playlist_retries_transient_skips(self):
        class FlakyYDL(FakeYDL):
            files = ["m4a"]
            calls = 0

            def download(self, urls):
                type(self).calls += 1
                super().download(urls)
                if type(self).calls == 1:
                    self.opts["logger"].error("ERROR: [youtube] rawsong0001: Video unavailable")

        with mock.patch.object(app, "YoutubeDL", FlakyYDL):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio"}
            )
            data = r.get_data()
            self.assertEqual(r.status_code, 200)
            # recovered on retry -> one song, no skip report, direct download
            self.assertIn('filename="Singer - x.m4a"', r.headers.get("Content-Disposition"))
            self.assertEqual(data, b"payload-m4a")
            r.close()
        retries = [o for o in LAST["passes"] if o.get("sleep_interval")]
        self.assertEqual(len(retries), 1)
        self.assertTrue(retries[0]["ignoreerrors"])
        self.assertEqual(retries[0]["max_sleep_interval"], 3)

    def test_playlist_falls_back_to_alternate_upload(self):
        class DeadThenAlt(FakeYDL):
            files = ["m4a"]

            def extract_info(self, url, download=False):
                if url.startswith("ytsearch"):
                    return {"entries": [
                        {"id": "bad111", "title": "Lost Song (Karaoke)", "uploader": "Sing King",
                         "duration": 200},
                        {"id": "alt999", "title": "Lost Song", "uploader": "Artist - Topic",
                         "duration": 201},
                    ]}
                return {"entries": [{"id": "rawsong0001", "title": "Lost Song",
                                     "uploader": "Artist", "duration": 200}]}

            def download(self, urls):
                if any("rawsong0001" in u for u in urls):
                    self.opts["logger"].error("ERROR: [youtube] rawsong0001: Video unavailable")
                    return
                super().download(urls)
                if not any("alt999" in u for u in urls):
                    self.opts["logger"].error("ERROR: [youtube] rawsong0001: Video unavailable")

        with mock.patch.object(app, "YoutubeDL", DeadThenAlt):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio"}
            )
            data = r.get_data()
            self.assertEqual(r.status_code, 200)
            r.close()
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            self.assertIn("Singer - x.m4a", zf.namelist())
            report = zf.read("skipped songs.txt").decode("utf-8")
        self.assertIn("Downloaded 1 of 1 songs; skipped 0", report)
        self.assertIn("Replaced with an alternate upload", report)
        self.assertIn("Lost Song — Artist - Topic", report)

    def test_playlist_zip_is_named_after_the_playlist(self):
        class TwoFilesYDL(FakeYDL):
            files = ["m4a", "webp"]

            def extract_info(self, url, download=False):
                return {"title": "comfy", "entries": [{"id": "abc123", "title": "x"}]}

        with mock.patch.object(app, "YoutubeDL", TwoFilesYDL):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio"}
            )
            data = r.get_data()
            self.assertEqual(r.status_code, 200)
            self.assertIn('filename=comfy.zip', r.headers.get("Content-Disposition"))
            r.close()
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            self.assertEqual(sorted(zf.namelist()), ["Singer - x.m4a", "Singer - x.webp"])

    def test_pick_alternate_prefers_official_upload(self):
        entries = [
            {"id": "live", "title": "Song (Live at Wembley)", "uploader": "Artist", "duration": 300},
            {"id": "cover", "title": "Song (Cover)", "uploader": "Fan", "duration": 300},
            {"id": "short", "title": "Song", "uploader": "Fan", "duration": 45},
            {"id": "far", "title": "Song", "uploader": "Fan", "duration": 500},
            {"id": "ok", "title": "Song (Official Audio)", "uploader": "Artist - Topic", "duration": 301},
        ]
        self.assertEqual(app.pick_alternate(entries, "Song", "Artist", 300)["id"], "ok")
        self.assertIsNone(app.pick_alternate(entries, "Another Song", "Artist", 300))
        self.assertIsNone(app.pick_alternate([], "Song", "Artist", 300))

    def test_ext_check_playlist_uses_flat_listing(self):
        class EntriesYDL(FakeYDL):
            info = {"entries": [{"id": "abc123", "title": "One"}]}

        with mock.patch.object(app, "YoutubeDL", EntriesYDL):
            r = self.client.post(
                "/ext/check", json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio"}
            )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(LAST["ydl"].opts.get("extract_flat"), "in_playlist")

        class EmptyYDL(FakeYDL):
            info = {"entries": []}

        with mock.patch.object(app, "YoutubeDL", EmptyYDL):
            r = self.client.post(
                "/ext/check", json={"url": "https://music.youtube.com/playlist?list=PLabc", "mode": "audio"}
            )
        self.assertEqual(r.status_code, 404)

    def test_ext_check_playlist_failure_names_the_playlist(self):
        class PrivateYDL(FakeYDL):
            def extract_info(self, url, download=False):
                raise Exception("This playlist is private, please login")

        with mock.patch.object(app, "YoutubeDL", PrivateYDL):
            r = self.client.post(
                "/ext/check", json={"url": "https://www.youtube.com/playlist?list=LL", "mode": "audio"}
            )
        self.assertEqual(r.status_code, 400)
        self.assertEqual(
            r.get_json()["error"],
            "That playlist is private — sign in to the account that can open it, or import cookies.txt",
        )

    def test_progress_hook_tracks_playlist_position(self):
        job = app.job_new("https://music.youtube.com/playlist?list=PLabc", "audio", "web")
        hook = app._job_progress(job)
        hook({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100,
              "speed": 2048, "eta": 12,
              "info_dict": {"title": "Track", "playlist_title": "List",
                            "playlist_index": 2, "n_entries": 4}})
        item = app.jobs_public()[0]
        self.assertEqual(item["status"], "running")
        self.assertEqual(item["title"], "List")
        self.assertEqual(item["item"], "Track")
        self.assertEqual(item["entries_total"], 4)
        self.assertEqual(item["entries_done"], 1)
        self.assertAlmostEqual(item["progress"], (1 + 0.5) / 4)
        hook({"status": "finished", "info_dict": {"title": "Track", "playlist_title": "List",
                                                  "playlist_index": 2, "n_entries": 4}})
        self.assertEqual(app.jobs_public()[0]["progress"], 0.5)

    def test_jobs_endpoint_reports_finished_download(self):
        FakeYDL.files = ["m4a"]
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/watch?v=abc", "mode": "audio"}
            )
            r.get_data()
            r.close()
        jobs = self.client.get("/jobs").get_json()["jobs"]
        self.assertEqual(len(jobs), 1)
        job = jobs[0]
        self.assertEqual(job["status"], "done")
        self.assertEqual(job["progress"], 1.0)
        self.assertEqual(job["source"], "web")
        self.assertEqual(job["mode"], "audio")
        self.assertEqual(job["file"], "Singer - x.m4a")

    def test_jobs_endpoint_reports_failure(self):
        with mock.patch.object(app, "YoutubeDL", FailYDL):
            r = self.client.post("/download", json={"url": "https://x.com/a", "mode": "video"})
            self.assertEqual(r.status_code, 400)
        job = self.client.get("/jobs").get_json()["jobs"][0]
        self.assertEqual(job["status"], "error")
        self.assertTrue(job["error"])
        self.assertEqual(job["note"], "")

    def test_jobs_busy_keeps_server_alive(self):
        self.assertFalse(app.jobs_busy())
        job = app.job_new("https://x.com/a", "video", "ext")
        self.assertTrue(app.jobs_busy())
        app.job_done(job)
        self.assertFalse(app.jobs_busy())
        stale = app.job_new("https://x.com/b", "video", "ext")
        with app.JOBS_LOCK:
            stale["started"] = time.time() - app.JOB_QUEUE_TTL - 1
        self.assertFalse(app.jobs_busy())
        self.assertIn("error", {j["status"] for j in app.jobs_public()})

    def test_stalled_job_is_marked_error(self):
        job = app.job_new("https://x.com/a", "video", "ext")
        with app.JOBS_LOCK:
            job.update(status="running", note="Downloading…",
                       updated=time.time() - app.JOB_STALL - 5)
        self.assertFalse(app.jobs_busy())
        listed = self.client.get("/jobs").get_json()["jobs"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["status"], "error")
        self.assertIn("stalled", listed[0]["error"])
        self.assertEqual(listed[0]["note"], "")

    def test_stalled_job_queues_hard_cancel(self):
        job = app.job_new("https://x.com/a", "video", "ext")
        with app.JOBS_LOCK:
            job.update(status="running", updated=time.time() - app.JOB_STALL - 5)
        self.assertFalse(app.jobs_busy())
        with mock.patch.object(app, "_kill_worker") as kill:
            app.drain_kills()
        kill.assert_called_once_with(job["id"])

    def test_cancel_endpoint_stops_running_job(self):
        job = app.job_new("https://youtu.be/abcdefghijk", "video", "web")
        app.job_set(job, status="running")
        r = self.client.post("/cancel", json={"id": job["id"]})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(job["cancel"])
        self.assertEqual(job["note"], "Cancelling…")
        self.assertIn(job["id"], app.KILL_QUEUE)

    def test_cancel_queued_job_marks_it_cancelled(self):
        job = app.job_new("https://youtu.be/abcdefghijk", "video", "ext")
        r = self.client.post("/cancel", json={"id": job["id"]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(job["status"], "cancelled")

    def test_cancel_rejects_unknown_and_finished_jobs(self):
        self.assertEqual(self.client.post("/cancel", json={"id": "nope"}).status_code, 404)
        job = app.job_new("https://youtu.be/abcdefghijk", "video", "web")
        app.job_done(job, "x.mp4")
        self.assertEqual(self.client.post("/cancel", json={"id": job["id"]}).status_code, 409)

    def test_cancelled_job_never_starts_download(self):
        class BoomYDL(FakeYDL):
            def download(self, urls):
                raise AssertionError("download must not start")

        job = app.job_new("https://youtu.be/abcdefghijk", "video", "web")
        app.job_set(job, cancel=True)
        with mock.patch.object(app, "YoutubeDL", BoomYDL):
            with app.app.test_request_context():
                r = app.download_response(
                    "https://youtu.be/abcdefghijk", "", "video",
                    {"cover": False, "subs": False, "text": False}, "", job=job)
        _body, status = r
        self.assertEqual(status, 409)
        self.assertEqual(job["status"], "cancelled")
        self.assertEqual(app.WORKERS, {})

    def test_cancel_during_playlist_probe_returns_409(self):
        job = app.job_new("https://music.youtube.com/playlist?list=PLabc", "audio", "web")

        class ProbeCancelYDL(FakeYDL):
            def extract_info(self, url, download=False):
                app.job_set(job, cancel=True)
                self.opts["match_filter"]({"id": "x"})

        with mock.patch.object(app, "YoutubeDL", ProbeCancelYDL):
            with app.app.test_request_context():
                r = app.download_response(
                    "https://music.youtube.com/playlist?list=PLabc", "", "audio",
                    {"cover": False, "subs": False, "text": False}, "", job=job)
        _body, status = r
        self.assertEqual(status, 409)
        self.assertEqual(job["status"], "cancelled")

    def test_cancel_mid_download_returns_409(self):
        job = app.job_new("https://youtu.be/abcdefghijk", "video", "web")

        class CancelMidYDL(FakeYDL):
            def download(self, urls):
                hook = self.opts["progress_hooks"][0]
                hook({"status": "downloading", "info_dict": {"title": "x"}})
                app.job_set(job, cancel=True)
                hook({"status": "downloading", "info_dict": {"title": "x"}})

        with mock.patch.object(app, "YoutubeDL", CancelMidYDL):
            with app.app.test_request_context():
                r = app.download_response(
                    "https://youtu.be/abcdefghijk", "", "video",
                    {"cover": False, "subs": False, "text": False}, "", job=job)
        _body, status = r
        self.assertEqual(status, 409)
        self.assertEqual(job["status"], "cancelled")
        self.assertEqual(app.WORKERS, {})

    def test_kill_worker_targets_only_its_temp_folder(self):
        with app.WORKERS_LOCK:
            app.WORKERS["job42"] = r"C:\Temp\aim_with_purpose_k1"
        run = mock.Mock()
        with mock.patch.object(app.subprocess, "run", run):
            app._kill_worker("job42")
        env = run.call_args[1]["env"]
        self.assertEqual(env["AWP_MARK"], r"C:\Temp\aim_with_purpose_k1")
        self.assertEqual(env["AWP_APP_PID"], str(os.getpid()))
        self.assertEqual(run.call_args[1]["timeout"], 15)
        run.reset_mock()
        with mock.patch.object(app.subprocess, "run", run):
            app._kill_worker("unknown")
        run.assert_not_called()

    def test_download_registers_and_retires_worker(self):
        seen = {}

        class PeekYDL(FakeYDL):
            def download(self, urls):
                with app.WORKERS_LOCK:
                    seen["keys"] = list(app.WORKERS)
                super().download(urls)

        with mock.patch.object(app, "YoutubeDL", PeekYDL):
            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/watch?v=abc", "mode": "audio"}
            )
            r.get_data()
            r.close()
        self.assertEqual(len(seen["keys"]), 1)
        with app.WORKERS_LOCK:
            self.assertEqual(app.WORKERS, {})

    def test_progress_hook_does_not_revive_failed_job(self):
        job = app.job_new("https://x.com/a", "video", "ext")
        app.job_fail(job, "Download stalled — no progress for 15 minutes")
        app._job_progress(job)({
            "status": "downloading", "downloaded_bytes": 1, "total_bytes": 2,
            "info_dict": {"title": "x"},
        })
        app._job_pp(job)({"status": "started", "postprocessor": "FFmpegExtractAudio"})
        self.assertEqual(job["status"], "error")

    def test_song_names_strip_topic_suffix(self):
        tmp = tempfile.mkdtemp()
        try:
            for name in ("Singer - Topic - Song.m4a", "Plain.mp4", "Band - Track.m4a"):
                with open(os.path.join(tmp, name), "wb") as fh:
                    fh.write(b"x")
            app.tidy_song_names(tmp)
            self.assertEqual(sorted(os.listdir(tmp)), ["Band - Track.m4a", "Plain.mp4", "Singer - Song.m4a"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_image_mode_downloads_pictures(self):
        class PhotoYDL(FakeYDL):
            files = ["jpg"]
            info = {"formats": [{"ext": "jpg", "vcodec": "none", "acodec": "none"}]}

        with mock.patch.object(app, "YoutubeDL", PhotoYDL):
            r = self.client.post("/download", json={"url": "https://x.com/a", "mode": "image"})
            data = r.get_data()
            self.assertEqual(r.status_code, 200)
            self.assertIn("abc123.jpg", r.headers.get("Content-Disposition"))
            self.assertEqual(data, b"payload-jpg")
            r.close()
        opts = LAST["ydl"].opts
        self.assertEqual(opts["format"], app.IMAGE_FORMAT)
        self.assertTrue(opts.get("ignoreerrors"))

    def test_image_mode_falls_back_to_cover(self):
        class VideoYDL(FakeYDL):
            info = {
                "thumbnail": "https://8.8.8.8/cover.jpg",
                "formats": [{"ext": "mp4", "vcodec": "avc1", "acodec": "mp4a"}],
            }

        with mock.patch.object(app, "YoutubeDL", VideoYDL), \
                mock.patch.object(app.urllib.request, "urlopen",
                                  return_value=FakeResponse("https://8.8.8.8/cover.jpg")), \
                mock.patch.object(app, "is_public_host", lambda h: True):
            r = self.client.post("/download", json={"url": "https://x.com/a", "mode": "image"})
            data = r.get_data()
            self.assertEqual(r.status_code, 200)
            self.assertIn("x.jpg", r.headers.get("Content-Disposition"))
            self.assertEqual(data, b"img")
            r.close()
        self.assertTrue(all("format" not in o for o in LAST["passes"]))  # extraction only

    def test_image_mode_without_pictures(self):
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post("/download", json={"url": "https://x.com/a", "mode": "image"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], "No pictures on this page")

    def test_everything_downloads_media_and_audio(self):
        class MixedYDL(FakeYDL):
            info = {
                "thumbnail": "https://8.8.8.8/cover.jpg",
                "formats": [
                    {"ext": "mp4", "vcodec": "avc1", "acodec": "none"},
                    {"ext": "m4a", "vcodec": "none", "acodec": "mp4a"},
                ],
            }

        with mock.patch.object(app, "YoutubeDL", MixedYDL):
            r = self.client.post("/download", json={"url": "https://x.com/a", "mode": "everything"})
            r.get_data()
            self.assertEqual(r.status_code, 200)
            r.close()
        runs = [o for o in LAST["passes"] if "format" in o]
        self.assertEqual(len(runs), 2)
        first, second = runs
        self.assertEqual(first["format"], app.EVERY_FORMAT)
        self.assertTrue(first.get("writethumbnail"))
        self.assertEqual(first["merge_output_format"], "mp4")
        self.assertTrue(first.get("ignoreerrors"))
        self.assertEqual(second["format"], app.AUDIO_FORMAT)
        self.assertTrue(second.get("ignoreerrors"))

    def test_everything_on_photo_post_skips_audio_pass(self):
        class PhotoYDL(FakeYDL):
            files = ["jpg"]
            info = {"formats": [{"ext": "jpg", "vcodec": "none", "acodec": "none"}]}

        with mock.patch.object(app, "YoutubeDL", PhotoYDL):
            r = self.client.post("/download", json={"url": "https://x.com/a", "mode": "everything"})
            self.assertEqual(r.status_code, 200)
            self.assertIn("abc123.jpg", r.headers.get("Content-Disposition"))
            r.get_data()
            r.close()
        runs = [o for o in LAST["passes"] if "format" in o]
        self.assertEqual(len(runs), 1)
        self.assertNotIn("writethumbnail", runs[0])

    def test_ext_check_mode_feasibility(self):
        class VideoYDL(FakeYDL):
            info = {
                "thumbnail": "https://8.8.8.8/cover.jpg",
                "formats": [{"ext": "mp4", "vcodec": "avc1", "acodec": "mp4a"}],
            }

        with mock.patch.object(app, "YoutubeDL", VideoYDL):
            r = self.client.post("/ext/check", json={"url": "https://x.com/a", "mode": "image"})
        self.assertEqual(r.status_code, 200)  # the cover stands in for pictures
        self.assertNotIn("extract_flat", LAST["ydl"].opts)

        class PhotoYDL(FakeYDL):
            info = {"formats": [{"ext": "jpg", "vcodec": "none", "acodec": "none"}]}

        with mock.patch.object(app, "YoutubeDL", PhotoYDL):
            r = self.client.post("/ext/check", json={"url": "https://x.com/a", "mode": "audio"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], "No audio on this page")

    def test_instagram_profile_parsing(self):
        cases = {
            "https://www.instagram.com/nasa/": "nasa",
            "https://instagram.com/nasa": "nasa",
            "https://www.instagram.com/nasa/?hl=en": "nasa",
            "https://www.instagram.com/p/CxPTtJCPir6/": None,
            "https://www.instagram.com/reel/ABC123/": None,
            "https://www.instagram.com/stories/nasa/123456/": None,
            "https://www.instagram.com/explore/tags/nasa/": None,
            "https://example.com/nasa/": None,
        }
        for url, want in cases.items():
            with self.subTest(url=url):
                self.assertEqual(app.instagram_username(url), want)

    def test_instagram_profile_picture(self):
        api = json.dumps(
            {"data": {"user": {"profile_pic_url_hd": "https://scontent.cdninstagram.com/pic.jpg"}}}
        ).encode()
        pic = b"\xff\xd8jpegdata"
        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append(req)
            if "web_profile_info" in req.full_url:
                return FakeResponse(req.full_url, "application/json", api)
            return FakeResponse(req.full_url, "image/jpeg", pic)

        with mock.patch.object(app.urllib.request, "urlopen", fake_urlopen), \
                mock.patch.object(app, "is_public_host", lambda h: True):
            r = self.client.post(
                "/ext/check",
                json={"url": "https://www.instagram.com/nasa/", "cookies": "Cookie: sessionid=abc; csrftoken=def"},
            )
            self.assertEqual(r.status_code, 200)

            r = self.client.post("/download", json={"url": "https://www.instagram.com/nasa/"})
            body = r.get_data()
            self.assertEqual(r.status_code, 200)
            self.assertIn("nasa.jpg", r.headers.get("Content-Disposition"))
            self.assertEqual(body, pic)
            r.close()

            info = self.client.post("/info", json={"url": "https://www.instagram.com/nasa/"})
            data = info.get_json()

        self.assertEqual(data["uploader"], "@nasa")
        self.assertIsNone(data["duration"])
        self.assertTrue(data["thumb"].startswith("data:image/jpeg;base64,"))
        api_calls = [c for c in calls if "web_profile_info" in c.full_url]
        self.assertEqual(len(api_calls), 3)
        self.assertEqual(api_calls[0].get_header("Cookie"), "sessionid=abc; csrftoken=def")

    def test_instagram_profile_errors(self):
        def rate_limited(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {}, None)

        with mock.patch.object(app.urllib.request, "urlopen", rate_limited):
            r = self.client.post("/ext/check", json={"url": "https://www.instagram.com/nasa/"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("rate-limiting", r.get_json()["error"])

        def login_wall(req, timeout=None):
            return FakeResponse(req.full_url, "text/html", b"<html>login</html>")

        with mock.patch.object(app.urllib.request, "urlopen", login_wall):
            r = self.client.post("/download", json={"url": "https://www.instagram.com/nasa/"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(
            r.get_json()["error"],
            "Instagram needs a login. Import cookies.txt or reuse a browser login",
        )

    def test_friendly_causes(self):
        self.assertEqual(app.friendly(Exception("This video is DRM protected")), "That video is DRM-protected")
        self.assertEqual(
            app.friendly(Exception("This video is DRM protected"), "song"),
            "That song is DRM-protected on YouTube Music. Try its regular YouTube video instead",
        )
        self.assertEqual(
            app.friendly(Exception("The uploader has not made this video available in your country"), "song"),
            "That song isn't available in your country",
        )
        self.assertEqual(
            app.friendly(
                Exception(
                    "This content isn't available, try again later. The current session has been rate-limited by YouTube"
                )
            ),
            "YouTube is rate-limiting this browser login. Try again later, or sign out of YouTube in Edge",
        )
        self.assertEqual(
            app.friendly(Exception("Requested format is not available. Use --list-formats"), "song", "audio"),
            "That song has no separate audio track",
        )
        self.assertEqual(
            app.friendly(Exception("Requested format is not available"), mode="image"),
            "No pictures on this page",
        )
        self.assertEqual(
            app.friendly(Exception("Requested format is not available")),
            "That video has no downloadable video",
        )
        self.assertEqual(app.friendly(Exception("boom"), "song"), "Couldn't get that song")

    def test_youtube_cookie_failure_retries_anonymously(self):
        FakeYDL.files = ["mp4"]
        cookies = "Cookie: SID=abc; SAPISID=xyz; HSID=def"
        with mock.patch.object(app, "YoutubeDL", CookieFailYDL):
            r = self.client.post(
                "/ext/check", json={"url": "https://music.youtube.com/watch?v=abc", "cookies": cookies}
            )
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_json(), {"ok": True})
            self.assertIsNone(LAST["ydl"].opts.get("cookiefile"))

            r = self.client.post(
                "/download", json={"url": "https://music.youtube.com/watch?v=abc", "cookies": cookies}
            )
            data = r.get_data()
            self.assertEqual(r.status_code, 200)
            r.close()
            self.assertIsNone(LAST["ydl"].opts.get("cookiefile"))
            self.assertEqual(data, b"payload-mp4")

            r = self.client.post(
                "/info", json={"url": "https://music.youtube.com/watch?v=abc", "cookies": cookies}
            )
            self.assertEqual(r.status_code, 200)
            self.assertIsNone(LAST["ydl"].opts.get("cookiefile"))

    def test_page_lifecycle(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertNotIn("__AWP_TOKEN__", html)
        self.assertIn(app.PAGE_TOKEN, html)

        self.assertEqual(
            self.client.post("/alive", data="{}", content_type="text/plain").status_code, 415
        )
        self.assertEqual(
            self.client.post("/alive", json={"token": "nope", "tab": "x"}).status_code, 403
        )
        r = self.client.post("/alive", json={"token": app.PAGE_TOKEN, "tab": "t1"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("t1", app.TABS)

        r = self.client.post("/leave", json={"token": app.PAGE_TOKEN, "tab": "t1"})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("t1", app.TABS)
        self.assertIsNotNone(app.STOP_AT)

    def test_favicon(self):
        r = self.client.get("/favicon.svg")
        self.assertEqual(r.status_code, 200)
        self.assertIn("image/svg+xml", r.headers["Content-Type"])
        self.assertIn(b"<svg", r.data)

    def test_thumbnail_redirect_validation(self):
        cases = [
            ("https://1.1.1.1/t.jpg", "image/jpeg", True),
            ("http://1.1.1.1/t.jpg", "image/jpeg", False),
            ("https://127.0.0.1/t.jpg", "image/jpeg", False),
            ("https://1.1.1.1/t.jpg", "text/html", False),
        ]
        for final, ctype, ok in cases:
            with self.subTest(final=final, ctype=ctype):
                with mock.patch("urllib.request.urlopen", return_value=FakeResponse(final, ctype)):
                    out = app.fetch_thumb("https://8.8.8.8/t.jpg")
                self.assertEqual(out is not None, ok)
        self.assertIsNone(app.fetch_thumb("http://8.8.8.8/t.jpg"))

    def test_edge_start_validation(self):
        with mock.patch.object(app, "edge_exe", return_value=None):
            r = self.client.post("/edge/start", json={})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Edge was not found", r.get_json()["error"])

        with mock.patch.object(app, "websocket", None):
            r = self.client.post("/edge/start", json={})
        self.assertEqual(r.status_code, 400)
        self.assertIn("websocket-client", r.get_json()["error"])

        with mock.patch.object(app, "websocket", object()), \
                mock.patch.object(app, "edge_exe", return_value="msedge"), \
                mock.patch.object(app, "edge_worker"):
            r = self.client.post("/edge/start", json={"url": "https://example.com/x"})
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json()["error"], "Link not supported")

        r = self.client.post("/edge/start", data="{}", content_type="text/plain")
        self.assertEqual(r.status_code, 415)

    def test_health_identifies_app(self):
        r = self.client.get("/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json(), {"app": "aim-with-purpose"})

    @unittest.skipUnless(os.name == "nt", "Windows named mutex")
    def test_single_instance_mutex(self):
        self.assertTrue(app.single_instance())
        self.assertFalse(app.single_instance())

    def test_native_host_starts_app_when_stopped(self):
        with mock.patch.object(app, "_native_read", return_value={"type": "start"}), \
                mock.patch.object(app, "_native_write") as write, \
                mock.patch.object(app, "already_running", return_value=False), \
                mock.patch.object(app, "_claim_launch", return_value=True), \
                mock.patch.object(app, "launch_app") as launch:
            app.native_host("http://127.0.0.1:5000")
        launch.assert_called_once_with()
        write.assert_called_once_with({"ok": True, "running": False})

    def test_native_host_waits_when_a_launch_is_in_flight(self):
        with mock.patch.object(app, "_native_read", return_value={"type": "start"}), \
                mock.patch.object(app, "_native_write"), \
                mock.patch.object(app, "already_running", return_value=False), \
                mock.patch.object(app, "_claim_launch", return_value=False), \
                mock.patch.object(app, "launch_app") as launch:
            app.native_host("http://127.0.0.1:5000")
        launch.assert_not_called()

    def test_native_host_skips_launch_when_running(self):
        with mock.patch.object(app, "_native_read", return_value={"type": "start"}), \
                mock.patch.object(app, "_native_write") as write, \
                mock.patch.object(app, "already_running", return_value=True), \
                mock.patch.object(app, "launch_app") as launch:
            app.native_host("http://127.0.0.1:5000")
        launch.assert_not_called()
        write.assert_called_once_with({"ok": True, "running": True})

    def test_edge_status_consumes_cookies(self):
        app.EDGE_STATE.update(phase="ready", cookies="# Netscape HTTP Cookie File\n", error=None)
        self.addCleanup(app.EDGE_STATE.update, phase="idle", cookies=None, error=None)
        self.assertEqual(
            self.client.get("/edge/status").get_json()["cookies"],
            "# Netscape HTTP Cookie File\n",
        )
        self.assertIsNone(self.client.get("/edge/status").get_json()["cookies"])

    def test_cdp_to_netscape(self):
        cookies = [
            {"name": "sessionid", "value": "abc", "domain": ".instagram.com",
             "path": "/", "secure": True, "expires": 1893456000},
            {"name": "datr", "value": "x", "domain": "instagram.com",
             "path": "/", "secure": False, "expires": -1},
            {"name": "", "value": "y", "domain": ".instagram.com"},
            {"name": "bad", "value": "a\tb", "domain": ".instagram.com",
             "path": "/", "secure": False, "expires": 0},
        ]
        text = app.cdp_to_netscape(cookies)
        self.assertTrue(text.startswith("# Netscape HTTP Cookie File\n"))
        self.assertIn(".instagram.com\tTRUE\t/\tTRUE\t1893456000\tsessionid\tabc", text)
        self.assertIn("instagram.com\tFALSE\t/\tFALSE\t2147483647\tdatr\tx", text)
        self.assertIn("\tbad\tab", text)
        self.assertNotIn("\n\t", text)

    def test_document_urls_and_modes(self):
        self.assertTrue(app.is_doc_url("https://example.org/a/report.pdf"))
        self.assertTrue(app.is_doc_url("https://example.org/SHEET.XLSX?x=1"))
        self.assertFalse(app.is_doc_url("https://example.org/article"))
        self.assertTrue(app.is_scribd("https://www.scribd.com/document/1/x"))
        self.assertIn("files", app.MODES)

        pdf = b"%PDF-1.4 report"
        mapping = {"https://example.org/report.pdf": DocResponse(
            "https://example.org/report.pdf", "application/pdf", pdf,
            cd='attachment; filename="Annual Report.pdf"')}
        with doc_mocks(mapping):
            r = self.client.post("/download", json={
                "url": "https://example.org/report.pdf", "mode": "files"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_data()[:4], b"%PDF")
            self.assertIn("Annual Report.pdf", r.headers["Content-Disposition"])

    def test_direct_media_urls(self):
        jpg = "https://cdn.example.org/photo.jpg"
        mp4 = "https://cdn.example.org/clip.mp4"
        mp3 = "https://cdn.example.org/song.mp3"
        self.assertTrue(app.is_media_url(jpg))
        self.assertTrue(app.is_media_url(mp4 + "?x=1"))
        self.assertTrue(app.is_media_url(mp3))
        self.assertFalse(app.is_media_url("https://example.org/page"))

        mapping = {
            jpg: DocResponse(jpg, "image/jpeg", jpeg_bytes(),
                             cd='attachment; filename="holiday photo.jpg"'),
            mp4: DocResponse(mp4, "video/mp4", b"\x00\x00\x00\x18ftypmp42"),
            mp3: DocResponse(mp3, "audio/mpeg", b"ID3song"),
        }
        with doc_mocks(mapping):
            r = self.client.post("/ext/check", json={"url": jpg, "mode": "image"})
            self.assertEqual(r.status_code, 200)

            r = self.client.post("/download", json={"url": jpg, "mode": "image"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_data()[:2], b"\xff\xd8")
            self.assertIn("holiday photo.jpg", r.headers["Content-Disposition"])

            r = self.client.post("/download", json={"url": mp4, "mode": "video"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_data(), b"\x00\x00\x00\x18ftypmp42")

            r = self.client.post("/download", json={"url": mp3, "mode": "audio"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_data(), b"ID3song")

    def test_direct_media_url_that_is_a_page(self):
        url = "https://cdn.example.org/fake.jpg"
        mapping = {url: DocResponse(url, "text/html", b"<html>nope</html>")}
        with doc_mocks(mapping):
            r = self.client.post("/ext/check", json={"url": url, "mode": "image"})
            self.assertEqual(r.status_code, 400)
            self.assertEqual(r.get_json()["error"], "That link isn't a media file")
            r = self.client.post("/download", json={"url": url, "mode": "image"})
            self.assertEqual(r.status_code, 400)

    def test_page_scan_downloads_linked_documents(self):
        page = ("<html><body><a href='/files/one.pdf'>one</a>"
                "<a href='https://files.example.org/two.docx'>two</a>"
                "<a href='/about'>about</a></body></html>")
        mapping = {
            "https://journal.example.org/article": DocResponse(
                "https://journal.example.org/article", "text/html", page.encode()),
            "https://journal.example.org/files/one.pdf": DocResponse(
                "https://journal.example.org/files/one.pdf", "application/pdf", b"%PDF-one"),
            "https://files.example.org/two.docx": DocResponse(
                "https://files.example.org/two.docx",
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                b"docx"),
        }
        with doc_mocks(mapping):
            r = self.client.post("/download", json={
                "url": "https://journal.example.org/article", "mode": "files"})
            self.assertEqual(r.status_code, 200)
            data = r.get_data()
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            self.assertEqual(sorted(zf.namelist()), ["one.pdf", "two.docx"])

    def test_page_scan_without_documents(self):
        page = b"<html><a href='/about'>about</a></html>"
        mapping = {"https://journal.example.org/x": DocResponse(
            "https://journal.example.org/x", "text/html", page)}
        with doc_mocks(mapping):
            r = self.client.post("/download", json={
                "url": "https://journal.example.org/x", "mode": "files"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], "No documents on this page")

    def test_citation_pdf_and_arxiv_links(self):
        page = ('<html><head><meta name="citation_pdf_url" content="/pdf/2401.00001">'
                "</head></html>")
        mapping = {
            "https://arxiv.org/abs/2401.00001": DocResponse(
                "https://arxiv.org/abs/2401.00001", "text/html", page.encode()),
            "https://arxiv.org/pdf/2401.00001": DocResponse(
                "https://arxiv.org/pdf/2401.00001", "application/pdf", b"%PDF-arxiv"),
        }
        with doc_mocks(mapping):
            r = self.client.post("/download", json={
                "url": "https://arxiv.org/abs/2401.00001", "mode": "files"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.get_data(), b"%PDF-arxiv")

    def test_scribd_embed_assembles_pdf(self):
        strip = jpeg_bytes(120, 60)
        page1 = ('<div class=text_layer>' + SCRIBD_SPANS + "</div>"
                 '<div class=image_layer><img class="absimg" '
                 'style="left:100px;top:500px;width:400px;height:200px;clip:rect(1px 2px 3px 1px)" '
                 'orig="http://html.scribd.com/abc/images/1-deadbeef.jpg"/></div>')
        page2 = SCRIBD_SPANS + ('<script>docManager.addPage({contentUrl: '
                                '"https://html.scribdassets.com/abc/pages/2-cafebabe.jsonp"});</script>')
        page2_jsonp = ('window.page2_callback(["<div class=\\"newpage\\" id=\\"page2\\">'
                       + SCRIBD_SPANS.replace('"', '\\"') + '</div>"]);')
        embed = "https://www.scribd.com/embeds/123/content?start_page=1&view_mode=scroll&access_key=key-abc"
        mapping = {
            embed: DocResponse(embed, "text/html", scribd_body({1: page1, 2: page2}).encode()),
            "https://html.scribdassets.com/abc/images/1-deadbeef.jpg": DocResponse(
                "https://html.scribdassets.com/abc/images/1-deadbeef.jpg", "image/jpeg", strip),
            "https://html.scribdassets.com/abc/pages/2-cafebabe.jsonp": DocResponse(
                "https://html.scribdassets.com/abc/pages/2-cafebabe.jsonp",
                "text/javascript", page2_jsonp.encode()),
        }
        with doc_mocks(mapping):
            r = self.client.post("/download", json={"url": embed, "mode": "files"})
            self.assertEqual(r.status_code, 200)
            data = r.get_data()
        self.assertTrue(data.startswith(b"%PDF-1.4"))
        self.assertIn(b"/Count 2", data)
        self.assertEqual(data.count(b"/Type /Page "), 2)
        self.assertIn("Test Doc.pdf", r.headers["Content-Disposition"])

    def test_scribd_text_only_document(self):
        embed = ("https://www.scribd.com/embeds/9/content?"
                 "start_page=1&view_mode=scroll&access_key=key-x")
        body = scribd_body({1: SCRIBD_SPANS})
        mapping = {embed: DocResponse(embed, "text/html", body.encode())}
        with doc_mocks(mapping):
            r = self.client.post("/download", json={"url": embed, "mode": "files"})
            self.assertEqual(r.status_code, 200)
            data = r.get_data()
        self.assertIn(b"/Count 1", data)

    def test_scribd_without_pages_explains_embed_url(self):
        embed = "https://www.scribd.com/document/5/some-doc"
        mapping = {embed: DocResponse(embed, "text/html", b"<html>nothing</html>"),
                   "https://www.scribd.com/embeds/5/content?start_page=1&view_mode=scroll":
                       DocResponse("https://www.scribd.com/embeds/5/content",
                                   "text/html", b"<html>nothing</html>")}
        with doc_mocks(mapping):
            r = self.client.post("/download", json={"url": embed, "mode": "files"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("Embed URL", r.get_json()["error"])

    def test_ext_check_files_mode(self):
        page = b"<html><a href='/paper.pdf'>paper</a></html>"
        mapping = {
            "https://journal.example.org/a": DocResponse(
                "https://journal.example.org/a", "text/html", page),
            "https://example.org/paper.pdf": DocResponse(
                "https://example.org/paper.pdf", "application/pdf", b"%PDF"),
        }
        with doc_mocks(mapping):
            r = self.client.post("/ext/check", json={
                "url": "https://journal.example.org/a", "mode": "files"})
            self.assertEqual(r.get_json(), {"ok": True})
            r = self.client.post("/ext/check", json={
                "url": "https://example.org/paper.pdf", "mode": "files"})
            self.assertEqual(r.get_json(), {"ok": True})

        empty = {"https://journal.example.org/b": DocResponse(
            "https://journal.example.org/b", "text/html", b"<html></html>")}
        with doc_mocks(empty):
            r = self.client.post("/ext/check", json={
                "url": "https://journal.example.org/b", "mode": "files"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], "No documents on this page")

    def test_everything_includes_documents(self):
        page = b"<html><a href='/brief.pdf'>brief</a></html>"
        mapping = {
            "https://journal.example.org/post": DocResponse(
                "https://journal.example.org/post", "text/html", page),
            "https://journal.example.org/brief.pdf": DocResponse(
                "https://journal.example.org/brief.pdf", "application/pdf", b"%PDF-brief"),
        }
        FakeYDL.files = ["mp4"]
        with mock.patch.object(app, "YoutubeDL", FakeYDL), doc_mocks(mapping):
            r = self.client.post("/download", json={
                "url": "https://journal.example.org/post", "mode": "everything"})
            self.assertEqual(r.status_code, 200)
            data = r.get_data()
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = sorted(zf.namelist())
        self.assertEqual(names, ["abc123.mp4", "brief.pdf"])

    LIST_HTML = (
        "<!doctype html><html><body><table><tbody id=tb></tbody></table><script>\n"
        "const ITEMS = " + json.dumps([
            {"dest": "D:\\Music\\lagu\\mp3\\21 Pilots - Heavydirtysoul.mp3",
             "ytm": "https://music.youtube.com/watch?v=lzXRdS9cynQ",
             "yt": "https://www.youtube.com/results?search_query=x"},
            {"dest": "D:\\Music\\lagu\\mp3\\21 Pilots - Heathens (DISTO Remix).mp3",
             "ytm": "", "yt": "https://www.youtube.com/results?search_query=y"},
            {"dest": "D:\\Music\\lagu\\mp3\\Artist - Two.mp3",
             "ytm": "https://music.youtube.com/watch?v=AAAAAAAAAAA"},
            {"dest": "D:\\Music\\lagu\\mp3\\Artist - Two (Alt).mp3",
             "ytm": "https://music.youtube.com/watch?v=AAAAAAAAAAA"},
        ]) + ";\n</script></body></html>"
    )

    def _make_list(self, html=None):
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base, True)
        work = os.path.join(base, "_work")
        incoming = os.path.join(base, "_incoming")
        os.makedirs(work)
        os.makedirs(incoming)
        path = os.path.join(work, "redownload.html")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(self.LIST_HTML if html is None else html)
        return base, path, incoming

    def _file_url(self, path):
        return "file:///" + path.replace("\\", "/")

    def _wait_job(self, job_id, timeout=8):
        end = time.time() + timeout
        while time.time() < end:
            with app.JOBS_LOCK:
                job = dict(app.JOBS[job_id])
            if job["status"] not in app.JOB_ACTIVE:
                return job
            time.sleep(0.05)
        self.fail(f"job {job_id} still {job['status']}")

    def test_local_list_rows_from_checklist_items(self):
        base, path, _incoming = self._make_list()
        self.assertEqual(app.list_path(self._file_url(path)), path)
        self.assertEqual(app.list_path(path), path)
        rows = app.list_rows(app.read_list_file(path))
        self.assertEqual([(r["url"], r["name"]) for r in rows], [
            ("https://music.youtube.com/watch?v=lzXRdS9cynQ", "21 Pilots - Heavydirtysoul"),
            ("https://music.youtube.com/watch?v=AAAAAAAAAAA", "Artist - Two"),
            ("https://music.youtube.com/watch?v=AAAAAAAAAAA", "Artist - Two (Alt)"),
        ])
        self.assertEqual(rows[0]["dest"], "D:\\Music\\lagu\\mp3\\21 Pilots - Heavydirtysoul.mp3")

    def test_local_list_rows_from_plain_anchors(self):
        html = ("<ul>"
                '<li><a href="https://music.youtube.com/watch?v=lzXRdS9cynQ">One</a></li>'
                '<li><a href="https://www.youtube.com/results?search_query=x">Search</a></li>'
                '<li><a href="https://example.com/not-supported">Nope</a></li>'
                '<li><a href="https://www.youtube.com/watch?v=BBBBBBBBBBB&amp;list=PL1">Two</a></li>'
                "</ul>")
        rows = app.list_rows(html)
        self.assertEqual([(r["url"], r["name"]) for r in rows], [
            ("https://music.youtube.com/watch?v=lzXRdS9cynQ", ""),
            ("https://www.youtube.com/watch?v=BBBBBBBBBBB&list=PL1", ""),
        ])

    def test_incoming_dir_rules(self):
        base, path, incoming = self._make_list()
        self.assertEqual(app.incoming_dir(path), incoming)
        other = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, other, True)
        with open(os.path.join(other, "list.html"), "w", encoding="utf-8") as fh:
            fh.write("<html></html>")
        self.assertEqual(app.incoming_dir(os.path.join(other, "list.html")),
                         os.path.join(other, "_incoming"))
        # A dest folder whose parent has _incoming wins over a brand-new folder.
        dest = os.path.join(base, "mp3", "x.mp3")
        self.assertEqual(app.incoming_dir(os.path.join(other, "list.html"), [dest]),
                         os.path.join(base, "_incoming"))
        self.assertEqual(app.incoming_dir(os.path.join(incoming, "list.html")), incoming)

    def test_local_list_download_writes_m4a_to_incoming(self):
        base, path, incoming = self._make_list()
        old = os.path.join(incoming, "Artist - Two (Alt).m4a")
        with open(old, "wb") as fh:
            fh.write(b"old")
        FakeYDL.files = ["m4a"]
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post("/download", json={
                "url": self._file_url(path), "mode": "video", "browser": "edge"})
            self.assertEqual(r.status_code, 200)
            data = r.get_json()
            self.assertTrue(data["ok"])
            self.assertEqual(data["total"], 2)
            self.assertEqual(data["already"], 1)
            self.assertEqual(data["folder"], incoming)
            job = self._wait_job(data["id"])
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["entries_total"], 2)
        self.assertEqual(job["entries_done"], 2)
        self.assertIn("2 saved into " + incoming, job["file"])
        self.assertEqual(job["skipped"], 0)
        with open(os.path.join(incoming, "21 Pilots - Heavydirtysoul.m4a"), "rb") as fh:
            self.assertEqual(fh.read(), b"payload-m4a")
        with open(os.path.join(incoming, "Artist - Two.m4a"), "rb") as fh:
            self.assertEqual(fh.read(), b"payload-m4a")
        with open(old, "rb") as fh:
            self.assertEqual(fh.read(), b"old")
        # The list is always audio, and YouTube rows ignore the forwarded session.
        first = LAST["passes"][0]
        self.assertEqual(first["format"], app.AUDIO_FORMAT)
        self.assertNotIn("cookiesfrombrowser", first)
        self.assertNotIn("cookiefile", first)

    def test_local_list_skips_bad_row_and_reports(self):
        html = ('<script>const ITEMS = ' + json.dumps([
            {"dest": "D:\\x\\good.mp3", "ytm": "https://music.youtube.com/watch?v=goodgoodgoo"},
            {"dest": "D:\\x\\bad.mp3", "ytm": "https://music.youtube.com/watch?v=badbadbadba"},
        ]) + ";</script>")
        base, path, incoming = self._make_list(html)
        FakeYDL.files = ["m4a"]
        with mock.patch.object(app, "YoutubeDL", HalfListYDL):
            data = self.client.post("/download", json={"url": path}).get_json()
            self.assertEqual(data["total"], 2)
            job = self._wait_job(data["id"])
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["skipped"], 1)
        self.assertIn("1 saved into", job["file"])
        self.assertIn("1 failed", job["file"])
        self.assertTrue(os.path.exists(os.path.join(incoming, "good.m4a")))
        self.assertFalse(os.path.exists(os.path.join(incoming, "bad.m4a")))

    def test_local_list_nothing_left_to_save(self):
        base, path, incoming = self._make_list()
        for name in ("21 Pilots - Heavydirtysoul", "Artist - Two", "Artist - Two (Alt)"):
            with open(os.path.join(incoming, name + ".m4a"), "wb") as fh:
                fh.write(b"here")
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post("/download", json={"url": path})
            self.assertEqual(r.status_code, 200)
            data = r.get_json()
            self.assertEqual(data["total"], 0)
            self.assertEqual(data["already"], 3)
            self.assertEqual(data["folder"], incoming)
            job = self._wait_job(data["id"])
        self.assertEqual(job["status"], "done")
        self.assertNotIn("passes", LAST)

    def test_ext_checklist_endpoint(self):
        base, path, incoming = self._make_list()
        FakeYDL.files = ["m4a"]
        items = [
            {"u": "https://music.youtube.com/watch?v=lzXRdS9cynQ",
             "d": "D:\\Music\\lagu\\mp3\\21 Pilots - Heavydirtysoul.mp3"},
            {"u": "https://www.youtube.com/results?search_query=x", "d": "D:\\x\\search.mp3"},
        ]
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            r = self.client.post("/ext/checklist", json={"url": self._file_url(path), "items": items})
            self.assertEqual(r.status_code, 200)
            data = r.get_json()
            self.assertEqual(data["total"], 1)
            self.assertEqual(data["folder"], incoming)
            job = self._wait_job(data["id"])
        self.assertEqual(job["status"], "done", job)
        self.assertEqual(job["source"], "ext")
        with open(os.path.join(incoming, "21 Pilots - Heavydirtysoul.m4a"), "rb") as fh:
            self.assertEqual(fh.read(), b"payload-m4a")

        r = self.client.post("/ext/checklist", json={"url": "https://example.com/x.html", "items": items})
        self.assertEqual(r.status_code, 400)
        self.assertIn("from disk", r.get_json()["error"])
        r = self.client.post("/ext/checklist", json={"url": path, "items": [items[1]]})
        self.assertEqual(r.status_code, 400)
        self.assertIn("No songs", r.get_json()["error"])
        r = self.client.post("/ext/checklist", json={"url": path, "items": "nope"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("No songs", r.get_json()["error"])

    def test_local_list_validation_and_info(self):
        base, path, _incoming = self._make_list()
        r = self.client.post("/download", json={"url": "file:///D:/nope/missing.html"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], "That file wasn't found")
        r = self.client.post("/download", json={"url": "D:\\nope\\missing.html"})
        self.assertEqual(r.get_json()["error"], "That file wasn't found")
        txt = os.path.join(base, "notes.txt")
        with open(txt, "w", encoding="utf-8") as fh:
            fh.write("x")
        r = self.client.post("/info", json={"url": txt})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], "That file isn't an HTML list")
        for url in (self._file_url(path), path):
            r = self.client.post("/info", json={"url": url})
            self.assertEqual(r.status_code, 200)
            d = r.get_json()
            self.assertEqual((d["site"], d["uploader"], d["count"]), ("Local list", "redownload.html", 3))
        empty = os.path.join(base, "_work", "empty.html")
        with open(empty, "w", encoding="utf-8") as fh:
            fh.write("<html><body>no links</body></html>")
        r = self.client.post("/download", json={"url": empty})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], "No links found in that list")

    def test_edge_cookie_filter_and_login_detection(self):
        cookies = [
            {"name": "sessionid", "value": "a", "domain": ".instagram.com"},
            {"name": "csrftoken", "value": "b", "domain": "instagram.com"},
            {"name": "other", "value": "c", "domain": ".tiktok.com"},
        ]
        picked = app._cookies_for(cookies, "instagram.com")
        self.assertEqual([c["name"] for c in picked], ["sessionid", "csrftoken"])
        self.assertTrue(app._has_login(picked))
        self.assertFalse(app._has_login(app._cookies_for(cookies, "tiktok.com")))


if __name__ == "__main__":
    unittest.main()
