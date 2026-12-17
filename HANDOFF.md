# HubLite — AI Agent Handoff Prompt

You are taking over **HubLite**, a lightweight native-feeling GitHub desktop client for Linux. Read this whole prompt first, then inspect the repo before editing. The previous agent built a verified MVP; your job is to add the next wave of features and optimize the core without sacrificing what makes HubLite useful: **fast startup, low memory, low install weight, and a github.com-like layout**.

## Project snapshot

- Path: `/home/hank-tan/Projects/hublite`
- Git: initialized, branch `main`, baseline commit `5e1bc1b` ("Initial HubLite MVP: Svelte UI with GTK/WebKit Python host"), plus this `HANDOFF.md`.
- Frontend: Svelte 5 (runes) + TypeScript + Vite 8 + `@lucide/svelte`, `marked`, `DOMPurify`. Built with Bun. TypeScript is pinned to `^6` because `svelte-check` rejected TS 7.
- Host/backend: Python 3.14, `gi` (GTK 3.24 / WebKit2 4.1), `requests`, `keyring`. No compile step. System `git` CLI drives local Git.
- Machine tested: Ubuntu 26.04.1 LTS, Wayland session with XWayland (`DISPLAY=:0`, `WAYLAND_DISPLAY=wayland-0`), uid 1000, no passwordless sudo. `gh` is authenticated as `tanhank`.
- Why not Tauri: Tauri 2 + Svelte was the original preference, but Tauri dev packages were missing and installing them needs sudo password. The working equivalent is a custom Svelte SPA served from a random `127.0.0.1` port inside a GTK3/WebKit2 window with a JSON bridge. Do **not** pivot to Electron/React/heavy stacks.
- Current size: ~7,650 lines total. `ui/dist` is ~380 KB (JS ~313 KB, CSS ~59 KB). `ui/node_modules` is dev-only.

## Non-negotiable invariants

1. **Never embed, wrap, or navigate to github.com in the WebView.** The UI is custom Svelte; data comes from the GitHub REST API and local `git`. External links open via `xdg-open`.
2. **The GitHub token never reaches the frontend.** Only the Python host reads/writes it. Auth order: `HUBLITE_TOKEN` env → HubLite keyring entry (`service="hublite"`, `account="github-token"`) → `gh auth token`.
3. **Git operations use argument arrays, never shell strings**, with per-repo locks and a temporary `GIT_ASKPASS` helper that receives the token through an environment variable. Never put tokens in argv, remotes, or logs.
4. **Strict CSP** in `ui/index.html`: `default-src 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; font-src 'self' data:; base-uri 'none'; form-action 'none'`. Don't break it or add inline scripts/CDNs. Sanitize Markdown through DOMPurify.
5. **Keep it lightweight.** Prefer no new runtime dependencies, no language rewrites, small bundle, no background daemons. Measure performance claims before/after (startup to interactive, RSS of Python host + WebKit processes, bundle sizes).
6. **State/config isolation:** respect `HUBLITE_CONFIG_DIR` (tests set it to `/tmp/opencode/hublite-smoke-cfg`). Never write to the real `~/.config/hublite`, real keyring, or remote GitHub data during tests.
7. **Linux/GTK first.** Keep the UI serving offline from the bundled `dist` (the only network calls are GitHub API requests and images in Markdown).
8. Read `README.md` and existing code before changing patterns; use Svelte 5 runes consistently, keep styling in `ui/src/app.css` design tokens/classes.

## Architecture

