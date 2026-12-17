# HubLite

A fast, lightweight GitHub client for the Linux desktop with a github.com-like layout and first-class local Git basics. The UI is custom Svelte 5 rendered in the system WebKitGTK view; data comes from the GitHub REST API and the system `git` binary through a small Python host. It never embeds github.com, and your GitHub token never reaches the web UI.

## Quick start

```bash
./run.sh            # builds ui/dist with bun if missing, then launches
./run.sh --build    # force a UI rebuild, then launch
```

Requirements: Python 3 with `gi` (GTK 3 / WebKit2 4.1), `requests`, `keyring`; system `git`; `bun` only for building the UI. `gh` is optional and used for token discovery. A desktop launcher and icon are installed at `~/.local/share/applications/dev.hublite.app.desktop`.

## Authentication

Tokens are found in this order:

1. `HUBLITE_TOKEN` environment variable
2. Token saved by HubLite in the system keyring
3. `gh auth token` (existing GitHub CLI login)

You can paste or replace a token in **Settings → GitHub account**. Classic tokens need `repo`, `read:org`, and `workflow`; a fine-grained token with repository contents, issues, and pull request access works too.

## What's in it

- **Home dashboard**: review requests, your open pull requests, assigned issues, recent repositories, and quick actions.
- **Repositories**: code browser with directory navigation and file viewer, README rendering with relative image/link rewriting, and a branch switcher.
- **Issues**: list by open/closed, issue detail with comments, create issue, comment, close/reopen.
- **Pull requests**: list by filter, conversation view, commit count and checks status, files changed with unified diffs, comment, review (approve/request changes/comment), merge, create PR, checkout a PR branch into a local clone.
- **Local Git**: add/open local folders, clone from GitHub, per-repo changes shelf with file-level and hunk/line-level staging and unstaging, discard changes with confirmation, commit (including amend), branch create/switch, fetch/pull (fast-forward only)/push, ahead/behind status. Repositories without a GitHub remote get a full-page local changes view.
- **Navigation & UX**: Ctrl+K command palette (actions, recent repos, local clones, `owner/repo` jump, repo search), back/forward, refresh, light/dark theme, toasts, keyboard shortcuts.

## Verification

Backend unit tests (stdlib `unittest`) use temp repos and an in-process fake GitHub API server; they never touch real GitHub or the real config/keyring:

```bash
python3 -m unittest discover -s tests -v
```

The end-to-end smoke test drives the real GTK/WebKit app through DOM automation, hits the GitHub API read-only for a few public repos, and exercises local line/hunk staging, discard, commit, branch, push, fetch and pull against temporary local repos (including a local bare origin), never mutating remote GitHub data:

```bash
timeout 280s python3 -u scripts/smoke_ui.py
```

Snapshots are written to `/tmp/opencode/shots`. Static checks:

```bash
cd ui && bun run check && bun run build
```

## Project layout

```
app/main.py            GTK/WebKit host, local static server, JS↔Python bridge
app/hublite/github.py  GitHub REST client, caching, normalizers
app/hublite/gitops.py  local git operations (argument arrays, per-repo locks)
app/hublite/auth.py    token discovery and keyring storage
app/hublite/state.py   recent repos, local clones, JSON state
app/hublite/diffparse.py unified diff / patch parsing
ui/                    Svelte 5 + TypeScript + Vite frontend
scripts/smoke_ui.py    end-to-end UI smoke test
tests/                 backend unit tests (diffparse, gitops, github, state)
assets/hublite.svg     app icon
run.sh                 launcher
```

State lives in `~/.config/hublite/state.json` (`HUBLITE_CONFIG_DIR` overrides). Set `HUBLITE_DEBUG=1` for bridge/network logging and developer extras.

## Known limitations (MVP)

- Discarding is file-level only; staging/unstaging supports hunks and individual lines for tracked text files.
- Lists are capped (issues/PRs ~50, branches ~100); no pagination/infinite scroll.
- README is only rendered at the repository root on the default branch.
- No realtime notifications, no diff-line comments or threaded review replies.
- Pull, push, and fetch are tested end-to-end against a local bare remote; PR create/review/merge and issue create/close/comment are implemented against the GitHub API but were only exercised with read-only smoke tests (not live write tests).
- Linux/GTK only for now; no native file-picker automation in tests.
- The UI is built with Vite and served from a random localhost port inside the app; it is not a general web app.
