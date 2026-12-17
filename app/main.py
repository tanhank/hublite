#!/usr/bin/env python3
"""HubLite desktop host: GTK window + WebKit webview + a Python bridge.

The UI is a locally built Svelte app. It never loads github.com and never sees
the GitHub token; every API and git call goes through the bridge in this file.
"""
from __future__ import annotations

import json
import mimetypes
import os
import subprocess
import sys
import threading
import traceback
import zipfile
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

VERSION = "0.2.0-alpha.1"


def _handle_cli_flags(argv: list[str]) -> None:
    if any(a in {"-V", "--version"} for a in argv):
        print(f"HubLite {VERSION}")
        raise SystemExit(0)
    if any(a in {"-h", "--help"} for a in argv):
        print(
            f"HubLite {VERSION} — Lightweight GitHub desktop client for Linux\n\n"
            "Usage: hublite [OPTIONS]\n\n"
            "Options:\n"
            "  -V, --version   Show version and exit\n"
            "  -h, --help      Show this help message and exit\n\n"
            "Environment variables:\n"
            "  HUBLITE_TOKEN       GitHub personal access token\n"
            "  HUBLITE_CONFIG_DIR  Override config directory (~/.config/hublite)\n"
            "  HUBLITE_DEBUG=1     Enable bridge/HTTP debug logs and WebKit inspector"
        )
        raise SystemExit(0)


if __name__ == "__main__":
    _handle_cli_flags(sys.argv[1:])

APP_DIR = Path(__file__).resolve().parent
ROOT = APP_DIR.parent
UI_DIST = ROOT / "ui" / "dist"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

try:
    import gi  # noqa: E402

    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("WebKit2", "4.1")

    from gi.repository import Gdk, GLib, Gtk, WebKit2  # noqa: E402
except (ImportError, ValueError) as exc:
    raise SystemExit(
        f"HubLite requires GTK 3 and WebKit2GTK 4.1 ({exc}).\n"
        "Install system packages, e.g.:\n"
        "  Ubuntu/Debian: sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1 python3-requests git\n"
        "  Fedora:        sudo dnf install python3-gobject gtk3 webkit2gtk4.1 python3-requests git\n"
        "  Arch Linux:    sudo pacman -S python-gobject gtk3 webkit2gtk-4.1 python-requests git"
    ) from exc

from hublite import auth, gitops, state  # noqa: E402
from hublite.gitops import GitError  # noqa: E402
from hublite.github import ApiError, GitHub  # noqa: E402
DEBUG = os.environ.get("HUBLITE_DEBUG", "") not in {"", "0"}
github = GitHub()


def log(*args: Any) -> None:
    if DEBUG:
        print("[hublite]", *args, file=sys.stderr, flush=True)


# ------------------------------------------------------------------ API methods
def bootstrap() -> dict[str, Any]:
    data = state.load()
    user = None
    auth_error = None
    try:
        user = github.user()
    except ApiError as exc:
        auth_error = exc.message
    return {
        "version": VERSION,
        "user": user,
        "hasToken": bool(auth.get_token()),
        "tokenSource": auth.source(),
        "authError": auth_error,
        "recent": data.get("recent", []),
        "locals": data.get("locals", []),
    }


def set_token(token: str) -> dict[str, Any]:
    token = (token or "").strip()
    if not token:
        raise ApiError("Paste a GitHub token first.", None, "validation")
    github.validate_token(token)
    try:
        auth.save_token(token)
    except Exception as exc:
        raise ApiError(f"Couldn't save the token in your system keychain: {exc}", None, "keyring") from exc
    github.clear_cache()
    return bootstrap()


def clear_token() -> dict[str, Any]:
    auth.clear_saved_token()
    github.clear_cache()
    return bootstrap()


def reload_token() -> dict[str, Any]:
    auth.reload_token()
    github.clear_cache()
    return bootstrap()


def home_load() -> dict[str, Any]:
    data = github.home()
    for repo in data.get("recent_repos") or []:
        try:
            state.remember_repo(repo)
        except Exception:
            pass
    stored = state.load()
    data["bootstrap"] = {
        "version": VERSION,
        "user": data.get("user"),
        "hasToken": bool(auth.get_token()),
        "tokenSource": auth.source(),
        "authError": None,
        "recent": stored.get("recent", []),
        "locals": stored.get("locals", []),
    }
    return data


