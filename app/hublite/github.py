"""GitHub REST client used by the desktop bridge.

All requests happen in the Python host. The web UI never sees a token.
"""
from __future__ import annotations

import base64
import binascii
import os
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

import requests
from requests.adapters import HTTPAdapter

from . import auth
from .diffparse import parse_hunks, stats

API = "https://api.github.com"
UA = "HubLite/0.2.0-alpha.1"
_CACHE_MAX_ENTRIES = 300
_CACHE_MAX_BYTES = 8_000_000
_RETRY_BASE = 0.2


class ApiError(Exception):
    def __init__(self, message: str, status: int | None = None, kind: str = "api"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.kind = kind

    def to_dict(self) -> dict[str, Any]:
        return {"message": self.message, "status": self.status, "kind": self.kind}


# key -> {"expires": float, "etag": str | None, "value": Any, "size": int}
_cache: OrderedDict[str, dict[str, Any]] = OrderedDict()
_cache_lock = threading.Lock()
_cache_bytes = 0

# In-flight GET coalescing: key -> {"event": Event, "value": Any, "error": Exception | None}
_inflight: dict[str, dict[str, Any]] = {}
_inflight_lock = threading.Lock()


def _estimate_size(value: Any) -> int:
    try:
        return len(str(value))
    except Exception:
        return 1024


def _cache_lookup(key: str) -> dict[str, Any] | None:
    with _cache_lock:
        item = _cache.get(key)
        if item is None:
            return None
        _cache.move_to_end(key)
        return item


def _cache_put(key: str, value: Any, ttl: float, etag: str | None = None) -> None:
    global _cache_bytes
    if ttl <= 0:
        return
    size = _estimate_size(value)
    with _cache_lock:
        old = _cache.pop(key, None)
        if old is not None:
            _cache_bytes -= old.get("size", 0)
        _cache[key] = {"expires": time.time() + ttl, "etag": etag, "value": value, "size": size}
        _cache_bytes += size
        while len(_cache) > _CACHE_MAX_ENTRIES or (_cache_bytes > _CACHE_MAX_BYTES and len(_cache) > 1):
            _, evicted = _cache.popitem(last=False)
            _cache_bytes -= evicted.get("size", 0)


def clear_cache() -> None:
    global _cache_bytes
    with _cache_lock:
        _cache.clear()
        _cache_bytes = 0


def _fmt_reset(value: str | None) -> str:
    try:
        dt = datetime.fromtimestamp(int(value or "0"), tz=timezone.utc)
        mins = max(1, int((dt - datetime.now(timezone.utc)).total_seconds() // 60) + 1)
        return f"Try again in about {mins} min."
    except Exception:
        return "Try again shortly."


def _error_from_response(resp: requests.Response) -> ApiError:
    status = resp.status_code
    message = ""
    try:
        data = resp.json()
        message = data.get("message") or ""
        if data.get("errors"):
            parts = []
            for e in data["errors"]:
                if isinstance(e, dict):
                    parts.append(e.get("message") or e.get("code") or str(e))
                else:
                    parts.append(str(e))
            if parts:
                message = f"{message}: {'; '.join(parts)}"
    except ValueError:
        message = resp.text[:200]
    remaining = resp.headers.get("x-ratelimit-remaining")
    retry_after = resp.headers.get("retry-after")
    if status == 401:
        return ApiError("GitHub sign-in expired or is invalid. Add a new token in Settings.", status, "auth")
    if status == 403 and (remaining == "0" or "rate limit" in message.lower() or retry_after):
        if retry_after and retry_after.isdigit():
            detail = f"Try again in about {retry_after} seconds."
        else:
            detail = _fmt_reset(resp.headers.get("x-ratelimit-reset"))
        return ApiError(f"GitHub API rate limit reached. {detail}", status, "rate_limit")
    if status == 404:
        return ApiError("Not found — it may be private, deleted, or you may not have access.", status, "not_found")
    if status == 429:
        return ApiError("GitHub asked us to slow down. Try again in a moment.", status, "rate_limit")
    if status >= 500:
        return ApiError(f"GitHub had a server problem ({status}). Try again in a moment.", status, "server")
    if not message:
        message = f"GitHub request failed ({status})."
    return ApiError(message, status, "api")


class GitHub:
    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or os.environ.get("HUBLITE_API_BASE") or API).rstrip("/")
        self._local = threading.local()

    def _session(self) -> requests.Session:
        # requests.Session is not safe to share across threads; keep one per pooled worker thread.
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            adapter = HTTPAdapter(pool_connections=10, pool_maxsize=10)
            session.mount("https://", adapter)
            session.mount("http://", adapter)
            session.headers.update({
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": UA,
            })
            self._local.session = session
        return session

    def _send(
        self,
        method: str,
        url: str,
        params: dict[str, Any] | None,
        json: Any | None,
        headers: dict[str, str],
        timeout: float,
    ) -> requests.Response:
        attempts = 3 if method == "GET" else 1
        last_exc: requests.RequestException | None = None
        for attempt in range(attempts):
            try:
                resp = self._session().request(method, url, params=params, json=json, headers=headers, timeout=timeout)
            except requests.RequestException as exc:
                last_exc = exc
                if attempt < attempts - 1:
                    time.sleep(_RETRY_BASE * (2 ** attempt))
                    continue
                break
            if resp.status_code >= 500 and attempt < attempts - 1:
                time.sleep(_RETRY_BASE * (2 ** attempt))
                continue
            return resp
        raise ApiError(
            f"Couldn't reach GitHub. Check your connection. ({last_exc.__class__.__name__ if last_exc else 'Error'})",
            None,
            "network",
        ) from last_exc

    def validate_token(self, token: str) -> dict[str, Any]:
        url = self.base_url + "/user"
        headers = {"Authorization": f"Bearer {token}"}
        resp = self._send("GET", url, None, None, headers, 15)
        if resp.status_code == 401:
            raise ApiError("GitHub rejected that token. Check that it hasn't expired and has repo access.", 401, "auth")
        if resp.status_code >= 400:
            exc = _error_from_response(resp)
            raise ApiError(f"GitHub returned {resp.status_code} while checking the token.", exc.status, exc.kind)
        return resp.json() if resp.content else {}

    # ---------------------------------------------------------------- transport
    def request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json: Any | None = None,
        *,
        need_auth: bool = False,
        ttl: float = 0,
        timeout: float = 25,
    ) -> Any:
        token = auth.get_token()
        if need_auth and not token:
            raise ApiError("Sign in with GitHub to do that. Add a token in Settings or log in with `gh auth login`.", None, "auth")
        key = f"{self.base_url} {method} {path} {sorted((params or {}).items())} {bool(token)}"
        cached = _cache_lookup(key) if method == "GET" and ttl > 0 else None
        if cached is not None and cached["expires"] > time.time():
            return cached["value"]

        # Coalesce concurrent identical cacheable GETs so we only hit GitHub once.
        flight: dict[str, Any] | None = None
        is_owner = False
        if method == "GET" and ttl > 0:
            with _inflight_lock:
                existing = _inflight.get(key)
                if existing is not None:
                    flight = existing
                else:
                    flight = {"event": threading.Event(), "value": None, "error": None}
                    _inflight[key] = flight
                    is_owner = True
            if not is_owner and flight is not None:
                flight["event"].wait(timeout=timeout + 5)
                if flight["error"] is not None:
                    raise flight["error"]
                return flight["value"]

        try:
            headers: dict[str, str] = {}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            if cached is not None and cached.get("etag"):
                headers["If-None-Match"] = cached["etag"]
            url = path if path.startswith(("https://", "http://")) else self.base_url + path
            resp = self._send(method, url, params, json, headers, timeout)
            if resp.status_code == 304 and cached is not None:
                _cache_put(key, cached["value"], ttl, cached.get("etag"))
                data = cached["value"]
            elif resp.status_code >= 400:
                raise _error_from_response(resp)
            else:
                data = None if resp.status_code == 204 or not resp.content else resp.json()
                if method == "GET":
                    _cache_put(key, data, ttl, resp.headers.get("etag"))
                else:
                    # Any write can change lists, issue/PR state, comments, reviews, etc.
                    clear_cache()
            if is_owner and flight is not None:
                flight["value"] = data
            return data
        except Exception as exc:
            if is_owner and flight is not None:
                flight["error"] = exc
            raise
        finally:
            if is_owner and flight is not None:
                with _inflight_lock:
                    _inflight.pop(key, None)
                flight["event"].set()

    def get(self, path: str, params: dict[str, Any] | None = None, *, need_auth: bool = False, ttl: float = 0) -> Any:
        return self.request("GET", path, params=params, need_auth=need_auth, ttl=ttl)

    # ---------------------------------------------------------------- normalize
    @staticmethod
    def _user(u: dict[str, Any] | None) -> dict[str, Any] | None:
        if not u:
            return None
        return {"login": u.get("login"), "avatar_url": u.get("avatar_url"), "html_url": u.get("html_url")}

    def _repo(self, r: dict[str, Any]) -> dict[str, Any]:
        owner = r.get("owner") or {}
        return {
            "id": r.get("id"),
            "name": r.get("name"),
            "full_name": r.get("full_name"),
            "owner": {"login": owner.get("login"), "avatar_url": owner.get("avatar_url")},
            "description": r.get("description"),
            "private": bool(r.get("private")),
            "fork": bool(r.get("fork")),
            "archived": bool(r.get("archived")),
            "html_url": r.get("html_url"),
            "default_branch": r.get("default_branch") or "main",
            "stargazers_count": r.get("stargazers_count", 0),
            "forks_count": r.get("forks_count", 0),
            "open_issues_count": r.get("open_issues_count", 0),
            "pushed_at": r.get("pushed_at"),
            "language": r.get("language"),
            "allow_merge_commit": r.get("allow_merge_commit", True),
            "allow_squash_merge": r.get("allow_squash_merge", True),
            "allow_rebase_merge": r.get("allow_rebase_merge", True),
        }

    @staticmethod
    def _labels(labels: list[Any] | None) -> list[dict[str, Any]]:
        out = []
        for l in labels or []:
            if isinstance(l, dict):
                out.append({"name": l.get("name", ""), "color": (l.get("color") or "888888").lstrip("#")})
        return out

    def _issue(self, i: dict[str, Any]) -> dict[str, Any]:
        return {
            "number": i.get("number"),
            "title": i.get("title"),
            "state": i.get("state"),
            "state_reason": i.get("state_reason"),
            "draft": bool(i.get("draft")),
            "body": i.get("body") or "",
            "user": self._user(i.get("user")),
            "labels": self._labels(i.get("labels")),
            "assignees": [self._user(a) for a in (i.get("assignees") or [])],
            "comments": i.get("comments", 0),
            "created_at": i.get("created_at"),
            "updated_at": i.get("updated_at"),
            "closed_at": i.get("closed_at"),
            "html_url": i.get("html_url"),
            "is_pull": bool(i.get("pull_request")),
        }

    def _pull(self, p: dict[str, Any]) -> dict[str, Any]:
        head = p.get("head") or {}
        base = p.get("base") or {}
        head_repo = head.get("repo") or {}
        base_repo = base.get("repo") or {}
        return {
            "number": p.get("number"),
            "title": p.get("title"),
            "state": p.get("state"),
            "draft": bool(p.get("draft")),
            "merged": bool(p.get("merged") or p.get("merged_at")),
            "merged_at": p.get("merged_at"),
            "mergeable": p.get("mergeable"),
            "mergeable_state": p.get("mergeable_state"),
            "body": p.get("body") or "",
            "user": self._user(p.get("user")),
            "labels": self._labels(p.get("labels")),
            "created_at": p.get("created_at"),
            "updated_at": p.get("updated_at"),
            "closed_at": p.get("closed_at"),
            "html_url": p.get("html_url"),
            "comments": p.get("comments", 0),
            "commits": p.get("commits", 0),
            "additions": p.get("additions", 0),
            "deletions": p.get("deletions", 0),
            "changed_files": p.get("changed_files", 0),
            "head": {
                "ref": head.get("ref"),
                "sha": head.get("sha"),
                "label": head.get("label"),
                "repo_full_name": head_repo.get("full_name") if head_repo else None,
                "repo_owner": (head_repo.get("owner") or {}).get("login") if head_repo else None,
                "repo_default_branch": head_repo.get("default_branch") if head_repo else None,
            },
            "base": {
                "ref": base.get("ref"),
                "sha": base.get("sha"),
                "label": base.get("label"),
                "repo_full_name": base_repo.get("full_name") if base_repo else None,
            },
            "requested_reviewers": [self._user(u) for u in (p.get("requested_reviewers") or [])],
        }

    # ---------------------------------------------------------------- account
    def user(self) -> dict[str, Any]:
        if not auth.get_token():
            return None  # type: ignore[return-value]
        u = self.get("/user", need_auth=True, ttl=60)
        return {
            "login": u.get("login"),
            "name": u.get("name"),
            "avatar_url": u.get("avatar_url"),
            "html_url": u.get("html_url"),
            "public_repos": u.get("public_repos"),
        }

    # ---------------------------------------------------------------- home
    def _search_item(self, item: dict[str, Any]) -> dict[str, Any]:
        repo_url = item.get("repository_url") or ""
        parts = repo_url.rstrip("/").split("/")
        owner = parts[-2] if len(parts) >= 2 else ""
        repo = parts[-1] if parts else ""
        return {
            "number": item.get("number"),
            "title": item.get("title"),
            "state": item.get("state"),
            "draft": bool(item.get("draft")),
            "is_pull": bool(item.get("pull_request")),
            "user": self._user(item.get("user")),
            "labels": self._labels(item.get("labels")),
            "comments": item.get("comments", 0),
            "updated_at": item.get("updated_at"),
            "created_at": item.get("created_at"),
            "html_url": item.get("html_url"),
            "repo": {"owner": owner, "name": repo, "full_name": f"{owner}/{repo}"},
        }

    def _search_issues(self, q: str, limit: int = 8) -> list[dict[str, Any]]:
        data = self.get("/search/issues", {"q": q, "sort": "updated", "order": "desc", "per_page": limit}, need_auth=True, ttl=45)
        return [self._search_item(i) for i in data.get("items", [])]

    def home(self) -> dict[str, Any]:
        me = self.get("/user", need_auth=True, ttl=60)
        login = me["login"]
        with ThreadPoolExecutor(max_workers=4) as pool:
            review_f = pool.submit(self._search_issues, f"is:pr is:open review-requested:{login}", 8)
            mine_f = pool.submit(self._search_issues, f"is:pr is:open author:{login}", 8)
            issues_f = pool.submit(self._search_issues, f"is:issue is:open assignee:{login}", 8)
            repos_f = pool.submit(
                self.get,
                "/user/repos",
                {"sort": "pushed", "direction": "desc", "per_page": 6, "affiliation": "owner,collaborator,organization_member"},
                need_auth=True,
                ttl=60,
            )
            review = review_f.result()
            mine = mine_f.result()
            issues = issues_f.result()
            repos_raw = repos_f.result()
        return {
            "login": login,
            "user": {
                "login": me.get("login"),
                "name": me.get("name"),
                "avatar_url": me.get("avatar_url"),
                "html_url": me.get("html_url"),
                "public_repos": me.get("public_repos"),
            },
            "review_requested": review,
            "your_pulls": mine,
            "assigned_issues": issues,
            "recent_repos": [self._repo(r) for r in repos_raw],
        }

    # ---------------------------------------------------------------- repos
    def repo(self, owner: str, repo: str) -> dict[str, Any]:
        return self._repo(self.get(f"/repos/{owner}/{repo}", ttl=30))

    def branches(self, owner: str, repo: str, page: int = 1) -> list[str]:
        page = max(1, int(page))
        data = self.get(f"/repos/{owner}/{repo}/branches", {"per_page": 100, "page": page}, ttl=30)
        return [b["name"] for b in data]

    def readme(self, owner: str, repo: str, ref: str | None = None) -> dict[str, Any] | None:
        try:
            data = self.get(f"/repos/{owner}/{repo}/readme", {"ref": ref} if ref else None, ttl=30)
        except ApiError as exc:
            if exc.status == 404:
                return None
            raise
        return {"name": data.get("name"), "path": data.get("path"), "html_url": data.get("html_url"), "content": _decode_content(data)}

    def contents(self, owner: str, repo: str, path: str = "", ref: str | None = None) -> dict[str, Any]:
        data = self.get(f"/repos/{owner}/{repo}/contents/{quote(path, safe='/')}", {"ref": ref} if ref else None, ttl=20)
        if isinstance(data, list):
            entries = [
                {
                    "name": e.get("name"),
                    "path": e.get("path"),
                    "type": "dir" if e.get("type") == "dir" else "file",
                    "size": e.get("size", 0),
                    "sha": e.get("sha"),
                }
                for e in data
            ]
            entries.sort(key=lambda e: (0 if e["type"] == "dir" else 1, (e["name"] or "").lower()))
            return {"kind": "dir", "entries": entries}
        f = self._file_payload(data)
        return {"kind": "file", "file": f}

    @staticmethod
    def _file_payload(data: dict[str, Any]) -> dict[str, Any]:
        name = data.get("name") or ""
        ext = ("." + name.rsplit(".", 1)[1].lower()) if "." in name else ""
        size = data.get("size") or 0
        content_b64 = data.get("content") or ""
        encoding = data.get("encoding")
        too_large = size > 1_000_000 or not content_b64 or encoding != "base64"
        out: dict[str, Any] = {
            "name": name,
            "path": data.get("path") or "",
            "sha": data.get("sha"),
            "size": size,
            "html_url": data.get("html_url"),
            "download_url": data.get("download_url"),
            "too_large": too_large,
            "binary": False,
            "is_image": False,
            "content": None,
            "data_url": None,
        }
        if too_large:
            return out
        try:
            raw = base64.b64decode(content_b64)
        except (binascii.Error, ValueError):
            out["too_large"] = True
            return out
        if ext in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".avif"} and size < 800_000:
            mime = {
                ".png": "image/png",
                ".jpg": "image/jpeg",
                ".jpeg": "image/jpeg",
                ".gif": "image/gif",
                ".webp": "image/webp",
                ".bmp": "image/bmp",
                ".ico": "image/x-icon",
                ".avif": "image/avif",
            }[ext]
            out["is_image"] = True
            out["data_url"] = f"data:{mime};base64,{base64.b64encode(raw).decode()}"
            return out
        if b"\x00" in raw[:8000]:
            out["binary"] = True
            return out
        out["content"] = raw.decode("utf-8", errors="replace")
        return out

    # ---------------------------------------------------------------- issues
    def list_issues(self, owner: str, repo: str, state: str = "open", page: int = 1, per_page: int = 50) -> list[dict[str, Any]]:
        state = "closed" if state == "closed" else "open"
        page = max(1, int(page))
        per_page = max(1, min(100, int(per_page)))
        data = self.get(
            f"/repos/{owner}/{repo}/issues",
            {"state": state, "per_page": per_page, "page": page, "sort": "updated", "direction": "desc"},
            ttl=20,
        )
        return [self._issue(i) for i in data if not i.get("pull_request")]

    def get_issue(self, owner: str, repo: str, number: int) -> dict[str, Any]:
        with ThreadPoolExecutor(max_workers=2) as pool:
            issue_f = pool.submit(self.get, f"/repos/{owner}/{repo}/issues/{number}", ttl=15)
            comments_f = pool.submit(self.get, f"/repos/{owner}/{repo}/issues/{number}/comments", {"per_page": 100}, ttl=15)
            issue = self._issue(issue_f.result())
            comments = comments_f.result()
        issue["comments_list"] = [
            {
                "id": c.get("id"),
                "user": self._user(c.get("user")),
                "body": c.get("body") or "",
                "created_at": c.get("created_at"),
                "html_url": c.get("html_url"),
            }
            for c in comments
        ]
        return issue

    def create_issue(self, owner: str, repo: str, title: str, body: str = "") -> dict[str, Any]:
        title = title.strip()
        if not title:
            raise ApiError("Issue title can't be empty.", None, "validation")
        data = self.request("POST", f"/repos/{owner}/{repo}/issues", json={"title": title, "body": body}, need_auth=True)
        return self._issue(data)

    def comment_issue(self, owner: str, repo: str, number: int, body: str) -> dict[str, Any]:
        body = body.strip()
        if not body:
            raise ApiError("Write a comment first.", None, "validation")
        c = self.request("POST", f"/repos/{owner}/{repo}/issues/{number}/comments", json={"body": body}, need_auth=True)
        return {
            "id": c.get("id"),
            "user": self._user(c.get("user")),
            "body": c.get("body") or "",
            "created_at": c.get("created_at"),
            "html_url": c.get("html_url"),
        }

    def set_issue_state(self, owner: str, repo: str, number: int, state: str) -> dict[str, Any]:
        state = "closed" if state == "closed" else "open"
        payload: dict[str, Any] = {"state": state}
        if state == "closed":
            payload["state_reason"] = "completed"
        data = self.request("PATCH", f"/repos/{owner}/{repo}/issues/{number}", json=payload, need_auth=True)
        return self._issue(data)

    # ---------------------------------------------------------------- pulls
    def list_pulls(self, owner: str, repo: str, filter: str = "open", page: int = 1, per_page: int = 50) -> list[dict[str, Any]]:
        state = "open" if filter == "open" else "closed"
        page = max(1, int(page))
        per_page = max(1, min(100, int(per_page)))
        data = self.get(
            f"/repos/{owner}/{repo}/pulls",
            {"state": state, "per_page": per_page, "page": page, "sort": "updated", "direction": "desc"},
            ttl=20,
        )
        pulls = [self._pull(p) for p in data]
        if filter == "merged":
            pulls = [p for p in pulls if p["merged"]]
        elif filter == "closed":
            pulls = [p for p in pulls if not p["merged"]]
        return pulls

    def _checks(self, owner: str, repo: str, sha: str | None) -> dict[str, Any] | None:
        if not sha:
            return None
        try:
            data = self.get(f"/repos/{owner}/{repo}/commits/{sha}/check-runs", {"per_page": 100}, ttl=15)
        except ApiError:
            return None
        runs = data.get("check_runs", [])
        passed = sum(1 for r in runs if r.get("conclusion") in {"success", "neutral", "skipped"})
        failed = sum(1 for r in runs if r.get("conclusion") in {"failure", "timed_out", "cancelled", "action_required", "startup_failure"})
        pending = sum(1 for r in runs if r.get("status") != "completed")
        return {
            "total": len(runs),
            "passed": passed,
            "failed": failed,
            "pending": pending,
            "runs": [
                {"name": r.get("name"), "status": r.get("status"), "conclusion": r.get("conclusion"), "html_url": r.get("html_url")}
                for r in runs[:30]
            ],
        }

    def _pull_commits(self, owner: str, repo: str, number: int) -> list[dict[str, Any]]:
        try:
            raw = self.get(f"/repos/{owner}/{repo}/pulls/{number}/commits", {"per_page": 100}, ttl=20)
        except ApiError:
            return []
        out = []
        for c in raw or []:
            commit = c.get("commit") or {}
            author_info = commit.get("author") or {}
            msg = (commit.get("message") or "").strip()
            subject = msg.splitlines()[0] if msg else ""
            sha = c.get("sha") or ""
            out.append({
                "sha": sha,
                "short_sha": sha[:7],
                "subject": subject,
                "author_name": author_info.get("name") or (c.get("author") or {}).get("login") or "unknown",
                "author": self._user(c.get("author")),
                "date": author_info.get("date"),
                "html_url": c.get("html_url"),
            })
        return out

    def get_pull(self, owner: str, repo: str, number: int) -> dict[str, Any]:
        raw = self.get(f"/repos/{owner}/{repo}/pulls/{number}", ttl=12)
        pull = self._pull(raw)
        with ThreadPoolExecutor(max_workers=5) as pool:
            files_f = pool.submit(self.get, f"/repos/{owner}/{repo}/pulls/{number}/files", {"per_page": 100}, ttl=20)
            comments_f = pool.submit(self.get, f"/repos/{owner}/{repo}/issues/{number}/comments", {"per_page": 100}, ttl=15)
            reviews_f = pool.submit(self.get, f"/repos/{owner}/{repo}/pulls/{number}/reviews", {"per_page": 100}, ttl=15)
            commits_f = pool.submit(self._pull_commits, owner, repo, number)
            checks_f = pool.submit(self._checks, owner, repo, pull["head"]["sha"])

            files_raw = files_f.result()
            comments_raw = comments_f.result()
            reviews_raw = reviews_f.result()
            commits = commits_f.result()
            checks = checks_f.result()

        files = []
        for f in files_raw:
            patch = f.get("patch") or ""
            hunks = parse_hunks(patch)
            adds, dels = stats(hunks)
            files.append({
                "filename": f.get("filename"),
                "previous_filename": f.get("previous_filename"),
                "status": f.get("status"),
                "additions": f.get("additions", adds),
                "deletions": f.get("deletions", dels),
                "changes": f.get("changes", adds + dels),
                "hunks": hunks,
                "binary": not patch and (f.get("changes", 0) > 0),
                "patch_missing": not patch and f.get("status") not in {"renamed", "removed"} and f.get("changes", 0) == 0,
            })
        comments = [
            {
                "id": c.get("id"),
                "user": self._user(c.get("user")),
                "body": c.get("body") or "",
                "created_at": c.get("created_at"),
                "html_url": c.get("html_url"),
                "kind": "comment",
            }
            for c in comments_raw
        ]
        reviews = [
            {
                "id": r.get("id"),
                "user": self._user(r.get("user")),
                "body": r.get("body") or "",
                "state": r.get("state"),
                "submitted_at": r.get("submitted_at"),
                "html_url": r.get("html_url"),
                "kind": "review",
            }
            for r in reviews_raw
            if r.get("state") != "PENDING" and (r.get("body") or r.get("state") in {"APPROVED", "CHANGES_REQUESTED", "COMMENTED", "DISMISSED"})
        ]
        return {
            "pull": pull,
            "files": files,
            "comments": comments,
            "reviews": reviews,
            "commits": commits,
            "checks": checks,
        }

    def create_pull(self, owner: str, repo: str, title: str, head: str, base: str, body: str = "", draft: bool = False) -> dict[str, Any]:
        if not title.strip():
            raise ApiError("Pull request title can't be empty.", None, "validation")
        data = self.request(
            "POST",
            f"/repos/{owner}/{repo}/pulls",
            json={"title": title.strip(), "head": head, "base": base, "body": body, "draft": bool(draft)},
            need_auth=True,
        )
        return self._pull(data)

    def set_pull_state(self, owner: str, repo: str, number: int, state: str) -> dict[str, Any]:
        state = "closed" if state == "closed" else "open"
        data = self.request("PATCH", f"/repos/{owner}/{repo}/pulls/{number}", json={"state": state}, need_auth=True)
        return self._pull(data)

    def comment_pull(self, owner: str, repo: str, number: int, body: str) -> dict[str, Any]:
        return self.comment_issue(owner, repo, number, body)

    def submit_review(self, owner: str, repo: str, number: int, event: str, body: str = "") -> dict[str, Any]:
        event = event.upper()
        if event not in {"APPROVE", "REQUEST_CHANGES", "COMMENT"}:
            raise ApiError("Unknown review action.", None, "validation")
        body = body.strip()
        if event == "REQUEST_CHANGES" and not body:
            raise ApiError("Add a short note explaining what needs to change.", None, "validation")
        if event == "COMMENT" and not body:
            raise ApiError("Write a review comment first.", None, "validation")
        payload: dict[str, Any] = {"event": event}
        if body:
            payload["body"] = body
        data = self.request("POST", f"/repos/{owner}/{repo}/pulls/{number}/reviews", json=payload, need_auth=True)
        return {"id": data.get("id"), "state": data.get("state"), "html_url": data.get("html_url")}

    def merge_pull(self, owner: str, repo: str, number: int, method: str = "merge", delete_branch: bool = False) -> dict[str, Any]:
        if method not in {"merge", "squash", "rebase"}:
            raise ApiError("Unknown merge method.", None, "validation")
        pr = self.get(f"/repos/{owner}/{repo}/pulls/{number}")
        data = self.request("PUT", f"/repos/{owner}/{repo}/pulls/{number}/merge", json={"merge_method": method}, need_auth=True)
        branch_deleted = False
        head = pr.get("head") or {}
        head_repo = (head.get("repo") or {}).get("full_name")
        head_ref = head.get("ref")
        if delete_branch and head_ref and head_repo == f"{owner}/{repo}" and head_ref != (pr.get("base") or {}).get("ref"):
            try:
                self.request("DELETE", f"/repos/{owner}/{repo}/git/refs/heads/{quote(head_ref, safe='/')}", need_auth=True)
                branch_deleted = True
            except ApiError:
                branch_deleted = False
        return {
            "merged": bool(data.get("merged")),
            "message": data.get("message", "Pull request merged."),
            "sha": data.get("sha"),
            "branch_deleted": branch_deleted,
        }

    # ---------------------------------------------------------------- discovery
    def my_repos(self) -> list[dict[str, Any]]:
        data = self.get(
            "/user/repos",
            {"per_page": 100, "sort": "pushed", "direction": "desc", "affiliation": "owner,collaborator,organization_member"},
            need_auth=True,
            ttl=60,
        )
        return [self._repo(r) for r in data]

    def search_repos(self, q: str, limit: int = 12) -> list[dict[str, Any]]:
        q = q.strip()
        if not q:
            return []
        data = self.get("/search/repositories", {"q": q, "sort": "stars", "order": "desc", "per_page": limit}, ttl=45)
        return [self._repo(r) for r in data.get("items", [])]


def _decode_content(data: dict[str, Any]) -> str:
    if data.get("encoding") == "base64" and data.get("content"):
        try:
            return base64.b64decode(data["content"]).decode("utf-8", errors="replace")
        except Exception:
            return ""
    return data.get("content") or ""