```
app/main.py            (413 L) GTK/WebKit host, static server, JS↔Python bridge dispatch
app/hublite/github.py  GitHub REST client, bounded ETag cache, retries, parallel home(), normalizers
app/hublite/gitops.py  local git operations via subprocess, NUL-safe status, partial staging, discard
app/hublite/auth.py    token discovery/keyring/gh fallback
app/hublite/state.py   JSON state at ~/.config/hublite/state.json; locked in-memory mutations
tests/                 backend unit tests (diffparse, gitops, github fake server, state)
app/hublite/diffparse.py unified diff/patch → hunks/lines; no-newline/CRLF handling, patch reconstruction, reverse diff
ui/index.html          strict CSP, mounts /src/main.ts
ui/src/App.svelte      (193 L) shell, routing, modals/shelf, global keyboard shortcuts
ui/src/app.css         (316 L) tokens + global component/classes + diff table styles
ui/src/lib/app.svelte.ts (299 L) reactive app state, route/history, shelf/modal/toasts, bootstrap
ui/src/lib/bridge.ts   bridge client: window.webkit.messageHandlers.hublite.postMessage
ui/src/lib/types.ts    (297 L) shared TS payload types
ui/src/lib/format.ts   timeAgo/compactNumber/repoHue helpers
ui/src/lib/components/ 19 components (ChangesPanel 605, PullDetail 571, CommandPalette 272, ...)
ui/src/lib/views/      Home (274), RepoView (486), LocalView (95)
scripts/smoke_ui.py    (647 L) real GTK/WebKit E2E smoke test with DOM automation + snapshots
run.sh                 builds ui/dist if missing, launches app/main.py
assets/hublite.svg     app icon
packaging/dev.hublite.app.desktop  installed to ~/.local/share/applications/
```

### Bridge protocol

- JS `call(method, params)` sends `{id, method, params}` through `window.webkit.messageHandlers.hublite.postMessage`.
- Python `Host._on_message` dispatches:
  - `dialog.pick_folder` is synchronous on the GTK main thread.
  - Everything else runs in a daemon thread; result delivered with `GLib.idle_add` → `window.__hubliteResolve(id, ok, payload)`.
- Errors are normalized to `{message, status, kind}` (`ApiError` in `github.py`, `GitError` in `gitops.py`); unexpected exceptions return `kind: "internal"` and print traceback.
- Registered methods are in `app/main.py: METHODS`. Add both a backend method and a typed UI call when extending the bridge.

### Backend details / current behavior