def repo_view(owner: str, repo: str) -> dict[str, Any]:
    meta = github.repo(owner, repo)
    state.remember_repo(meta)
    with ThreadPoolExecutor(max_workers=2) as pool:
        branches_f = pool.submit(github.branches, owner, repo)
        readme_f = pool.submit(github.readme, owner, repo, meta["default_branch"])
        branches = branches_f.result()
        readme = readme_f.result()
    return {"repo": meta, "branches": branches, "readme": readme}


def local_open(path: str) -> dict[str, Any]:
    info = gitops.repo_info(path)
    info["status"] = gitops.status(info["path"])
    if info.get("owner") and info.get("repo"):
        state.remember_repo({
            "owner": {"login": info["owner"]},
            "name": info["repo"],
            "description": None,
            "private": False,
            "default_branch": info["status"].get("branch") or "main",
            "pushed_at": None,
        })
    return info


def local_clone(owner: str, repo: str, dest: str) -> dict[str, Any]:
    if not dest or not str(dest).strip():
        dest = str(Path.home() / "Projects" / repo)
    info = gitops.clone(owner, repo, dest)
    state.remember_repo({
        "owner": {"login": owner},
        "name": repo,
        "description": None,
        "private": False,
        "default_branch": info["status"].get("branch") or "main",
        "pushed_at": None,
    })
    return info


def pick_folder(title: str = "Choose a folder") -> str | None:
    dlg = Gtk.FileChooserDialog(title=title, transient_for=window_ref[0], action=Gtk.FileChooserAction.SELECT_FOLDER)
    dlg.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Select", Gtk.ResponseType.ACCEPT)
    dlg.set_default_response(Gtk.ResponseType.ACCEPT)
    try:
        response = dlg.run()
        return dlg.get_filename() if response == Gtk.ResponseType.ACCEPT else None
    finally:
        dlg.destroy()


def open_external(url: str) -> None:
    if isinstance(url, str) and url.startswith(("https://", "http://")):
        try:
            subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass


def _repo_args(p: dict[str, Any]) -> tuple[str, str]:
    owner = str(p.get("owner") or "").strip()
    repo = str(p.get("repo") or "").strip()
    if not owner or not repo:
        raise ApiError("Repository is missing.", None, "validation")
    return owner, repo


