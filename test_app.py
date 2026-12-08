"""Offline smoke tests for Aim with Purpose. Run: python -m unittest -v"""

import io
import json
import os
import unittest
import urllib.error
import zipfile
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
            path = self.opts["outtmpl"] % {"id": "abc123", "title": "x", "ext": ext}
            with open(path, "wb") as fh:
                fh.write(b"payload-" + ext.encode())


class FailYDL(FakeYDL):
    def download(self, urls):
        raise RuntimeError("boom")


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
        app.STOP_AT = None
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
        self.assertEqual(groups, {"Social": 11, "Video": 9, "Audio": 3, "More": 5})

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

    def test_extension_ticket_downloads_once(self):
        FakeYDL.files = ["mp4"]
        r = self.client.post("/ext/ticket", json={"url": "https://x.com/a"})
        self.assertEqual(r.status_code, 200)
        ticket = r.get_json()
        self.assertTrue(ticket["url"].endswith("/ext/file/" + ticket["token"]))
        self.assertEqual(len(app.EXT_JOBS), 1)

        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            f = self.client.get("/ext/file/" + ticket["token"])
            body = f.get_data()
            self.assertEqual(f.status_code, 200)
            self.assertIn("abc123.mp4", f.headers.get("Content-Disposition"))
            f.close()
        self.assertEqual(body, b"payload-mp4")
        self.assertEqual(app.EXT_BUSY, 0)
        self.assertFalse(os.path.exists(LAST["ydl"].tmp))

        # A browser retry re-serves the file instead of saving a 404 as a file.
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            f = self.client.get("/ext/file/" + ticket["token"])
            self.assertEqual(f.status_code, 200)
            f.get_data()
            f.close()
        self.assertEqual(app.EXT_BUSY, 0)

        app.EXT_JOBS[ticket["token"]]["at"] = 0
        app._ext_prune()
        self.assertEqual(self.client.get("/ext/file/" + ticket["token"]).status_code, 404)

    def test_extension_ticket_converts_cookies(self):
        r = self.client.post(
            "/ext/ticket",
            json={
                "url": "https://www.instagram.com/p/abc/",
                "cookies": "Cookie: sessionid=abc; csrftoken=def",
            },
        )
        self.assertEqual(r.status_code, 200)
        token = r.get_json()["token"]
        with mock.patch.object(app, "YoutubeDL", FakeYDL):
            f = self.client.get("/ext/file/" + token)
            f.get_data()
            f.close()
        self.assertIn(".instagram.com\tTRUE\t/\tTRUE\t2147483647\tsessionid\tabc", LAST["cookie_text"])

    def test_extension_ticket_validation_and_expiry(self):
        plain = self.client.post("/ext/ticket", data="{}", content_type="text/plain")
        self.assertEqual(plain.status_code, 415)

        r = self.client.post("/ext/ticket", json={"url": "https://example.com/x"})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.get_json()["error"], "Link not supported")
        self.assertEqual(self.client.get("/ext/file/missing").status_code, 404)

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
        self.assertTrue(opts["outtmpl"].endswith("%(title)s.%(ext)s"))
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
                mock.patch.object(app, "launch_app") as launch:
            app.native_host("http://127.0.0.1:5000")
        launch.assert_called_once_with()
        write.assert_called_once_with({"ok": True, "running": False})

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