- `github.py`: `API = "https://api.github.com"`, overridable with `HUBLITE_API_BASE` or `GitHub(base_url=...)`. Bounded LRU cache (entry + byte caps) with ETag/If-None-Match revalidation; GETs retry network errors/5xx with short backoff; errors map to `auth`/`not_found`/`rate_limit`/`server`/`api`. `GitHub.home()` runs the three searches and `/user/repos` in parallel and also returns the normalized `user`; `home.load` returns fresh `bootstrap` data so the UI does not call `app.bootstrap` twice.
- `github.py` hardcoded endpoints: issues list (`per_page=50`), issue detail + comments (`per_page=100`), PR list (`per_page=50`), PR files (`per_page=100`), PR reviews/comments (`per_page=100`), check-runs (`per_page=100`), branches (`per_page=100`), my repos (`per_page=100`), search repos (`per_page=12`).
- `gitops.py`: `validate_path()` uses a bounded path/stat cache (cleared by `clear_path_cache()`). `status()` parses `git status --porcelain=v2 --branch -z --untracked-files=all`. `diff_file()` uses explicit `a/`/`b/` prefixes and truncates on line boundaries. `stage_lines`/`unstage_lines` rebuild a patch from selected hunk/line indexes and apply with `git apply --cached` (unstage reverses the diff). `discard` deletes untracked files and restores tracked files from the index. No commit log/stash/tags/remotes management/conflict resolution yet. `pull` is `--ff-only`; `checkout_pr` hardcodes `origin` and branch `pr-<number>`. `_locks` is `dict[str, threading.Lock]`.
- `state.py`: `load()` reads JSON from disk each time; `remember_repo`/`add_local` do read-modify-write outside a single locked critical section (two concurrent bridge calls can lose updates). Writes are atomic via tmp + `os.replace`.
- `auth.py`: `_load` runs keyring lookup and potentially `gh auth token` (subprocess timeout 12 s) on first token access, synchronous in whichever bridge worker first asks. No token validation caching beyond `github.user()` 60 s cache.
- `diffparse.py`: parses hunk headers/lines (bounded by old/new counts), records `no_newline` on lines including the final context line, preserves CRLF via `split("\n")`, and exposes `build_patch` (unselected deletions become context, unselected additions are dropped) and `reverse_diff` for unstaging.
- `app/main.py`: `bootstrap()` calls `github.user()` (network on startup when authenticated) and returns version/user/hasToken/tokenSource/authError/recent/locals. `Host` connects window title/load progress, routes external navigations to `xdg-open`, blocks new windows. `host_ref` keeps Host alive. `window_ref` is used for file dialog parent.
- UI startup sequence: `App.onMount` → `bootstrapApp()` → `app.bootstrap`; Home mounts and calls `home.load`, then calls `refreshBootstrap()` after loading (logs showed `app.bootstrap` called twice at startup). Auth errors surface in welcome screen and sidebar.
- Route state is in-memory only (no URL/deep links/persistence across restart): `home`, `repo` (owner, repo, tab, optional path/branch/issue/pull), `local` (path, label). History max 60.
- UI features already present: home work lists, repo code browser (dirs/files/README with relative URL rewriting for img/srcset/source/link), branch switcher, issues list/detail + create/comment/close/reopen, PR list/detail with conversation/files/checks/review/merge/create/checkout, local changes shelf & full-page LocalView, file-level stage/unstage/commit/amend/branch create/switch/fetch/pull/push, Ctrl+K palette (actions, recent, locals, owner/repo jump, debounced repo search), light/dark theme, toasts, keyboard shortcuts.
- Verified pitfalls already fixed: diff table `table-layout: auto` (was fixed-width equal thirds due to hunk row `colspan=3`); sidebar local item for local-only repos navigates to `LocalView` without a covering shelf; README `<source srcset>` rewritten; auth-missing/invalid welcome states verified.

## Commands

```bash
cd /home/hank-tan/Projects/hublite
./run.sh                     # launch (builds ui/dist with bun if missing)
./run.sh --build             # force rebuild then launch
cd ui && bun run check       # svelte-check (must be 0 errors, 0 warnings)
cd ui && bun run build       # Vite build to ui/dist
HUBLITE_DEBUG=1 ./run.sh     # bridge/HTTP logs + dev extras
timeout 280s python3 -u scripts/smoke_ui.py   # E2E; ~2–3 min; expect all PASS
```

- Smoke test hits the live GitHub API **read-only** for public repos (through `gh` token) and mutates only temp local repos/bare remotes under `/tmp`. Snapshots go to `/tmp/opencode/shots` (default `$SMOKE_SHOTS`). Last run: **27 passed, 0 failed**.
- Smoke quirks:
  - GTK needs real display env; it runs through `DISPLAY=:0`, Wayland present.
  - `wait_cond` JS expression must evaluate to exactly `"true"`.
  - `innerText` reflects CSS `text-transform: uppercase`; use `textContent` + case-insensitive regex for labels like "GITHUB ACCOUNT".
  - Synthetic KeyboardEvent needs `ctrlKey: true` / `altKey: true`, not `ctrl`.
  - Native `Gtk.FileChooserDialog` (`dialog.pick_folder`) can't be automated headlessly; clone/open-folder dialogs remain manually unverified.
  - `scripts/smoke_ui.py` runs module-level setup and sequential callbacks; preserve snapshot ordering or update expected step list when adding steps.
- Earlier an intermittent `free(): corrupted unsorted chunks` appeared on exit in a debug probe; not seen in recent smoke/launch runs after adding `host_ref`. If you touch WebKit teardown, re-test clean exit.
- `/tmp/opencode/ui_auth_probe.py` was used to verify no-token and invalid-token screens; it is outside the repo and ephemeral — consider adding a proper auth-state test under `scripts/` if useful.

## Current known gaps / limitations