METHODS = {
    "app.bootstrap": lambda p: bootstrap(),
    "app.log": lambda p: log("ui:", str(p.get("message", ""))[:2000]) or True,
    "app.open_external": lambda p: open_external(p.get("url", "")) or True,
    "dialog.pick_folder": lambda p: pick_folder(str(p.get("title") or "Choose a folder")),
    "auth.set_token": lambda p: set_token(str(p.get("token") or "")),
    "auth.clear_token": lambda p: clear_token(),
    "auth.reload_token": lambda p: reload_token(),
    "home.load": lambda p: home_load(),
    "repo.view": lambda p: repo_view(*_repo_args(p)),
    "repo.contents": lambda p: github.contents(*_repo_args(p), str(p.get("path") or ""), p.get("ref") or None),
    "repo.branches": lambda p: github.branches(*_repo_args(p)),
    "repos.mine": lambda p: github.my_repos(),
    "repos.search": lambda p: github.search_repos(str(p.get("q") or "")),
    "issues.list": lambda p: github.list_issues(*_repo_args(p), str(p.get("state") or "open"), int(p.get("page") or 1)),
    "issue.get": lambda p: github.get_issue(*_repo_args(p), int(p.get("number") or 0)),
    "issue.create": lambda p: github.create_issue(*_repo_args(p), str(p.get("title") or ""), str(p.get("body") or "")),
    "issue.comment": lambda p: github.comment_issue(*_repo_args(p), int(p.get("number") or 0), str(p.get("body") or "")),
    "issue.set_state": lambda p: github.set_issue_state(*_repo_args(p), int(p.get("number") or 0), str(p.get("state") or "open")),
    "pulls.list": lambda p: github.list_pulls(*_repo_args(p), str(p.get("filter") or "open"), int(p.get("page") or 1)),
    "pull.get": lambda p: github.get_pull(*_repo_args(p), int(p.get("number") or 0)),
    "pull.comment": lambda p: github.comment_pull(*_repo_args(p), int(p.get("number") or 0), str(p.get("body") or "")),
    "pull.review": lambda p: github.submit_review(*_repo_args(p), int(p.get("number") or 0), str(p.get("event") or ""), str(p.get("body") or "")),
    "pull.merge": lambda p: github.merge_pull(*_repo_args(p), int(p.get("number") or 0), str(p.get("method") or "merge"), bool(p.get("delete_branch"))),
    "pull.set_state": lambda p: github.set_pull_state(*_repo_args(p), int(p.get("number") or 0), str(p.get("state") or "open")),
    "pull.create": lambda p: github.create_pull(
        *_repo_args(p),
        str(p.get("title") or ""),
        str(p.get("head") or ""),
        str(p.get("base") or ""),
        str(p.get("body") or ""),
        bool(p.get("draft")),
    ),
    "local.open": lambda p: local_open(str(p.get("path") or "")),
    "local.clone": lambda p: local_clone(*_repo_args(p), str(p.get("dest") or "")),
    "local.remove": lambda p: state.remove_local(str(p.get("path") or "")) or True,
    "git.status": lambda p: gitops.status(str(p.get("path") or "")),
    "git.diff": lambda p: gitops.diff_file(str(p.get("path") or ""), str(p.get("file") or ""), bool(p.get("staged")), bool(p.get("untracked"))),
    "git.stage": lambda p: gitops.stage(str(p.get("path") or ""), list(p.get("files") or [])),
    "git.unstage": lambda p: gitops.unstage(str(p.get("path") or ""), list(p.get("files") or [])),
    "git.stage_lines": lambda p: gitops.stage_lines(str(p.get("path") or ""), str(p.get("file") or ""), p.get("hunks") or []),
    "git.unstage_lines": lambda p: gitops.unstage_lines(str(p.get("path") or ""), str(p.get("file") or ""), p.get("hunks") or []),
    "git.discard": lambda p: gitops.discard(str(p.get("path") or ""), list(p.get("files") or [])),
    "git.stage_all": lambda p: gitops.stage_all(str(p.get("path") or "")),
    "git.unstage_all": lambda p: gitops.unstage_all(str(p.get("path") or "")),
    "git.commit": lambda p: gitops.commit(str(p.get("path") or ""), str(p.get("message") or ""), bool(p.get("amend"))),
    "git.branches": lambda p: gitops.branches(str(p.get("path") or "")),
    "git.switch": lambda p: gitops.switch_branch(str(p.get("path") or ""), str(p.get("name") or "")),
    "git.create_branch": lambda p: gitops.create_branch(str(p.get("path") or ""), str(p.get("name") or ""), p.get("start_point") or None),
    "git.fetch": lambda p: gitops.fetch(str(p.get("path") or "")),
    "git.pull": lambda p: gitops.pull(str(p.get("path") or "")),
    "git.push": lambda p: gitops.push(str(p.get("path") or "")),
    "git.checkout_pr": lambda p: gitops.checkout_pr(str(p.get("path") or ""), int(p.get("number") or 0)),
    "git.log": lambda p: gitops.log(str(p.get("path") or ""), int(p.get("limit") or 40), int(p.get("skip") or 0)),
    "git.show_commit": lambda p: gitops.show_commit(str(p.get("path") or ""), str(p.get("sha") or "")),
    "git.delete_branch": lambda p: gitops.delete_branch(str(p.get("path") or ""), str(p.get("name") or ""), bool(p.get("force"))),
    "git.stash_list": lambda p: gitops.stash_list(str(p.get("path") or "")),
    "git.stash_push": lambda p: gitops.stash_push(str(p.get("path") or ""), str(p.get("message") or "")),
    "git.stash_pop": lambda p: gitops.stash_pop(str(p.get("path") or ""), str(p.get("ref") or "stash@{0}")),
}

SYNC_METHODS = {"dialog.pick_folder"}


def call_method(method: str, params: dict[str, Any]) -> dict[str, Any]:
    fn = METHODS.get(method)
    if not fn:
        return {"ok": False, "error": {"message": f"Unknown method: {method}", "kind": "internal", "status": None}}
    try:
        data = fn(params or {})
        return {"ok": True, "data": data}
    except (ApiError, GitError) as exc:
        return {"ok": False, "error": exc.to_dict()}
    except Exception as exc:  # unexpected bug: log stack for the developer, keep UI alive
        print(f"[hublite] error in {method}: {exc}", file=sys.stderr, flush=True)
        traceback.print_exc()
        return {"ok": False, "error": {"message": f"Unexpected error: {exc}", "kind": "internal", "status": None}}


