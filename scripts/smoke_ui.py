#!/usr/bin/env python3
"""End-to-end smoke test for HubLite's real GTK/WebKit window.

Loads the built Svelte UI, drives it through real DOM clicks and input events,
takes WebKit snapshots, and also exercises local git through the Changes shelf.

Run from the repo root:  python3 scripts/smoke_ui.py
Snapshots are written to $SMOKE_SHOTS (default /tmp/opencode/shots).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
sys.path.insert(0, str(APP_DIR))

# Isolated config/state so the test never touches the real ~/.config/hublite.
TEST_CFG = Path("/tmp/opencode/hublite-smoke-cfg")
shutil.rmtree(TEST_CFG, ignore_errors=True)
os.environ["HUBLITE_CONFIG_DIR"] = str(TEST_CFG)
os.environ.setdefault("HUBLITE_CONFIG_DIR", str(TEST_CFG))

SHOTS = Path(os.environ.get("SMOKE_SHOTS", "/tmp/opencode/shots"))
SHOTS.mkdir(parents=True, exist_ok=True)
for old in SHOTS.glob("smoke-*.png"):
    old.unlink()

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import GLib, Gtk, WebKit2  # noqa: E402

import main as host  # noqa: E402
from hublite import gitops  # noqa: E402

host.DEBUG = True

# ------------------------------------------------------------------ test repo
def git_at(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)
    return proc.stdout.strip()


def make_local_repo() -> str:
    tmp = Path(tempfile.mkdtemp(prefix="hublite-smoke-repo-"))
    subprocess.run(["git", "init", "-q", "-b", "main", str(tmp)], check=True)
    git_at(tmp, "config", "user.email", "smoke@example.com")
    git_at(tmp, "config", "user.name", "Smoke Test")
    (tmp / "README.md").write_text("hello\n")
    git_at(tmp, "add", "README.md")
    git_at(tmp, "commit", "-q", "-m", "initial commit")
    git_at(tmp, "remote", "add", "origin", "https://github.com/sveltejs/svelte.git")
    (tmp / "README.md").write_text("hello\nworld\n")
    (tmp / "notes.txt").write_text("new file\nsecond line\n")
    info = gitops.repo_info(str(tmp))
    return info["path"]


def make_sync_repo() -> tuple[str, Path, Path, Path]:
    """A repo with a local bare origin so fetch/pull/push can be tested end-to-end."""
    base = Path(tempfile.mkdtemp(prefix="hublite-smoke-sync-"))
    bare, seed, work, peer = base / "origin.git", base / "seed", base / "work", base / "peer"
    subprocess.run(["git", "init", "--bare", "-q", "-b", "main", str(bare)], check=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
    git_at(seed, "config", "user.email", "smoke@example.com")
    git_at(seed, "config", "user.name", "Smoke Test")
    (seed / "README.md").write_text("one\n")
    git_at(seed, "add", "README.md")
    git_at(seed, "commit", "-q", "-m", "seed commit")
    git_at(seed, "remote", "add", "origin", str(bare))
    git_at(seed, "push", "-q", "-u", "origin", "main")
    subprocess.run(["git", "clone", "-q", str(bare), str(work)], check=True)
    git_at(work, "config", "user.email", "smoke@example.com")
    git_at(work, "config", "user.name", "Smoke Test")
    # Work is one commit ahead of origin/main.
    (work / "README.md").write_text("one\ntwo\n")
    git_at(work, "commit", "-q", "-am", "work: ahead commit")
    subprocess.run(["git", "clone", "-q", str(bare), str(peer)], check=True)
    git_at(peer, "config", "user.email", "peer@example.com")
    git_at(peer, "config", "user.name", "Peer")
    info = gitops.repo_info(str(work))
    return info["path"], bare, work, peer


REPO_PATH = make_local_repo()
print("local test repo:", REPO_PATH, flush=True)
SYNC_PATH, SYNC_BARE, SYNC_WORK, SYNC_PEER = make_sync_repo()
print("sync test repo:", SYNC_PATH, "bare:", SYNC_BARE, flush=True)

server, base_url = host.start_ui_server()
app = Gtk.Application(application_id="dev.hublite.smoke", flags=0)
wv_ref: list = [None]
passed = 0
failed = 0
failure_notes: list[str] = []


def record(ok: bool, name: str, detail: str = "") -> None:
    global passed, failed
    if ok:
        passed += 1
        print(f"PASS  {name}" + (f" — {detail}" if detail else ""), flush=True)
    else:
        failed += 1
        failure_notes.append(f"{name}: {detail}")
        print(f"FAIL  {name}" + (f" — {detail}" if detail else ""), flush=True)


def git_out(*args: str) -> str:
    return subprocess.run(["git", "-C", REPO_PATH, *args], capture_output=True, text=True).stdout.strip()


def on_activate(a):
    h = host.Host(a, base_url)
    wv_ref[0] = h.webview

    # -------------------------------------------------------------- helpers
    def js_raw(script: str, cb):
        def done(wv, res, _data):
            out = ""
            try:
                val = wv.evaluate_javascript_finish(res)
                if val is not None:
                    out = val.to_string()
            except Exception as exc:
                out = f"__JSERR__{exc}"
            cb(out)
            return False
        wv_ref[0].evaluate_javascript(script, -1, None, None, None, done, None)

    def js_json(script: str, label: str, cb):
        js_raw(f"JSON.stringify((()=>{{ {script} }})())", lambda out: (print(f"[{label}] {out[:900]}", flush=True), cb(out)))

    def wait_cond(label: str, cond: str, cb, timeout: float = 30.0):
        end = time.time() + timeout
        def poll():
            def got(out: str):
                if out == "true":
                    cb()
                    return
                if time.time() > end:
                    record(False, f"wait:{label}", f"timed out; last={out[:200]}")
                    cb()
                    return
                GLib.timeout_add(250, poll)
            js_raw(f"(()=>{{ try {{ return Boolean({cond}); }} catch (e) {{ return false; }} }})()", got)
        poll()

    def click_js(label: str, selector: str, cb, index: int = 0):
        script = f"""(()=>{{ const els=[...document.querySelectorAll({json.dumps(selector)})]; const el=els[{index}]; if(!el) return 'MISSING'; el.click(); return 'clicked '+(el.innerText||el.getAttribute('aria-label')||el.title||'').trim().slice(0,60); }})()"""
        js_raw(script, lambda out: (print(f"[click {label}] {out}", flush=True), cb()))

    def set_input(label: str, selector: str, value: str, cb, event: str = "input", tag: str = "input"):
        proto = "HTMLTextAreaElement" if tag == "textarea" else "HTMLSelectElement" if tag == "select" else "HTMLInputElement"
        script = f"""(()=>{{ const el=document.querySelector({json.dumps(selector)}); if(!el) return 'MISSING'; const set=Object.getOwnPropertyDescriptor(window.{proto}.prototype,'value').set; set.call(el,{json.dumps(value)}); el.dispatchEvent(new Event({json.dumps(event)},{chr(123)}bubbles:true{chr(125)})); return el.value; }})()"""
        js_raw(script, lambda out: (print(f"[set {label}] {out}", flush=True), cb()))

    def snapshot(name: str, cb):
        def done(wv, res, _data):
            try:
                surf = wv.get_snapshot_finish(res)
                path = SHOTS / f"smoke-{name}.png"
                surf.write_to_png(str(path))
                print(f"[snapshot] {path}", flush=True)
            except Exception as exc:
                print(f"[snapshot {name}] ERROR {exc}", flush=True)
            cb()
            return False
        wv_ref[0].get_snapshot(WebKit2.SnapshotRegion.VISIBLE, WebKit2.SnapshotOptions(0), None, done, None)

    def key_window(key: str, cb, **mods):
        mods_js = ",".join(f"{k}Key:true" for k in mods)
        js_raw(f"window.dispatchEvent(new KeyboardEvent('keydown', {{key:{json.dumps(key)}, bubbles:true, cancelable:true{',' + mods_js if mods_js else ''}}})); 'sent';", lambda out: (print(f"[key {key}] {out}", flush=True), cb()))

    # -------------------------------------------------------------- steps
    def step_home(done):
        wait_cond("home loaded", "document.querySelectorAll('.work-card').length >= 3 && document.querySelector('.home-head')", lambda: (
            js_json("""const cards=[...document.querySelectorAll('.repo-card')].map(e=>e.innerText.split('\\n')[0]); return {title:document.title, cards, workLists:document.querySelectorAll('.work-card').length, recents:[...document.querySelectorAll('.repo-item')].map(e=>e.innerText.trim())};""", "home", lambda out: (
                record('"workLists":3' in out, "home dashboard rendered", out[:160]),
                snapshot("01-home", done),
            ))
        ), timeout=40)

    def step_palette(done):
        def on_palette_enter():
            js_raw(
                "(()=>{const i=document.querySelector('.palette-input-row input'); i.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true})); return 'enter';})()",
                lambda out: (print("[palette enter]", out, flush=True), done()),
            )

        def on_palette_items():
            js_json(
                """const items=[...document.querySelectorAll('.palette-item')].map(e=>e.innerText.replace(/\\n+/g,' | ').slice(0,80)); return {items:items.slice(0,5), count:items.length};""",
                "palette",
                lambda out: (
                    record("sveltejs/svelte" in out, "command palette finds owner/repo", out[:220]),
                    snapshot("02-palette", on_palette_enter),
                ),
            )

        def on_palette_open():
            def on_query():
                wait_cond(
                    "palette items",
                    "document.querySelectorAll('.palette-item').length >= 1",
                    on_palette_items,
                    timeout=12,
                )
            set_input("palette query", ".palette-input-row input", "sveltejs/svelte", on_query)

        def open_palette():
            wait_cond("palette open", "document.querySelector('.palette')", on_palette_open, timeout=10)

        key_window("k", open_palette, ctrl=True)

    def step_repo(done):
        def after_readme_img():
            js_raw("(()=>{const r=document.querySelector('.readme-card'); if(r) r.scrollIntoView({block:'center'}); return 'scrolled';})()", lambda o: (print("[scroll readme]", o, flush=True), GLib.timeout_add(500, lambda: (snapshot("03-repo", done), False)[1])))

        def after_readme():
            wait_cond("readme image loaded", "!!(document.querySelector('.readme-card img')?.complete && document.querySelector('.readme-card img')?.naturalWidth > 0)", after_readme_img, timeout=8)

        def after_repo(out):
            record('"hasReadme":true' in out and "sveltejs/svelte" in out and ".github" in out, "repository code tab rendered", out[:260])
            record("raw.githubusercontent.com/sveltejs/svelte/main/" in out, "README relative image rewritten to raw URL", out[:260])
            after_readme()

        wait_cond("repo code view", "document.querySelector('.repo-tabs') && document.querySelector('.entries-card')", lambda: wait_cond("readme rendered", "document.querySelector('.readme-card .markdown') || document.querySelector('.entries-card')", lambda: (
            js_json("""const entries=[...document.querySelectorAll('.entry-row .entry-name')].map(e=>e.textContent); return {title:document.title, heading:document.querySelector('.repo-title-row')?.innerText.replace(/\\n/g,' '), entries:entries.slice(0,8), hasReadme:!!document.querySelector('.readme-card .markdown'), readmeImg:document.querySelector('.readme-card img')?.getAttribute('src'), pictureSrc:document.querySelector('.readme-card source')?.getAttribute('srcset'), tabs:[...document.querySelectorAll('.repo-tabs .tab')].map(e=>e.textContent.trim())};""", "repo", after_repo)
        ), timeout=25), timeout=35)

    def step_browse_dir(done):
        def after_load():
            js_json(
                """return {head:document.querySelector('.entries-card .entries-head')?.innerText.trim(), entries:[...document.querySelectorAll('.entries-card .entry-name')].map(e=>e.textContent).slice(0,5)};""",
                "dir",
                lambda out: (
                    record(".github/workflows" in out or "workflows" in out, "directory browsing works", out[:200]),
                    snapshot("03b-dir", done),
                ),
            )

        def click_folder():
            wait_cond(
                "dir view",
                "document.querySelector('.entries-card .entries-head')?.textContent.includes('.github') && document.querySelectorAll('.entries-card .entry-row').length >= 1",
                after_load,
                timeout=15,
            )

        js_raw(
            """(()=>{const r=[...document.querySelectorAll('.entries-card .entry-row')].find(e=>e.querySelector('.entry-name')?.textContent==='.github'); if(!r) return 'MISSING'; r.click(); return 'clicked .github';})()""",
            lambda out: (print("[click .github]", out, flush=True), click_folder()),
        )

    def step_file_view(done):
        def after_file():
            js_json(
                """return {path:document.querySelector('.file-view-head .file-path')?.textContent, lines:document.querySelectorAll('.code-table tbody tr').length, first:[...document.querySelectorAll('.code-table tbody tr')].slice(0,3).map(r=>r.innerText.replace(/\\s+/g,' ').trim())};""",
                "file-view",
                lambda out: (
                    record('"path":"package.json"' in out and "name" in out, "file contents render", out[:240]),
                    snapshot("03c-file", lambda: js_raw("(()=>{const b=document.querySelector('.file-view-head button'); if(!b) return 'MISSING'; b.click(); return 'clicked back';})()", lambda o: (print("[file back]", o, flush=True), wait_cond("root entries again", "document.querySelectorAll('.entries-card .entry-row').length >= 15", done, timeout=15)))),
                ),
            )

        def click_pkg():
            js_raw(
                """(()=>{const r=[...document.querySelectorAll('.entries-card .entry-row')].find(e=>e.querySelector('.entry-name')?.textContent==='package.json'); if(!r) return 'MISSING'; r.click(); return 'clicked package.json';})()""",
                lambda out: (print("[click package.json]", out, flush=True), wait_cond("file view", "document.querySelector('.file-view-head .file-path')?.textContent === 'package.json' && document.querySelectorAll('.code-table tbody tr').length >= 5", after_file, timeout=15)),
            )

        js_raw(
            "(()=>{const c=document.querySelector('.breadcrumbs .crumb-link'); if(!c) return 'MISSING'; c.click(); return 'clicked root';})()",
            lambda out: (
                print("[click root crumb]", out, flush=True),
                wait_cond("root entries", "[...document.querySelectorAll('.entries-card .entry-row .entry-name')].some(e=>e.textContent === 'package.json')", click_pkg, timeout=15),
            ),
        )

    def step_new_issue(done):
        js_raw(
            """(()=>{const b=[...document.querySelectorAll('button')].find(x=>/New issue/.test(x.textContent)); if(!b) return 'MISSING'; b.click(); return 'clicked new issue';})()""",
            lambda out: (
                print("[click new issue]", out, flush=True),
                wait_cond("new issue modal", "document.querySelector('.modal') && document.querySelector('#new-issue-title') && document.querySelector('#new-issue-body')", lambda: (
                    js_json(
                        """const m=document.querySelector('.modal'); return {title:m.querySelector('h2')?.textContent, sub:m.querySelector('.modal-head .muted')?.textContent, submitDisabled:[...m.querySelectorAll('.modal-foot button')].find(b=>/Create issue/.test(b.textContent))?.disabled};""",
                        "new-issue-modal",
                        lambda o: (
                            record('"title":"New issue"' in o and '"submitDisabled":true' in o, "new issue modal opens with empty-title guard", o[:220]),
                            snapshot("04b-new-issue", lambda: key_window("Escape", lambda: wait_cond("new issue closed", "!document.querySelector('.modal')", done, timeout=8))),
                        ),
                    )
                ), timeout=8),
            ),
        )

    def step_issues(done):
        js_raw("""(()=>{const t=[...document.querySelectorAll('.repo-tabs .tab')].find(e=>/Issues/.test(e.textContent)); if(!t) return 'MISSING'; t.click(); return 'clicked issues';})()""", lambda out: (print("[click issues tab]", out, flush=True), wait_cond("issues list", "document.querySelector('.issues-list .list-row') || (document.querySelector('.panel .empty') && !document.querySelector('.loading-row'))", lambda: (
            js_json("""const rows=[...document.querySelectorAll('.issues-list .list-row')].map(e=>e.querySelector('.row-title')?.textContent||''); return {count:rows.length, first:rows.slice(0,3), active:[...document.querySelectorAll('.repo-tabs .tab.active')].map(e=>e.textContent.trim())};""", "issues", lambda out: (
                record('"active":["Issues"]' in out, "issues tab loaded", out[:240]),
                snapshot("04-issues", done),
            ))
        ), timeout=30)))

    def step_issue_detail(done):
        click_js("first issue", ".issues-list .list-row", lambda: wait_cond("issue detail", "document.querySelector('.issue-view .issue-head') && document.querySelector('.issue-view .comment-card')", lambda: (
            js_json("""return {title:document.querySelector('.issue-view .title-row h1')?.innerText, comments:document.querySelectorAll('.issue-view .comment-card').length, hasCompose:!!document.querySelector('.compose-card textarea'), markdown:document.querySelectorAll('.issue-view .markdown').length};""", "issue-detail", lambda out: (
                record('"hasCompose":true' in out, "issue detail loaded", out[:260]),
                snapshot("05-issue", lambda: click_js("back to issues", ".issue-view .back-link", lambda: wait_cond("issues list again", "document.querySelector('.issues-list .list-row') || document.querySelector('.panel .empty')", done, timeout=15))),
            ))
        ), timeout=30))

    def step_pulls(done):
        js_raw("""(()=>{const t=[...document.querySelectorAll('.repo-tabs .tab')].find(e=>/Pull requests/.test(e.textContent)); if(!t) return 'MISSING'; t.click(); return 'clicked pulls';})()""", lambda out: (print("[click pulls tab]", out, flush=True), wait_cond("pulls list", "document.querySelector('.pulls-list .list-row') || (document.querySelector('.panel .empty') && !document.querySelector('.loading-row'))", lambda: (
            js_json("""const rows=[...document.querySelectorAll('.pulls-list .list-row')].map(e=>e.querySelector('.row-title')?.textContent||''); return {count:rows.length, first:rows.slice(0,3), active:[...document.querySelectorAll('.repo-tabs .tab.active')].map(e=>e.textContent.trim()), hasNewPr:!!([...document.querySelectorAll('button')].find(b=>/New pull request/.test(b.textContent)))};""", "pulls", lambda out: (
                record("Pull requests" in out, "pull requests tab loaded", out[:260]),
                snapshot("06-pulls", done),
            ))
        ), timeout=30)))

    def step_new_pr(done):
        js_raw(
            """(()=>{const b=[...document.querySelectorAll('.pr-toolbar button')].find(x=>/New pull request/.test(x.textContent)); if(!b) return 'MISSING'; b.click(); return 'clicked new pr';})()""",
            lambda out: (
                print("[click new pull request]", out, flush=True),
                wait_cond("new pr modal", "document.querySelector('.modal') && document.querySelector('#pr-title') && document.querySelector('#pr-head')", lambda: (
                    js_json(
                        """const m=document.querySelector('.modal'); return {title:m.querySelector('h2')?.textContent, base:m.querySelector('#pr-base')?.value, head:m.querySelector('#pr-head')?.value, submitDisabled:[...m.querySelectorAll('.modal-foot button')].find(b=>/Create pull request/.test(b.textContent))?.disabled};""",
                        "new-pr-modal",
                        lambda o: (
                            record('"title":"New pull request"' in o and '"submitDisabled":true' in o, "new pull request modal opens with branch pair", o[:240]),
                            snapshot("06b-new-pr", lambda: key_window("Escape", lambda: wait_cond("new pr closed", "!document.querySelector('.modal')", done, timeout=8))),
                        ),
                    )
                ), timeout=8),
            ),
        )

    def step_pr_detail(done):
        click_js("first PR", ".pulls-list .list-row", lambda: wait_cond("PR detail", "document.querySelector('.pr-view .pr-head') && document.querySelector('.pr-tabs')", lambda: wait_cond("PR conversation loaded", "document.querySelector('.pr-view .comment-card')", lambda: (
            js_json("""return {title:document.querySelector('.pr-view .title-row h1')?.innerText, comments:document.querySelectorAll('.pr-view .comment-card').length, sideBoxes:document.querySelectorAll('.pr-view .side-box').length, tabs:[...document.querySelectorAll('.pr-tabs .tab')].map(e=>e.textContent.replace(/\\s+/g,' ').trim())};""", "pr-detail", lambda out: (
                record("Conversation" in out and "Files changed" in out, "pull request detail loaded", out[:260]),
                snapshot("07-pr", done),
            ))
        ), timeout=35), timeout=35))

    def step_pr_files(done):
        js_raw("""(()=>{const t=[...document.querySelectorAll('.pr-tabs .tab')].find(e=>/Files changed/.test(e.textContent)); if(!t) return 'MISSING'; t.click(); return 'clicked files';})()""", lambda out: (print("[click files tab]", out, flush=True), wait_cond("PR files", "document.querySelectorAll('.file-card').length >= 1", lambda: (
            js_json("""return {files:document.querySelectorAll('.file-card').length, diffs:document.querySelectorAll('.file-card .diff-table').length, diffLines:document.querySelectorAll('.file-card .diff-table tbody tr').length, navItems:document.querySelectorAll('.file-nav-item').length};""", "pr-files", lambda out: (
                record("diffs" in out, "files changed view rendered", out[:240]),
                snapshot("08-pr-files", done),
            ))
        ), timeout=20)))

    def step_settings(done):
        click_js("avatar settings", ".avatar-btn", lambda: wait_cond("settings modal", "document.querySelector('.modal') && /GitHub account/i.test(document.querySelector('.modal').textContent)", lambda: (
            js_json("""const m=document.querySelector('.modal'); return {title:m.querySelector('h2')?.textContent, sections:[...m.querySelectorAll('.section-title')].map(e=>e.textContent.trim()), hasTokenInput:!!m.querySelector('.token-input'), account:m.querySelector('.account-card')?.innerText.replace(/\\n+/g,' | ')};""", "settings", lambda out: (
                record('"hasTokenInput":true' in out and "GitHub account" in out, "settings modal rendered", out[:280]),
                snapshot("09-settings", lambda: key_window("Escape", lambda: wait_cond("settings closed", "!document.querySelector('.modal')", done, timeout=8))),
            ))
        ), timeout=8))

    def step_add_repo(done):
        click_js("sidebar add", ".add-btn", lambda: wait_cond("add repo modal", "document.querySelector('.modal') && /Add a repository/.test(document.querySelector('.modal').innerText)", lambda: wait_cond("my repos loaded", "document.querySelectorAll('.modal .repo-row').length >= 1 && !document.querySelector('.modal .skeleton')", lambda: (
            js_json("""const rows=[...document.querySelectorAll('.modal .repo-row')].map(e=>e.innerText.split('\\n')[0]); return {count:rows.length, first:rows.slice(0,4)};""", "add-repo", lambda out: (
                record("count" in out and '"count":0' not in out, "add repository modal lists repos", out[:240]),
                snapshot("10-add-repo", lambda: key_window("Escape", lambda: wait_cond("add repo closed", "!document.querySelector('.modal')", done, timeout=8))),
            ))
        ), timeout=25), timeout=8))

    def click_local_item(path: str, cb):
        js_raw(
            f"""(()=>{{const b=[...document.querySelectorAll('.local-item')].find(e=>e.title==={json.dumps(path)}); if(!b) return 'MISSING'; b.click(); return 'clicked '+b.innerText.replace(/\\n+/g,' ').trim();}})()""",
            lambda out: (print("[click local item]", out, flush=True), cb()),
        )

    def step_open_local(done):
        wait_cond("local clone listed", "document.querySelectorAll('.local-item').length >= 2", lambda: click_local_item(REPO_PATH, lambda: wait_cond("changes shelf", "document.querySelector('.shelf') && document.querySelectorAll('.shelf .file-row').length >= 2", lambda: (
            js_json("""return {rows:[...document.querySelectorAll('.shelf .file-row')].map(e=>e.innerText.replace(/\\n+/g,' ').trim()), sections:[...document.querySelectorAll('.shelf .section-toggle')].map(e=>e.textContent.trim()), branch:document.querySelector('.shelf .branch-select')?.value, prBtn:!!document.querySelector('.shelf .pr-btn')};""", "shelf", lambda out: (
                record('"branch":"main"' in out and '"prBtn":true' in out and "Changes 2" in out, "local changes shelf loaded", out[:300]),
                snapshot("11-shelf", done),
            ))
        ), timeout=25)), timeout=20)

    def step_shelf_diff(done):
        click_js("first changed file", ".shelf .file-row", lambda: wait_cond("shelf diff", "document.querySelector('.shelf .diff-col .diff-table') || document.querySelector('.shelf .diff-note')", lambda: (
            js_json("""return {rows:document.querySelectorAll('.shelf .diff-col .diff-table tbody tr').length, header:document.querySelector('.shelf .diff-head')?.innerText.replace(/\\n+/g,' | ')};""", "shelf-diff", lambda out: (
                record("rows" in out, "file diff shown in shelf", out[:260]),
                snapshot("12-shelf-diff", done),
            ))
        ), timeout=12))

    def step_shelf_line_stage(done):
        def after_pick():
            def click_stage():
                def after_apply():
                    def verify():
                        cached = git_out("diff", "--cached")
                        record("+world" in cached, "staged one line via shelf", cached[:160])
                        js_json("""return {sections:[...document.querySelectorAll('.shelf .section-toggle')].map(e=>e.textContent.trim()), picked:document.querySelectorAll('.shelf .line-pick.picked').length};""", "line-stage", lambda out: snapshot("12b-shelf-line-staged", done))
                    wait_cond("line stage applied", "[...document.querySelectorAll('.shelf .section-toggle')].some(e=>/Staged changes/.test(e.textContent))", lambda: GLib.timeout_add(300, lambda: (verify(), False)[1]), timeout=12)
                js_raw("""(()=>{const b=document.querySelector('.shelf .select-bar .btn-primary'); if(!b) return 'MISSING'; b.click(); return b.innerText.trim();})()""", lambda out: (print("[click stage lines]", out, flush=True), after_apply()))
            wait_cond("selected line bar", "document.querySelector('.shelf .select-bar .btn-primary') && /Stage 1 line/.test(document.querySelector('.shelf .select-bar .btn-primary').textContent)", click_stage, timeout=8)
        click_js("first diff line pick", ".shelf .line-pick", after_pick)

    def step_shelf_hunk_unstage(done):
        def after_click():
            def verify():
                record(git_out("diff", "--cached") == "" and "+world" in git_out("diff"), "unstaged hunk via shelf")
                js_json("""return {sections:[...document.querySelectorAll('.shelf .section-toggle')].map(e=>e.textContent.trim()), hunkBtn:document.querySelector('.shelf .hunk-btn')?.textContent.trim()};""", "hunk-unstage", lambda out: snapshot("12c-shelf-hunk-unstaged", done))
            wait_cond("staged hunk removed", "![...document.querySelectorAll('.shelf .section-toggle')].some(e=>/Staged changes/.test(e.textContent))", lambda: GLib.timeout_add(300, lambda: (verify(), False)[1]), timeout=12)
        def click_hunk():
            js_raw("""(()=>{const b=document.querySelector('.shelf .hunk-btn'); if(!b) return 'MISSING'; b.click(); return b.textContent.trim();})()""", lambda out: (print("[click unstage hunk]", out, flush=True), after_click()))
        wait_cond("staged diff hunk button", "document.querySelector('.shelf .hunk-btn') && /Unstage hunk/.test(document.querySelector('.shelf .hunk-btn').textContent)", click_hunk, timeout=12)

    def step_stage_one(done):
        js_raw("""(()=>{const r=[...document.querySelectorAll('.shelf .file-row')].find(e=>e.querySelector('.fname')?.textContent==='README.md' && /Changes/.test(e.closest('.file-section')?.querySelector('.section-toggle')?.textContent||'')); if(!r) return 'MISSING'; const b=r.querySelector('.row-action'); if(!b) return 'MISSING'; b.click(); return 'stage README.md';})()""", lambda out: (print("[stage README]", out, flush=True), wait_cond("staged section appears", "[...document.querySelectorAll('.shelf .section-toggle')].some(e=>/Staged changes/.test(e.textContent))", lambda: (
            js_json("""return {sections:[...document.querySelectorAll('.shelf .section-toggle')].map(e=>e.textContent.trim()), gitStatus:null};""", "after-stage", lambda out: (
                record("Staged changes" in out, "staged one file via shelf", out[:220]),
                snapshot("13-shelf-staged", done),
            ))
        ), timeout=12)))

    def step_commit_one(done):
        set_input("commit message", "#commit-message", "smoke: commit from UI", lambda: (
            GLib.timeout_add(250, lambda: (
                click_js("commit button", ".shelf .commit-foot .btn-primary", lambda: wait_cond("first commit applied", "![...document.querySelectorAll('.shelf .section-toggle')].some(e=>/Staged changes/.test(e.textContent))", lambda: (
                    record(git_out("log", "-1", "--pretty=%s") == "smoke: commit from UI", "commit from shelf created commit", git_out("log", "--oneline", "-3")),
                    snapshot("14-shelf-after-commit", done),
                ), timeout=15)),
                False,
            )[1])
        ), tag="textarea")

    def step_stage_all(done):
        click_js("stage all", '.shelf button[aria-label="Stage all"]', lambda: wait_cond("all staged", "document.querySelectorAll('.shelf .section-toggle').length === 1 && /Staged changes/.test(document.querySelector('.shelf .section-toggle').textContent)", lambda: (
            js_json("""return {sections:[...document.querySelectorAll('.shelf .section-toggle')].map(e=>e.textContent.trim())};""", "after-stage-all", lambda out: (
                record("Staged" in out, "stage all worked", out[:180]),
                done(),
            ))
        ), timeout=12))

    def step_commit_two(done):
        set_input("commit message 2", "#commit-message", "smoke: second commit", lambda: (
            GLib.timeout_add(250, lambda: (
                click_js("commit button 2", ".shelf .commit-foot .btn-primary", lambda: wait_cond("clean tree in UI", "document.querySelector('.shelf .clean-state')", lambda: (
                    js_json("""return {clean:document.querySelector('.shelf .clean-state')?.innerText.replace(/\\n+/g,' | '), log:null};""", "clean", lambda out: (
                        record(git_out("status", "--porcelain") == "" and git_out("log", "-1", "--pretty=%s") == "smoke: second commit", "second commit left a clean tree", git_out("log", "--oneline", "-3")),
                        snapshot("15-shelf-clean", done),
                    ))
                ), timeout=15)),
                False,
            )[1])
        ), tag="textarea")

    def step_discard(done):
        discard_file = Path(REPO_PATH) / "discard-me.txt"
        discard_file.write_text("throw away\n")

        def click_discard():
            def after_confirm_click():
                def verify():
                    record(not discard_file.exists() and git_out("status", "--porcelain") == "", "discard untracked file via shelf")
                    js_json("""return {clean:document.querySelector('.shelf .clean-state')?.innerText.replace(/\\n+/g,' | ').slice(0,80), confirm:!!document.querySelector('.shelf .confirm-bar')};""", "discard", lambda out: snapshot("15b-shelf-discarded", done))
                wait_cond("discard applied", "document.querySelector('.shelf .clean-state') && !document.querySelector('.shelf .confirm-bar')", lambda: GLib.timeout_add(300, lambda: (verify(), False)[1]), timeout=12)
            def after_confirm(out):
                js_json("""return {text:document.querySelector('.shelf .confirm-bar')?.innerText.replace(/\\n+/g,' | ').slice(0,120)};""", "discard-confirm", lambda o: snapshot("15a-shelf-discard-confirm", lambda: js_raw("""(()=>{const b=document.querySelector('.shelf .confirm-bar .btn-danger'); if(!b) return 'MISSING'; b.click(); return 'clicked discard';})()""", lambda o2: (print("[confirm discard]", o2, flush=True), after_confirm_click()))))
            wait_cond("discard confirm bar", "document.querySelector('.shelf .confirm-bar .btn-danger')", lambda: js_raw("(()=>{const b=document.querySelector('.shelf .confirm-bar'); return b ? b.innerText.replace(/\\n+/g,' | ').slice(0,120) : 'MISSING';})()", after_confirm), timeout=8)

        def refresh():
            wait_cond("discard row visible", "[...document.querySelectorAll('.shelf .file-row .fname')].some(e=>e.textContent==='discard-me.txt')", lambda: js_raw("""(()=>{const r=[...document.querySelectorAll('.shelf .file-row')].find(e=>e.querySelector('.fname')?.textContent==='discard-me.txt'); if(!r) return 'MISSING'; const b=r.querySelector('.discard-action'); if(!b) return 'MISSING BTN'; b.click(); return 'clicked discard action';})()""", lambda out: (print("[click discard]", out, flush=True), click_discard())), timeout=12)

        js_raw("""(()=>{const b=document.querySelector('.shelf button[aria-label="Refresh changes"]'); if(!b) return 'MISSING'; b.click(); return 'refreshed';})()""", lambda out: (print("[refresh shelf]", out, flush=True), refresh()))

    def step_branch(done):
        def after_switch(out):
            record(
                git_out("branch", "--show-current") == "smoke-branch",
                "created and switched branch from shelf",
                git_out("branch", "--show-current"),
            )
            snapshot("16-shelf-branch", done)

        def create_branch():
            def after_click(out):
                print("[create branch]", out, flush=True)
                wait_cond(
                    "branch switched",
                    "document.querySelector('.shelf .branch-select')?.value === 'smoke-branch'",
                    lambda: after_switch(""),
                    timeout=15,
                )

            js_raw(
                """(()=>{const b=[...document.querySelectorAll('.shelf .new-branch-row button')].find(x=>/Create/.test(x.textContent)); if(!b) return 'MISSING'; b.click(); return 'clicked create';})()""",
                after_click,
            )

        def set_branch_name():
            set_input("new branch name", ".shelf .branch-input", "smoke-branch", lambda: GLib.timeout_add(200, lambda: (create_branch(), False)[1]), tag="input", event="input")

        def on_select_change():
            wait_cond("branch input shown", "document.querySelector('.shelf .branch-input')", set_branch_name, timeout=8)

        set_input("branch select new", ".shelf .branch-select", "__new__", on_select_change, event="change", tag="select")

    def step_close_shelf(done):
        click_js("close shelf", ".shelf-head button", lambda: wait_cond("shelf closed", "!document.querySelector('.shelf')", done, timeout=8))

    def step_local_view(done):
        def after_open():
            wait_cond(
                "local view loaded",
                "!document.querySelector('.shelf') && document.querySelector('.local-page') && document.querySelector('.local-page .branch-select')?.value === 'main' && document.querySelector('.local-page .aheadbehind')",
                lambda: js_json(
                    """return {heading:document.querySelector('.local-head h1')?.textContent, notice:document.querySelector('.local-page .notice-box')?.innerText.replace(/\\n+/g,' ').slice(0,120), ahead:[...document.querySelectorAll('.local-page .aheadbehind')].map(e=>e.innerText.trim()), branch:document.querySelector('.local-page .branch-select')?.value};""",
                    "local-view",
                    lambda out: (
                        record('"ahead":["1"]' in out and "work" in out, "local-only repository view with ahead status", out[:260]),
                        snapshot("18-local-view", done),
                    ),
                ),
                timeout=25,
            )

        click_local_item(SYNC_PATH, after_open)

    def step_push(done):
        expected = git_at(SYNC_WORK, "rev-parse", "HEAD")

        def after_push():
            def after_ahead_cleared():
                ok = git_at(SYNC_BARE, "rev-parse", "main") == expected
                record(ok, "push from local view updates the remote", f"origin main = {git_at(SYNC_BARE, 'rev-parse', 'main')[:9]}")
                snapshot("19-local-pushed", done)

            wait_cond("ahead cleared", "!document.querySelector('.local-page .aheadbehind')", after_ahead_cleared, timeout=15)

        js_raw(
            """(()=>{const b=document.querySelector('.local-page button[title="Push current branch to origin"]'); if(!b) return 'MISSING'; b.click(); return 'clicked push';})()""",
            lambda out: (print("[click push]", out, flush=True), wait_cond("pushed toast", "[...document.querySelectorAll('.toast')].some(e=>/Pushed to remote/.test(e.textContent))", after_push, timeout=20)),
        )

    def step_fetch_pull(done):
        # Peer pulls work's pushed commit, adds a file, and pushes.
        git_at(SYNC_PEER, "pull", "-q", "--ff-only")
        (SYNC_PEER / "peer.txt").write_text("from peer\n")
        git_at(SYNC_PEER, "add", "peer.txt")
        git_at(SYNC_PEER, "commit", "-q", "-m", "peer: add peer file")
        git_at(SYNC_PEER, "push", "-q", "origin", "main")
        peer_head = git_at(SYNC_PEER, "rev-parse", "HEAD")

        def after_pull():
            def check_pulled():
                head = git_at(SYNC_WORK, "rev-parse", "HEAD")
                has_file = (SYNC_WORK / "peer.txt").is_file()
                record(
                    head == peer_head and has_file and git_at(SYNC_WORK, "status", "--porcelain") == "",
                    "pull from local view fast-forwards the working copy",
                    f"HEAD {head[:9]} == peer {peer_head[:9]}, peer.txt={has_file}",
                )
                snapshot("21-local-synced", done)

            wait_cond(
                "fast-forward applied",
                "document.querySelector('.local-page .clean-state') && !document.querySelector('.local-page .aheadbehind')",
                check_pulled,
                timeout=15,
            )

        def click_pull():
            js_raw(
                """(()=>{const b=document.querySelector('.local-page button[title="Pull with fast-forward only"]'); if(!b) return 'MISSING'; b.click(); return 'clicked pull';})()""",
                lambda out: (
                    print("[click pull]", out, flush=True),
                    wait_cond("pulled toast", "[...document.querySelectorAll('.toast')].some(e=>/Pulled latest changes/.test(e.textContent))", after_pull, timeout=20),
                ),
            )

        def after_fetch():
            js_json(
                """return {behind:document.querySelector('.local-page .aheadbehind.behind')?.textContent.trim(), toast:[...document.querySelectorAll('.toast')].map(e=>e.innerText.trim()).slice(-2)};""",
                "after-fetch",
                lambda out: (
                    record('"behind":"1"' in out, "fetch updates behind count", out[:200]),
                    snapshot("20-local-fetched", click_pull),
                ),
            )

        js_raw(
            """(()=>{const b=document.querySelector('.local-page button[title="Fetch from origin"]'); if(!b) return 'MISSING'; b.click(); return 'clicked fetch';})()""",
            lambda out: (
                print("[click fetch]", out, flush=True),
                wait_cond("fetched toast", "[...document.querySelectorAll('.toast')].some(e=>/Fetched from remote/.test(e.textContent))", lambda: wait_cond("behind indicator", "(document.querySelector('.local-page .aheadbehind.behind')?.textContent || '').trim() === '1'", after_fetch, timeout=15), timeout=20),
            ),
        )

    def step_theme(done):
        click_js("theme toggle", 'button[title*="Switch to light theme"]', lambda: wait_cond("light theme", "document.documentElement.dataset.theme === 'light'", lambda: (
            js_json("""return {theme:document.documentElement.dataset.theme, bg:getComputedStyle(document.body).backgroundColor};""", "theme", lambda out: (
                record('"theme":"light"' in out, "light theme applied", out[:160]),
                snapshot("17-light-theme", lambda: click_js("theme toggle back", 'button[title*="Switch to dark theme"]', lambda: wait_cond("dark theme", "document.documentElement.dataset.theme === 'dark'", done, timeout=8))),
            ))
        ), timeout=8))

    steps = [
        ("home", step_home),
        ("palette", step_palette),
        ("repo", step_repo),
        ("browse dir", step_browse_dir),
        ("file view", step_file_view),
        ("issues", step_issues),
        ("new issue modal", step_new_issue),
        ("issue detail", step_issue_detail),
        ("pulls", step_pulls),
        ("new pr modal", step_new_pr),
        ("pr detail", step_pr_detail),
        ("pr files", step_pr_files),
        ("settings", step_settings),
        ("add repo", step_add_repo),
        ("local shelf", step_open_local),
        ("shelf diff", step_shelf_diff),
        ("shelf line stage", step_shelf_line_stage),
        ("shelf hunk unstage", step_shelf_hunk_unstage),
        ("stage one", step_stage_one),
        ("commit one", step_commit_one),
        ("stage all", step_stage_all),
        ("commit two", step_commit_two),
        ("discard", step_discard),
        ("branch", step_branch),
        ("close shelf", step_close_shelf),
        ("local view", step_local_view),
        ("push", step_push),
        ("fetch and pull", step_fetch_pull),
        ("theme", step_theme),
    ]

    def finish():
        print(f"\nSMOKE RESULT: {passed} passed, {failed} failed", flush=True)
        for note in failure_notes:
            print("  -", note, flush=True)
        print("LOCAL REPO:", REPO_PATH, flush=True)
        app.quit()

    def run_step(index: int):
        if index >= len(steps):
            finish()
            return
        name, fn = steps[index]
        print(f"\n--- {name}", flush=True)
        called = {"done": False}
        def done():
            if called["done"]:
                return
            called["done"] = True
            GLib.timeout_add(250, lambda: (run_step(index + 1), False)[1])
        def timeout_guard():
            if not called["done"]:
                record(False, f"step timeout: {name}")
                done()
            return False
        GLib.timeout_add_seconds(90, timeout_guard)
        try:
            fn(done)
        except Exception as exc:
            record(False, f"step exception: {name}", str(exc))
            done()

    # Give the webview a moment to start loading before the first poll.
    GLib.timeout_add(1200, lambda: (run_step(0), False)[1])


def on_shutdown(*_):
    server.shutdown()


app.connect("activate", on_activate)
app.connect("shutdown", on_shutdown)
GLib.timeout_add_seconds(240, lambda: (print("GLOBAL TIMEOUT", flush=True), app.quit(), False)[2])
app.run([])
sys.exit(1 if failed else 0)