- Staging is file-level only; no hunk/line staging or discarding.
- No commit history/log view, no undo/reset, no stash, no tags, no remote management, no branch delete/rename, no conflict resolution UI.
- `checkout_pr` only handles `origin`; branch-name collision for `pr-<n>` not handled beyond raw git error.
- No pagination for issues/PRs/files/branches/comments; fixed 50–100 caps; no "Load more".
- No ETag/conditional requests, retries/backoff, rate-limit surfacing, offline behavior, or persistent cache. Cold start blocks boot spinner on `/user`.
- `github.home()` makes five sequential API calls; UI triggers a second `app.bootstrap` after home loads.
- `state` read-modify-write not atomic across concurrent calls.
- `gitops` spawns redundant `git rev-parse` subprocesses; status parser isn't NUL-delimited (`-z`) so odd filenames (newlines/tabs) can break; diff truncation can cut mid-line or mid-patch.
- Large files/large diffs render all lines in DOM; no virtualization or code folding; Markdown images no lazy/error handling beyond URL rewrite.
- No PR commit list, review-comment threads, inline diff comments, draft toggle/ready-for-review, reopen PR, edit issue/PR metadata (labels/assignees/milestone), notifications inbox, releases/tags UI, or global issue/PR search.
- No live write testing against GitHub: `issue.create`, `issue.comment`, `issue.set_state`, `pull.create`, `pull.comment`, `pull.review`, `pull.merge`, token save are implemented but only UI/modal-tested. Add a mock API server mode for tests instead of mutating real GitHub data.
- No Python unit tests in repo yet.
- Packaging is minimal (desktop file with absolute paths, no installer/uninstaller).

## Recommended roadmap (do in this order unless user asks otherwise)

### Phase 1 — Core correctness, speed, and testability

1. **Add backend unit tests first** (`tests/`, stdlib `unittest` or `pytest` if available):
   - `diffparse`: normal hunks, additions-only/deletions-only, missing trailing newline (\ No newline at end of file), binary, renames, CRLF, quoted paths, huge input.
   - `gitops`: temp repos for status (including renames, untracked, unmerged), stage/unstage/commit, branches, diff, sync against bare origin.
   - `github`: normalize/error mapping, cache behavior, auth header handling. Add an API-base override (e.g. `HUBLITE_API_BASE` or `GitHub(base_url=...)`) so tests can run against an in-process fake GitHub REST server (use `http.server`) and cover write endpoints, 403 rate-limit, 422/404 messages, pagination, and conditional requests without touching github.com.
2. **Diff/patch core**: handle `\ No newline` markers, preserve CRLF, reconstruct per-hunk and per-line patches, parse `--unified=0` if needed, truncate on line boundaries with explicit `truncated` handling. This unlocks hunk/line staging.
3. **Git backend hardening/perf**:
   - Replace per-call `validate_path` `rev-parse` with a small bounded cache (path/mtime/inode-aware or explicit invalidation), and batch/avoid extra `git status` calls inside `commit`/`push` where safe.
   - Parse `git status --porcelain=v2 -z --branch` and `git diff -z`/`-c core.quotePath=false` safely for spaces/newlines/renames.
   - Make `state.py` updates atomic under one lock (single `mutate()` critical section with cached in-memory state), keep `remember_repo`/`add_local`/`remove_local` semantics.
   - Harden subprocess timeouts/error mapping (push/pull/fetch, detached HEAD, missing upstream, auth failures, non-ff).