# ------------------------------------------------------------------ local static server
class UiHandler(SimpleHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:
        log("http:", fmt % args)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def _find_zip_archive() -> Path | None:
    # When packaged as a single-file executable (zipapp), __file__ lives inside the archive.
    loader = globals().get("__loader__")
    archive = getattr(loader, "archive", None)
    if archive and zipfile.is_zipfile(archive):
        return Path(archive)
    for candidate in (Path(sys.argv[0]).resolve(), APP_DIR, ROOT):
        if candidate.is_file() and zipfile.is_zipfile(candidate):
            return candidate
    return None


def _load_zip_assets(archive: Path, prefix: str = "ui_dist/") -> dict[str, tuple[bytes, str]]:
    assets: dict[str, tuple[bytes, str]] = {}
    with zipfile.ZipFile(archive, "r") as zf:
        for info in zf.infolist():
            if info.is_dir() or not info.filename.startswith(prefix):
                continue
            rel = info.filename[len(prefix):].lstrip("/")
            if not rel:
                continue
            ctype, _ = mimetypes.guess_type(rel)
            if rel.endswith(".js"):
                ctype = "application/javascript; charset=utf-8"
            elif rel.endswith(".css"):
                ctype = "text/css; charset=utf-8"
            elif rel.endswith(".html"):
                ctype = "text/html; charset=utf-8"
            elif rel.endswith(".svg"):
                ctype = "image/svg+xml"
            assets[rel] = (zf.read(info), ctype or "application/octet-stream")
    return assets


class MemoryUiHandler(BaseHTTPRequestHandler):
    assets: dict[str, tuple[bytes, str]] = {}

    def log_message(self, fmt: str, *args: Any) -> None:
        log("http:", fmt % args)

    def do_GET(self) -> None:
        raw_path = unquote(urlsplit(self.path).path).lstrip("/")
        if not raw_path:
            raw_path = "index.html"
        entry = self.assets.get(raw_path) or self.assets.get("index.html")
        if entry is None:
            self.send_error(404, "Not Found")
            return
        body, ctype = entry
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def start_ui_server() -> tuple[ThreadingHTTPServer, str]:
    archive = _find_zip_archive()
    if archive is not None:
        assets = _load_zip_assets(archive)
        if "index.html" in assets:
            handler = type("BoundMemoryUiHandler", (MemoryUiHandler,), {"assets": assets})
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
            port = server.server_address[1]
            threading.Thread(target=server.serve_forever, daemon=True).start()
            return server, f"http://127.0.0.1:{port}/"
    if not (UI_DIST / "index.html").is_file():
        raise SystemExit(f"UI build not found at {UI_DIST}. Run `bun run build` in ui/ first.")
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(UiHandler, directory=str(UI_DIST)))
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{port}/"


# ------------------------------------------------------------------ GTK app
window_ref: list[Gtk.ApplicationWindow | None] = [None]
host_ref: list["Host | None"] = [None]


