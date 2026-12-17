# HubLite (v0.2.0-alpha.1)

A fast, lightweight GitHub client for the Linux desktop with a github.com-like layout and first-class local Git basics. The UI is custom Svelte 5 rendered in the system WebKitGTK view; data comes from the GitHub REST API and the system `git` binary through a small Python host. It never embeds github.com, and your GitHub token never reaches the web UI.

## Install (Linux)

One-line installer (downloads the latest GitHub Release binary, verifies SHA256, and installs `~/.local/bin/hublite` + desktop launcher):

```bash
curl -fsSL https://raw.githubusercontent.com/tanhank/hublite/main/scripts/install-online.sh | bash
```

To uninstall:

```bash
curl -fsSL https://raw.githubusercontent.com/tanhank/hublite/main/scripts/install-online.sh | bash -s -- --uninstall
```

You can also grab the standalone `hublite` executable, `.tar.gz` archive, or `.deb` package directly from [GitHub Releases](https://github.com/tanhank/hublite/releases).

## Build & run from source

```bash
./run.sh            # installs deps & builds ui/dist if missing, then launches
./run.sh --build    # force a UI rebuild, then launch
./run.sh --test     # run backend unit test suite
./install.sh        # install desktop launcher to ~/.local/share/applications/
```

Requirements: Python 3 with `gi` (GTK 3 / WebKit2 4.1) and `requests` (`keyring` is optional for saving pasted tokens in the system keychain); system `git`; `bun` (or `npm`) only for building the UI. `gh` is optional and used for automatic token discovery.

## Authentication

Tokens are found in this order:

1. `HUBLITE_TOKEN` environment variable
2. Token saved by HubLite in the system keyring (requires `python3-keyring` / `keyring`)
3. `gh auth token` (existing GitHub CLI login)

You can paste, replace, or re-read `gh` credentials in **Settings → GitHub account**. Classic tokens need `repo`, `read:org`, and `workflow`; a fine-grained token with repository contents, issues, and pull request access works too.

## What's in Alpha (v0.2.0-alpha.1)

- **Home dashboard**: parallelized loading of review requests, your open pull requests, assigned issues, recent repositories, and quick actions.
- **Repositories**: code browser with directory navigation and file viewer, README rendering with relative image/link rewriting, and a branch switcher.
- **Issues**: open/closed filter with **Load more** pagination, issue detail with comments, create issue, comment, close/reopen.
- **Pull requests**: open/merged/closed filter with **Load more** pagination, parallel-loaded conversation, **Commits** tab, checks status, files changed with unified diffs, comment, review (approve/request changes/comment), close/reopen, merge, create PR, and checkout PR branch locally.
- **Local Git**: add/open local folders, clone from GitHub, per-repo **Changes** & **History** views, file-level and hunk/line-level staging and unstaging, discard with confirmation, commit (including amend), **commit log & per-commit diff viewer**, quick **Stash / Pop stash**, branch create/switch/delete, fetch/pull (fast-forward only)/push, ahead/behind status.
- **Performance & Architecture**: bounded `ThreadPoolExecutor` RPC pool enabling persistent HTTP keep-alive connection pooling, in-flight GET request coalescing, bounded LRU + ETag/304 cache, parallel repo/issue/PR fetching, NUL-delimited `git status --porcelain=v2 -z`, atomic locked JSON state, and strict WebView CSP.
- **Navigation & UX**: `Ctrl+K` command palette, `Ctrl+,` settings, back/forward, refresh, light/dark theme, toasts, keyboard shortcuts.

## Verification

Backend unit tests (stdlib `unittest`) use temp repos and an in-process fake GitHub API server; they never touch real GitHub or the real config/keyring:

```bash
python3 -m unittest discover -s tests -v
```

End-to-end GTK/WebKit UI smoke test (read-only GitHub API + isolated temp local repos):

```bash
timeout 280s python3 -u scripts/smoke_ui.py
```

Frontend static checks and build:

```bash
cd ui && bun run check && bun run build
```

## Project layout

```
app/main.py            GTK/WebKit host, local static server, pooled JS↔Python bridge
app/hublite/github.py  GitHub REST client, ETag cache, GET coalescing, parallel loaders
app/hublite/gitops.py  local git operations (argument arrays, per-repo locks, log/stash)
app/hublite/auth.py    token discovery, optional keyring storage, live reload
app/hublite/state.py   recent repos, local clones, atomic locked JSON state
app/hublite/diffparse.py unified diff / patch parsing & partial patch reconstruction
ui/                    Svelte 5 + TypeScript + Vite frontend
scripts/smoke_ui.py    end-to-end UI smoke test
tests/                 backend unit tests (diffparse, gitops, github, state)
assets/hublite.svg     app icon
packaging/             relocatable .desktop entry template
run.sh / install.sh    launcher and local desktop entry installer
scripts/build_release.py builds standalone Linux binary, tarball, .deb, and SHA256SUMS.txt
scripts/install-online.sh one-line curl installer for Linux releases
.github/workflows/     CI checks (ci.yml) and tag-triggered binary releases (release.yml)
```

State lives in `~/.config/hublite/state.json` (`HUBLITE_CONFIG_DIR` overrides). Set `HUBLITE_DEBUG=1` for bridge/network logging and developer extras.

## Known limitations

- Discarding is file-level only; staging/unstaging supports hunks and individual lines for tracked text files.
- README is only rendered at the repository root on the default branch.
- No realtime notifications, no inline diff-line review comments or threaded replies yet.
- Linux/GTK only for now.