4. **Startup & network optimization** (measure first):
   - Record baseline: time to `app.ready`/home visible, process RSS (`ps -o rss` for python host + WebKitWebProcess + network process), bundle sizes, smoke duration.
   - Remove duplicate `app.bootstrap` at startup; return `user` from `home.load` or avoid re-fetching; consider rendering shell before `/user` resolves when unauthenticated/token missing.
   - Parallelize independent `home()` queries safely (e.g. per-request `requests.Session` or a small helper; mind search API rate limit of 30 req/min authenticated — cache/dedupe).
   - Add ETag/If-None-Match + bounded LRU cache (with byte/entry cap) and optional disk cache for last-good home/repo data (stale-while-revalidate). Invalidate selectively on writes instead of clearing everything, or keep clear-all only if simple.
   - Surface GitHub rate-limit/5xx errors with retry-after awareness and friendly messages (`kind: "rate_limit"` etc.); add short exponential backoff for idempotent GET network errors only.
   - Optimize auth discovery (`gh auth token` subprocess / keyring) so startup isn't blocked; cache result, possibly lazy-load on first authenticated call.
5. **Bridge/UI concurrency**: guard async loads against stale responses when route/repo changes quickly (request sequence tokens or Abort-like pattern in Svelte); avoid overlapping `loadAll` in ChangesPanel; consider a bounded worker pool or per-method cancellation for expensive calls; add loading/error states consistently.

### Phase 2 — High-value Git and GitHub features

Pick vertical slices and ship each with tests + smoke coverage:

1. **Hunk/line staging and unstaging + discard**:
   - Backend: `git.apply_hunks`/`stage_hunks`/`unstage_hunks` using reconstructed patch to `git apply --cached` (and worktree for unstage), plus `git.discard` for tracked/untracked files with explicit confirmation. Handle partial failures atomically and validate paths.
   - UI: in DiffView/ChangesPanel show per-hunk (and optionally per-line) controls, disabled where unsafe (binary/untracked/conflicted), confirm destructive discard. Add smoke steps that stage a hunk/line and verify with real `git diff --cached` in temp repo.
2. **Commit history + branch management**:
   - Backend: `git.log` (limit/offset, graph-friendly refs, file stats), `git.show_commit` (diff), branch delete/rename, start-point branch creation UI, tags, stash list/push/pop/drop (if scope allows), remotes listing/editing (keep token out; auth via askpass/SSH).
   - UI: repo/tab or local "History" view; commit details; worthwhile for github.com feel and core Git usefulness.
3. **PR review depth**:
   - PR commits tab (list commits + per-commit diff), review-comment threads on files/lines (at least read/reply), draft toggle/ready-for-review, close/reopen PR, request reviewers, merge method availability from repo metadata (already normalized `allow_merge_*`), delete-branch behavior for cross-repo PRs.
4. **Issue/PR metadata & discovery**:
   - Edit labels/assignees/title/body/state (PATCH), issue filters (author/label/assignee/search), global search in palette, notifications inbox (GET /notifications, mark read) with opt-in polling or manual refresh only (no noisy background work).
   - Pagination/load-more for issues, PRs, branches, comments, files.
5. **Local repo UX**:
   - Save/list manually entered paths as fallback to native picker; detect git identity and offer `git config` setup; conflict banner with "open in terminal" hint; stash; detached HEAD handling; show remote URL and allow switching origin between HTTPS/SSH? (never write tokens into remotes).
6. **Readme/code polish**: file size guard + virtualization/windowing for large code/diff views, code toolbar copy/download/open-on-GitHub, README image lazy loading and broken-image fallback, markdown task lists/code copy, branch picker search, empty/error states.

### Phase 3 — Polish and optimization