class Host:
    def __init__(self, app: Gtk.Application, base_url: str) -> None:
        self.base_url = base_url
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="hublite-rpc")
        self._closed = False
        self.win = Gtk.ApplicationWindow(application=app)
        window_ref[0] = self.win
        self.win.set_title("HubLite")
        self.win.set_default_size(1360, 880)
        self.win.set_size_request(960, 620)

        self.manager = WebKit2.UserContentManager()
        self.manager.register_script_message_handler("hublite")
        self.manager.connect("script-message-received::hublite", self._on_message)

        self.webview = WebKit2.WebView.new_with_user_content_manager(self.manager)
        settings = self.webview.get_settings()
        settings.set_enable_javascript(True)
        settings.set_enable_developer_extras(DEBUG)
        settings.set_enable_write_console_messages_to_stdout(DEBUG)
        settings.set_javascript_can_open_windows_automatically(False)
        settings.set_enable_media(False)
        bg = Gdk.RGBA()
        bg.parse("#0d1117")
        self.webview.set_background_color(bg)
        self.webview.connect("load-failed", self._on_load_failed)
        self.webview.connect("decide-policy", self._on_decide_policy)
        self.webview.connect("create", self._on_create)
        self.webview.connect("notify::title", self._on_title)
        self.webview.connect("notify::estimated-load-progress", self._on_progress)

        self.win.add(self.webview)
        self.win.show_all()
        log("loading", base_url)
        self.webview.load_uri(base_url)

    def _on_title(self, webview: Any, _pspec: Any) -> None:
        title = (webview.get_title() or "").strip()
        if title:
            self.win.set_title(title)

    def _on_progress(self, webview: Any, _pspec: Any) -> None:
        progress = webview.get_estimated_load_progress()
        if progress >= 1.0 and not getattr(self, "_shown", False):
            self._shown = True
            self.win.set_title("HubLite")

    def _on_load_failed(self, _webview: Any, _event: Any, uri: str, error: Any) -> bool:
        print(f"[hublite] UI failed to load ({uri}): {error.message}", file=sys.stderr, flush=True)
        return False

    def _on_decide_policy(self, _webview: Any, decision: Any, decision_type: Any) -> bool:
        if decision_type == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            action = decision.get_navigation_action()
            uri = action.get_request().get_uri() or ""
            if uri.startswith(self.base_url) or uri in {"about:blank", ""}:
                return False
            if uri.startswith(("http://", "https://")):
                open_external(uri)
                decision.ignore()
                return True
            decision.ignore()
            return True
        if decision_type == WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION:
            uri = decision.get_navigation_action().get_request().get_uri() or ""
            if uri.startswith(("http://", "https://")):
                open_external(uri)
            decision.ignore()
            return True
        return False

    def _on_create(self, _webview: Any, navigation_action: Any) -> Any:
        uri = navigation_action.get_request().get_uri() or ""
        if uri.startswith(("http://", "https://")):
            open_external(uri)
        return None

    def _on_message(self, _manager: Any, js_result: Any) -> None:
        try:
            raw = js_result.get_js_value().to_json(0)
            msg = json.loads(raw)
            msg_id = msg.get("id")
            method = msg.get("method")
            params = msg.get("params") or {}
        except Exception as exc:
            print(f"[hublite] bad bridge message: {exc}", file=sys.stderr, flush=True)
            return
        if method in SYNC_METHODS:
            result = call_method(method, params)
            self._deliver(msg_id, result)
        else:
            if not self._closed:
                self._pool.submit(self._worker, msg_id, method, params)

    def _worker(self, msg_id: Any, method: str, params: dict[str, Any]) -> None:
        if DEBUG:
            log("call", method)
        result = call_method(method, params)
        if DEBUG:
            if result.get("ok"):
                log("done", method)
            else:
                log("failed", method, str((result.get("error") or {}).get("message", ""))[:200])
        GLib.idle_add(self._deliver, msg_id, result)

    def shutdown(self) -> None:
        self._closed = True
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _deliver(self, msg_id: Any, result: dict[str, Any]) -> bool:
        if self._closed:
            return False
        try:
            ok = "true" if result.get("ok") else "false"
            payload = json.dumps(result.get("data") if result.get("ok") else result.get("error"), ensure_ascii=True, default=str)
            script = f"window.__hubliteResolve && window.__hubliteResolve({json.dumps(msg_id)}, {ok}, {payload});"
            self.webview.evaluate_javascript(script, -1, None, None, None, None, None)
        except Exception as exc:
            print(f"[hublite] failed to deliver response: {exc}", file=sys.stderr, flush=True)
        return False


def main() -> None:
    _handle_cli_flags(sys.argv[1:])
    ui_url = os.environ.get("HUBLITE_UI_URL", "").strip()
    server = None
    if ui_url:
        base_url = ui_url if ui_url.endswith("/") else ui_url + "/"
    else:
        server, base_url = start_ui_server()
    app = Gtk.Application(application_id="dev.hublite.app", flags=0)

    def on_activate(a: Gtk.Application) -> None:
        host_ref[0] = Host(a, base_url)

    app.connect("activate", on_activate)

    def on_shutdown(*_args: Any) -> None:
        if host_ref[0] is not None:
            host_ref[0].shutdown()
        if server:
            server.shutdown()

    app.connect("shutdown", on_shutdown)

    def on_signal(*_args: Any) -> None:
        app.quit()

    import signal
    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)

    try:
        app.run([])
    finally:
        if server:
            server.shutdown()


if __name__ == "__main__":
    main()
