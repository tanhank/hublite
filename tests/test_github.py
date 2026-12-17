import json
import os
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
os.environ["HUBLITE_CONFIG_DIR"] = "/tmp/opencode/hublite-unit-cfg-gh"
os.environ["HUBLITE_TOKEN"] = "good-token"

from hublite import github  # noqa: E402
from hublite.github import ApiError, GitHub  # noqa: E402


class FakeState:
    def __init__(self):
        self.requests = []
        self.flaky_hits = 0


def make_server():
    state = FakeState()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, body=None, headers=None):
            data = b"" if body is None else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            state.requests.append(("GET", self.path, dict(self.headers)))
            path = self.path.split("?")[0]
            if path == "/user":
                if self.headers.get("Authorization") != "Bearer good-token":
                    return self._send(401, {"message": "Bad credentials"})
                return self._send(200, {"login": "tester", "name": "Test User", "avatar_url": "x", "html_url": "h", "public_repos": 2})
            if path == "/repos/acme/widget":
                etag = '"v1"'
                if self.headers.get("If-None-Match") == etag:
                    return self._send(304, None, {"ETag": etag})
                return self._send(200, {
                    "id": 1, "name": "widget", "full_name": "acme/widget",
                    "owner": {"login": "acme", "avatar_url": "a"},
                    "description": "d", "private": False, "default_branch": "main",
                }, {"ETag": etag})
            if path == "/repos/acme/widget/issues":
                return self._send(200, [
                    {"number": 1, "title": "Bug", "state": "open", "user": {"login": "u"}, "labels": [], "comments": 0},
                    {"number": 2, "title": "PR", "state": "open", "pull_request": {"url": "x"}, "user": {"login": "u"}},
                ])
            if path == "/repos/acme/widget/issues/1":
                return self._send(200, {"number": 1, "title": "Bug", "state": "open", "user": {"login": "u"}, "labels": [], "body": "hello"})
            if path == "/repos/acme/widget/issues/1/comments":
                return self._send(200, [{"id": 10, "user": {"login": "u"}, "body": "c", "created_at": "2024-01-01T00:00:00Z"}])
            if path == "/search/issues":
                from urllib.parse import unquote
                q = unquote(self.path)
                items = []
                if "review-requested" in q:
                    items = [{"number": 3, "title": "Review me", "state": "open", "repository_url": "https://api.github.com/repos/acme/widget", "user": {"login": "u"}, "pull_request": {"url": "x"}}]
                elif "author:" in q:
                    items = [{"number": 4, "title": "Mine", "state": "open", "repository_url": "https://api.github.com/repos/acme/widget", "user": {"login": "tester"}, "pull_request": {"url": "x"}}]
                else:
                    items = [{"number": 5, "title": "Assigned", "state": "open", "repository_url": "https://api.github.com/repos/acme/widget", "user": {"login": "u"}}]
                return self._send(200, {"items": items})
            if path == "/user/repos":
                return self._send(200, [{"id": 1, "name": "widget", "full_name": "acme/widget", "owner": {"login": "acme"}, "default_branch": "main"}])
            if path == "/flaky":
                state.flaky_hits += 1
                if state.flaky_hits == 1:
                    return self._send(500, {"message": "boom"})
                return self._send(200, {"ok": True})
            if path == "/ratelimit":
                return self._send(403, {"message": "API rate limit exceeded"}, {
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(int(time.time()) + 120),
                })
            if path == "/notfound":
                return self._send(404, {"message": "Not Found"})
            if path == "/invalid":
                return self._send(422, {"message": "Validation Failed", "errors": [{"message": "title is too long"}]})
            return self._send(404, {"message": "unknown path"})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length) or b"{}")
            state.requests.append(("POST", self.path, dict(self.headers)))
            if self.path == "/repos/acme/widget/issues":
                return self._send(201, {"number": 9, "title": body.get("title"), "state": "open", "body": body.get("body"), "user": {"login": "tester"}, "labels": []})
            return self._send(404, {"message": "not found"})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    return server, base, state


class GitHubTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server, cls.base, cls.state = make_server()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        github.clear_cache()
        self.state.requests.clear()
        self.state.flaky_hits = 0
        self.gh = GitHub(base_url=self.base)

    def test_auth_header_and_normalize(self):
        user = self.gh.user()
        self.assertEqual(user["login"], "tester")
        reqs = [r for r in self.state.requests if r[1] == "/user"]
        self.assertEqual(reqs[0][2].get("Authorization"), "Bearer good-token")
        repo = self.gh.repo("acme", "widget")
        self.assertEqual(repo["full_name"], "acme/widget")
        self.assertEqual(repo["default_branch"], "main")
        self.assertTrue(repo["allow_merge_commit"])

    def test_validate_token(self):
        data = self.gh.validate_token("good-token")
        self.assertEqual(data["login"], "tester")
        with self.assertRaises(ApiError) as ctx:
            self.gh.validate_token("bad-token")
        self.assertEqual(ctx.exception.status, 401)

    def test_cache_and_etag_revalidation(self):
        self.gh.repo("acme", "widget")
        self.gh.repo("acme", "widget")
        hits = [r for r in self.state.requests if r[1] == "/repos/acme/widget"]
        self.assertEqual(len(hits), 1)
        # Force the cache entry to look stale, then expect a 304 round trip.
        key = next(k for k in github._cache if "/repos/acme/widget" in k)
        github._cache[key]["expires"] = 0
        repo = self.gh.repo("acme", "widget")
        self.assertEqual(repo["full_name"], "acme/widget")
        hits = [r for r in self.state.requests if r[1] == "/repos/acme/widget"]
        self.assertEqual(len(hits), 2)
        self.assertEqual(hits[1][2].get("If-None-Match"), '"v1"')

    def test_write_clears_cache(self):
        self.gh.repo("acme", "widget")
        self.assertEqual(len(github._cache), 1)
        issue = self.gh.create_issue("acme", "widget", "New issue", "body")
        self.assertEqual(issue["number"], 9)
        self.assertEqual(len(github._cache), 0)
        self.gh.repo("acme", "widget")
        hits = [r for r in self.state.requests if r[1] == "/repos/acme/widget"]
        self.assertEqual(len(hits), 2)

    def test_error_mapping(self):
        with self.assertRaises(ApiError) as e404:
            self.gh.get("/notfound")
        self.assertEqual((e404.exception.status, e404.exception.kind), (404, "not_found"))
        with self.assertRaises(ApiError) as erate:
            self.gh.get("/ratelimit")
        self.assertEqual(erate.exception.kind, "rate_limit")
        self.assertIn("rate limit", erate.exception.message.lower())
        with self.assertRaises(ApiError) as einv:
            self.gh.get("/invalid")
        self.assertEqual(einv.exception.status, 422)
        self.assertIn("title is too long", einv.exception.message)

    def test_retry_get_on_5xx(self):
        data = self.gh.get("/flaky")
        self.assertEqual(data, {"ok": True})
        self.assertEqual(self.state.flaky_hits, 2)

    def test_list_issues_filters_pulls_and_get_issue_comments(self):
        issues = self.gh.list_issues("acme", "widget", "open")
        self.assertEqual([i["number"] for i in issues], [1])
        detail = self.gh.get_issue("acme", "widget", 1)
        self.assertEqual(detail["comments_list"][0]["body"], "c")

    def test_home_uses_parallel_queries_and_includes_user(self):
        data = self.gh.home()
        self.assertEqual(data["login"], "tester")
        self.assertEqual(data["user"]["login"], "tester")
        self.assertEqual(data["review_requested"][0]["title"], "Review me")
        self.assertEqual(data["review_requested"][0]["repo"]["full_name"], "acme/widget")
        self.assertEqual(data["your_pulls"][0]["title"], "Mine")
        self.assertEqual(data["assigned_issues"][0]["title"], "Assigned")
        self.assertEqual(data["recent_repos"][0]["full_name"], "acme/widget")
        paths = {r[1].split("?")[0] for r in self.state.requests}
        self.assertIn("/user", paths)
        self.assertIn("/search/issues", paths)
        self.assertIn("/user/repos", paths)

    def test_need_auth_requires_token(self):
        old = os.environ.pop("HUBLITE_TOKEN", None)
        try:
            from hublite import auth
            auth._loaded = False
            auth._token = None
            # Prevent keyring/gh lookups from finding a real token.
            orig_keyring, orig_gh = auth._keyring_token, auth._gh_token
            auth._keyring_token = lambda: None
            auth._gh_token = lambda: None
            auth._load(force=True)
            with self.assertRaises(ApiError) as ctx:
                self.gh.request("GET", "/user", need_auth=True)
            self.assertEqual(ctx.exception.kind, "auth")
            self.assertIsNone(self.gh.user())
        finally:
            if old is not None:
                os.environ["HUBLITE_TOKEN"] = old
            from hublite import auth
            auth._loaded = False
            auth._token = None
            auth._source = "none"


if __name__ == "__main__":
    unittest.main()