- Virtualize long lists and diffs; memoize derived formatting; split rarely used modals if bundle grows; profile Svelte reactivity/effects (avoid redundant fetches/re-renders).
- Persist route/theme/UI state (careful: don't cache secrets; config via `HUBLITE_CONFIG_DIR`) if useful; add real deep-link-like state in history.
- Accessibility/keyboard pass (focus trapping in modals, aria labels, tab order, Escape behavior), reduced-motion, visible focus rings.
- Network efficiency: request coalescing/deduplication, parallel file/PR detail fetches, image proxy not needed; reuse HTTP session with connection pooling (thread-safety!).
- WebKit host polish: proper shutdown/cleanup, window state persistence, optional menu/shortcuts; verify no exit-time allocator warnings; measure memory and startup before/after.
- Relocatable packaging (no hardcoded home in desktop file; install script), app icon at multiple sizes if needed, README/help updates, version bump.
- CI-like script to run Python unit tests + `bun run check` + build + smoke subset.

## How to verify every change

1. Backend unit tests pass (add them as you go).
2. `cd ui && bun run check` → 0 errors/0 warnings; `bun run build` succeeds.
3. `timeout 280s python3 -u scripts/smoke_ui.py` → all PASS. Extend `scripts/smoke_ui.py` for each new UI flow and inspect fresh snapshots with the image reader (e.g. `/tmp/opencode/shots/smoke-*.png`). Keep tests isolated (`HUBLITE_CONFIG_DIR`, temp repos) and avoid real GitHub writes/keyring.
4. Test auth-missing and invalid-token states if touching bootstrap/auth/Home/Sidebar (script or DOM probe with fake `gh` in PATH and no DBus/keyring).
5. Check git status clean, commit small logical commits with clear messages. Do not commit `ui/dist`, `ui/node_modules`, `__pycache__`, logs, or secrets.
6. Update `README.md` (features/limitations) and this file's snapshot if architecture changes.

## Progress log

- **Alpha pass (v0.2.0-alpha.1)**:
  - Fixed optional `keyring` import in `auth.py` + added `auth.reload_token` so "Re-read gh auth" works in a single call.
  - Replaced per-call `threading.Thread` spawning in `app/main.py` with a bounded `ThreadPoolExecutor(max_workers=8)` + clean shutdown, activating real HTTP keep-alive connection pooling (`HTTPAdapter`) in `github.py`.
  - Added in-flight GET request coalescing and parallelized `repo_view`, `get_issue`, and `get_pull` (files, comments, reviews, commits, checks).
  - Added local commit history (`git.log` + `git.show_commit`), branch deletion (`git.delete_branch`), and stash (`git.stash_list`/`push`/`pop`) with History view + Stash/Pop controls in `ChangesPanel.svelte`, and fixed `push()` lock scope.
  - Added PR Commits tab and Close/Reopen PR button in `PullDetail.svelte`, fixed closed-unmerged PR icon bug in `PullsPanel.svelte`, added "Load more" pagination in `IssuesPanel.svelte` and `PullsPanel.svelte`, and cleaned dead code/unused imports in `App.svelte` and `LocalView.svelte`.
  - Added relocatable `install.sh` and `@INSTALL_DIR@` template in `packaging/dev.hublite.app.desktop`, plus `npm` fallback and `--test` flag in `run.sh`.
  - Expanded backend unit test suite to 46 passing tests (`python3 -m unittest discover -s tests -v`).

- Foundation pass done: `tests/` unit suite (42 tests), diff reconstruction with no-newline/CRLF support, `status -z` parsing, cached `validate_path`, atomic locked `state.py`, ETag cache + retries + parallel `home()` + `HUBLITE_API_BASE`, single startup bootstrap, stale-load guards in Home, and hunk/line stage/unstage + file discard with UI and smoke coverage (30 passed, 0 failed).
- Measurements (home visible, warm network): before 2.36 s / 372,790 B bundle; after 2.60–3.20 s / 379,211 B (network timing varies by run). Python host RSS ~229 MB → ~234 MB; total process tree ~535 MB → ~545 MB.

## Suggested first assignment

Start with Phase 1 items 1–4 as one focused foundation pass: add `tests/` with diffparse/gitops/github fake-server tests, implement patch reconstruction with no-newline support, harden `state.py` and git status parsing, add ETag/rate-limit/retry handling + an in-process mock API mode, remove duplicate bootstrap/sequential home calls, and measure startup/RSS/bundle before/after. Then open a second pass for hunk/line staging + discard (Phase 2.1) since diff reconstruction will already be in place. Keep the UI visually consistent with the existing github.com-like dark/light design and preserve the non-negotiable invariants above.
