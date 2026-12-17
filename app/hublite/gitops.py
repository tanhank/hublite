"""Local git operations, delegated to the system `git` binary."""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import threading
from pathlib import Path
from typing import Any

from . import auth, state
from .diffparse import build_patch, parse_git_diff, reverse_diff, truncate_diff

NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
LARGE_DIFF_LIMIT = 400_000

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
_path_cache: dict[str, tuple[str, int, int]] = {}
_path_guard = threading.Lock()
_PATH_CACHE_MAX = 128


class GitError(Exception):
    def __init__(self, message: str, kind: str = "git"):
        super().__init__(message)
        self.message = message
        self.kind = kind

    def to_dict(self) -> dict[str, Any]:
        return {"message": self.message, "status": None, "kind": self.kind}


def _lock_for(path: str) -> threading.Lock:
    with _locks_guard:
        if path not in _locks:
            _locks[path] = threading.Lock()
        return _locks[path]


def _askpass_path() -> str:
    helper = state.CONFIG_DIR / "askpass.sh"
    if not helper.exists():
        state.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        helper.write_text(
            "#!/bin/sh\n"
            'case "$1" in\n'
            "  *sername*|*Username*) printf '%s\\n' 'x-access-token' ;;\n"
            "  *) printf '%s\\n' \"$HUBLITE_GIT_TOKEN\" ;;\n"
            "esac\n"
        )
        helper.chmod(stat.S_IRWXU)
    return str(helper)


def _short_error(stderr: str, stdout: str = "") -> str:
    text = (stderr or stdout or "").strip()
    low = text.lower()
    if "authentication failed" in low or "could not read username" in low or "could not read password" in low or "terminal prompts disabled" in low:
        return "GitHub authentication failed. Add a token in Settings, or use an SSH remote."
    if "permission denied (publickey)" in low:
        return "SSH authentication failed. Make sure your key is loaded in ssh-agent."
    if "repository not found" in low:
        return "Repository not found, or your token doesn't have access to it."
    if "non-fast-forward" in low or "fetch first" in low or "updates were rejected" in low:
        return "Push rejected: the remote has commits you don't have yet. Pull first, then push."
    if "not possible to fast-forward" in low or "diverging branches" in low or "need to specify how to reconcile" in low:
        return "Your branch and the remote have diverged. Use a merge or rebase in your terminal, then push."
    if "local changes to the following files would be overwritten" in low or "your local changes to the following files would be overwritten" in low:
        return "Local changes would be overwritten. Commit or stash them first."
    if "please tell me who you are" in low or "unable to auto-detect email address" in low:
        return "Git needs your name and email. Set them with `git config --global user.name` and `user.email`."
    if "not a git repository" in low:
        return "That folder isn't a git repository."
    if "detached head" in low:
        return "You're on a detached HEAD. Switch to a branch first."
    if "couldn't find remote ref" in low:
        return "The remote doesn't have that branch or pull request ref."
    if "already exists" in low and "branch" in low:
        return "A branch with that name already exists."
    if "patch does not apply" in low or "patch failed" in low:
        return "That change no longer applies. Refresh the diff and try again."
    lines = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith("hint:")]
    msg = lines[0] if lines else "Git command failed."
    if msg.lower().startswith("fatal: "):
        msg = msg[7:]
    return msg[:400]


def _run(
    args: list[str],
    cwd: str | None = None,
    *,
    need_auth: bool = False,
    check: bool = True,
    timeout: int = 90,
    input_text: str | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    if need_auth:
        token = auth.get_token()
        if token:
            env["GIT_ASKPASS"] = _askpass_path()
            env["GIT_ASKPASS_REQUIRE"] = "force"
            env["HUBLITE_GIT_TOKEN"] = token
    try:
        proc = subprocess.run(
            ["git", *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            input=input_text,
        )
    except FileNotFoundError as exc:
        raise GitError("`git` isn't installed. Install git and try again.") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitError("Git took too long to respond. Check your connection and try again.", "network") from exc
    if check and proc.returncode != 0:
        raise GitError(_short_error(proc.stderr, proc.stdout))
    return proc


# ------------------------------------------------------------------ paths/remotes
def clear_path_cache() -> None:
    with _path_guard:
        _path_cache.clear()


def validate_path(path: str) -> str:
    if not path or not str(path).strip():
        raise GitError("Choose a repository folder first.")
    p = Path(os.path.expanduser(str(path).strip())).resolve()
    key = str(p)
    try:
        st = p.stat()
    except OSError as exc:
        raise GitError("That folder doesn't exist.") from exc
    if not stat.S_ISDIR(st.st_mode):
        raise GitError("That folder doesn't exist.")
    with _path_guard:
        cached = _path_cache.get(key)
    if cached and cached[1] == st.st_ino and cached[2] == st.st_mtime_ns and os.path.isdir(cached[0]):
        return cached[0]
    proc = _run(["rev-parse", "--show-toplevel"], cwd=str(p), check=False)
    if proc.returncode != 0:
        raise GitError("That folder isn't a git repository.")
    top = proc.stdout.strip()
    with _path_guard:
        if len(_path_cache) >= _PATH_CACHE_MAX:
            _path_cache.pop(next(iter(_path_cache)))
        _path_cache[key] = (top, st.st_ino, st.st_mtime_ns)
    return top


def parse_github_remote(url: str | None) -> tuple[str, str] | None:
    if not url:
        return None
    url = url.strip()
    patterns = [
        r"^(?:https?://|ssh://|git://)(?:[^@/]+@)?github\.com(?::\d+)?/([^/]+)/([^/]+?)(?:\.git)?/?$",
        r"^git@github\.com:([^/]+)/([^/]+?)(?:\.git)?/?$",
        r"^github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$",
    ]
    for pat in patterns:
        m = re.match(pat, url)
        if m:
            owner, repo = m.group(1), m.group(2)
            if re.match(r"^[A-Za-z0-9_.-]+$", owner) and re.match(r"^[A-Za-z0-9_.-]+$", repo):
                return owner, repo
    return None


def _remote_url(path: str) -> str | None:
    proc = _run(["remote", "get-url", "origin"], cwd=path, check=False)
    return proc.stdout.strip() if proc.returncode == 0 and proc.stdout.strip() else None


def repo_info(path: str) -> dict[str, Any]:
    top = validate_path(path)
    remote = _remote_url(top)
    parsed = parse_github_remote(remote)
    entry = {
        "path": top,
        "name": os.path.basename(top),
        "full_name": f"{parsed[0]}/{parsed[1]}" if parsed else None,
        "owner": parsed[0] if parsed else None,
        "repo": parsed[1] if parsed else None,
        "remote": remote,
    }
    state.add_local(entry)
    return entry


# ------------------------------------------------------------------ status
def _has_head(path: str) -> bool:
    return _run(["rev-parse", "--verify", "--quiet", "HEAD"], cwd=path, check=False).returncode == 0


def _parse_status_z(out: str) -> dict[str, Any]:
    branch = ""
    upstream = ""
    ahead = behind = 0
    oid = ""
    has_head = False
    files: list[dict[str, Any]] = []
    tokens = out.split("\0")
    i = 0
    while i < len(tokens):
        rec = tokens[i]
        i += 1
        if not rec:
            continue
        if rec.startswith("# branch.oid "):
            oid = rec[len("# branch.oid "):]
            has_head = oid != "(initial)"
        elif rec.startswith("# branch.head "):
            branch = rec[len("# branch.head "):]
        elif rec.startswith("# branch.upstream "):
            upstream = rec[len("# branch.upstream "):]
        elif rec.startswith("# branch.ab "):
            parts = rec.split()
            if len(parts) >= 4:
                try:
                    ahead, behind = int(parts[2].lstrip("+")), int(parts[3].lstrip("-"))
                except ValueError:
                    pass
        elif rec.startswith("1 "):
            parts = rec.split(" ", 8)
            if len(parts) < 9:
                continue
            xy, file_path = parts[1], parts[8]
            files.append(_file_entry(file_path, xy[0], xy[1], None, False))
        elif rec.startswith("2 "):
            parts = rec.split(" ", 9)
            if len(parts) < 10:
                continue
            xy, file_path = parts[1], parts[9]
            orig = tokens[i] if i < len(tokens) else ""
            i += 1
            files.append(_file_entry(file_path, xy[0], xy[1], orig or None, False))
        elif rec.startswith("u "):
            parts = rec.split(" ", 10)
            if len(parts) < 11:
                continue
            xy, file_path = parts[1], parts[10]
            files.append(_file_entry(file_path, xy[0], xy[1], None, True))
        elif rec.startswith("? "):
            files.append(_file_entry(rec[2:], ".", "?", None, False, untracked=True))
    return {
        "branch": branch,
        "detached": branch == "HEAD",
        "has_head": has_head,
        "upstream": upstream,
        "ahead": ahead,
        "behind": behind,
        "files": files,
    }


def status(path: str) -> dict[str, Any]:
    top = validate_path(path)
    proc = _run(
        ["-c", "core.quotePath=false", "status", "--porcelain=v2", "--branch", "-z", "--untracked-files=all"],
        cwd=top,
    )
    parsed = _parse_status_z(proc.stdout)
    return {
        "path": top,
        "branch": parsed["branch"],
        "detached": parsed["detached"],
        "has_head": parsed["has_head"],
        "upstream": parsed["upstream"],
        "ahead": parsed["ahead"],
        "behind": parsed["behind"],
        "files": parsed["files"],
        "dirty": bool(parsed["files"]),
    }


def _file_entry(file_path: str, index_status: str, work_status: str, orig_path: str | None, unmerged: bool, untracked: bool = False) -> dict[str, Any]:
    staged = (not untracked) and index_status not in {".", " "}
    unstaged = untracked or work_status not in {".", " "} or unmerged
    if unmerged:
        code = "U"
    elif untracked:
        code = "?"
    elif staged:
        code = index_status
    else:
        code = work_status
    return {
        "path": file_path,
        "orig_path": orig_path,
        "index_status": index_status,
        "work_status": work_status,
        "staged": staged,
        "unstaged": unstaged,
        "status": code,
        "unmerged": unmerged,
        "untracked": untracked,
    }


def _safe_rel(file_path: str) -> str:
    file_path = file_path.strip()
    p = Path(file_path)
    if not file_path or p.is_absolute() or ".." in p.parts or "\0" in file_path:
        raise GitError("Invalid file path.")
    return file_path


# ------------------------------------------------------------------ diffs
def _diff_paths(top: str, rel: str, staged: bool, untracked: bool) -> str:
    base = ["-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff", "--unified=3", "--src-prefix=a/", "--dst-prefix=b/"]
    if untracked:
        proc = _run([*base, "--no-index", "--", "/dev/null", rel], cwd=top, check=False)
        if proc.returncode not in (0, 1):
            raise GitError(_short_error(proc.stderr, proc.stdout))
    elif staged:
        proc = _run([*base, "--cached", "--", rel], cwd=top)
    else:
        proc = _run([*base, "--", rel], cwd=top)
    return proc.stdout


def diff_file(path: str, file_path: str, staged: bool = False, untracked: bool = False) -> dict[str, Any]:
    top = validate_path(path)
    rel = _safe_rel(file_path)
    raw = _diff_paths(top, rel, staged, untracked)
    text, truncated = truncate_diff(raw, LARGE_DIFF_LIMIT)
    out = parse_git_diff(text)
    out["truncated"] = truncated
    out["path"] = rel
    out["staged"] = bool(staged)
    out["untracked"] = bool(untracked)
    return out


# ------------------------------------------------------------------ index / commit
def stage(path: str, files: list[str]) -> dict[str, Any]:
    top = validate_path(path)
    rels = [_safe_rel(f) for f in files if f]
    if not rels:
        raise GitError("No files selected.")
    with _lock_for(top):
        _run(["add", "--", *rels], cwd=top)
    return status(top)


def unstage(path: str, files: list[str]) -> dict[str, Any]:
    top = validate_path(path)
    rels = [_safe_rel(f) for f in files if f]
    if not rels:
        raise GitError("No files selected.")
    with _lock_for(top):
        if _has_head(top):
            _run(["reset", "-q", "HEAD", "--", *rels], cwd=top)
        else:
            _run(["rm", "--cached", "-q", "-r", "--", *rels], cwd=top, check=False)
    return status(top)


def stage_all(path: str) -> dict[str, Any]:
    top = validate_path(path)
    with _lock_for(top):
        _run(["add", "-A"], cwd=top)
    return status(top)


def unstage_all(path: str) -> dict[str, Any]:
    top = validate_path(path)
    with _lock_for(top):
        if _has_head(top):
            _run(["reset", "-q", "HEAD", "--", "."], cwd=top)
        else:
            _run(["rm", "--cached", "-q", "-r", "--", "."], cwd=top, check=False)
    return status(top)


def _selection_map(selection: Any, hunks: list[dict[str, Any]]) -> dict[int, set[int]]:
    if isinstance(selection, dict):
        items = [{"hunk": int(k), "lines": v} for k, v in selection.items()]
    elif isinstance(selection, list):
        items = selection
    else:
        raise GitError("No lines selected.")
    chosen: dict[int, set[int]] = {}
    total = 0
    for item in items:
        if not isinstance(item, dict):
            raise GitError("Invalid line selection.")
        try:
            hi = int(item.get("hunk", -1))
            lines = [int(x) for x in (item.get("lines") or [])]
        except (TypeError, ValueError) as exc:
            raise GitError("Invalid line selection.") from exc
        if hi < 0 or hi >= len(hunks):
            raise GitError("Invalid line selection.")
        valid = {li for li, ln in enumerate(hunks[hi]["lines"]) if ln["kind"] != "ctx"}
        for li in lines:
            if li not in valid:
                raise GitError("Invalid line selection.")
        if lines:
            chosen.setdefault(hi, set()).update(lines)
            total += len(set(lines))
    if total == 0:
        raise GitError("Select at least one changed line.")
    return chosen


def _apply_partial(path: str, file_path: str, selection: Any, staged_diff: bool) -> dict[str, Any]:
    top = validate_path(path)
    rel = _safe_rel(file_path)
    with _lock_for(top):
        raw = _diff_paths(top, rel, staged_diff, False)
        text, truncated = truncate_diff(raw, LARGE_DIFF_LIMIT)
        diff = parse_git_diff(text)
        if truncated:
            raise GitError("This diff is too large for line-by-line staging.")
        if diff["binary"]:
            raise GitError("Binary files can't be staged line by line.")
        if not diff["hunks"]:
            raise GitError("There are no changes to apply.")
        chosen = _selection_map(selection, diff["hunks"])
        try:
            if staged_diff:
                # Apply the reverse change to the index: build a patch from
                # index -> HEAD and stage the selected lines into the index.
                rev_old, rev_new, rev_hunks = reverse_diff(diff)
                patch = build_patch(rev_old, rev_new, rev_hunks, chosen)
            else:
                patch = build_patch(diff["old_path"], diff["new_path"], diff["hunks"], chosen)
        except ValueError as exc:
            raise GitError(str(exc)) from exc
        args = ["apply", "--cached", "--whitespace=nowarn", "-"]
        proc = _run(args, cwd=top, check=False, input_text=patch)
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise GitError(_short_error(err) or "Could not apply that selection.")
    return status(top)


def stage_lines(path: str, file_path: str, selection: Any) -> dict[str, Any]:
    return _apply_partial(path, file_path, selection, staged_diff=False)


def unstage_lines(path: str, file_path: str, selection: Any) -> dict[str, Any]:
    return _apply_partial(path, file_path, selection, staged_diff=True)


def discard(path: str, files: list[str]) -> dict[str, Any]:
    top = validate_path(path)
    rels = [_safe_rel(f) for f in files if f]
    if not rels:
        raise GitError("No files selected.")
    with _lock_for(top):
        st = status(top)
        by_path = {f["path"]: f for f in st["files"]}
        tracked: list[str] = []
        for rel in rels:
            info = by_path.get(rel)
            if info and info.get("untracked"):
                target = (Path(top) / rel).resolve()
                top_path = Path(top).resolve()
                if target != top_path and top_path not in target.parents:
                    raise GitError("Invalid file path.")
                try:
                    if target.is_dir() and not target.is_symlink():
                        shutil.rmtree(target)
                    elif target.exists() or target.is_symlink():
                        target.unlink()
                except OSError as exc:
                    raise GitError(f"Couldn't delete {rel}: {exc.strerror or exc}") from exc
            elif info:
                if info.get("unmerged"):
                    raise GitError("Resolve conflicts in your terminal before discarding this file.")
                tracked.append(rel)
            else:
                raise GitError(f"{rel} has no changes to discard.")
        if tracked:
            proc = _run(["restore", "--worktree", "--", *tracked], cwd=top, check=False)
            if proc.returncode != 0:
                _run(["checkout", "--", *tracked], cwd=top)
    return status(top)


def commit(path: str, message: str, amend: bool = False) -> dict[str, Any]:
    top = validate_path(path)
    message = (message or "").strip()
    if not message:
        raise GitError("Write a commit message first.")
    with _lock_for(top):
        if not amend:
            proc = _run(["diff", "--cached", "--quiet"], cwd=top, check=False)
            if proc.returncode == 0:
                raise GitError("Stage some changes before committing.")
        args = ["commit", "-m", message]
        if amend:
            args.append("--amend")
        _run(args, cwd=top)
    return status(top)


# ------------------------------------------------------------------ branches / sync
def branches(path: str) -> dict[str, Any]:
    top = validate_path(path)
    proc = _run(["branch", "--format=%(refname:short)%09%(HEAD)%09%(upstream:short)"], cwd=top)
    items = []
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if not parts or not parts[0]:
            continue
        items.append({"name": parts[0], "current": len(parts) > 1 and parts[1] == "*", "upstream": parts[2] if len(parts) > 2 else ""})
    items.sort(key=lambda b: (not b["current"], b["name"].lower()))
    return {"branches": items, "current": next((b["name"] for b in items if b["current"]), "")}


def _valid_branch(name: str) -> str:
    name = (name or "").strip()
    if not name or name.startswith("-") or not BRANCH_RE.match(name) or ".." in name or "//" in name:
        raise GitError("That isn't a valid branch name.")
    return name


def switch_branch(path: str, name: str) -> dict[str, Any]:
    top = validate_path(path)
    name = _valid_branch(name)
    with _lock_for(top):
        _run(["switch", name], cwd=top)
    return status(top)


def create_branch(path: str, name: str, start_point: str | None = None) -> dict[str, Any]:
    top = validate_path(path)
    name = _valid_branch(name)
    args = ["switch", "-c", name]
    if start_point:
        start_point = start_point.strip()
        if start_point.startswith("-") or not re.match(r"^[A-Za-z0-9._/@-]+$", start_point) or ".." in start_point:
            raise GitError("Invalid starting point.")
        args.append(start_point)
    with _lock_for(top):
        _run(args, cwd=top)
    return status(top)


def fetch(path: str) -> dict[str, Any]:
    top = validate_path(path)
    with _lock_for(top):
        _run(["fetch", "--prune"], cwd=top, need_auth=True, timeout=150)
    return status(top)


def pull(path: str) -> dict[str, Any]:
    top = validate_path(path)
    with _lock_for(top):
        _run(["pull", "--ff-only"], cwd=top, need_auth=True, timeout=150)
    return status(top)


def push(path: str) -> dict[str, Any]:
    top = validate_path(path)
    with _lock_for(top):
        st = status(top)
        if st["detached"] or not st["branch"]:
            raise GitError("You're on a detached HEAD. Switch to a branch before pushing.")
        args = ["push"] if st["upstream"] else ["push", "-u", "origin", st["branch"]]
        _run(args, cwd=top, need_auth=True, timeout=150)
        return status(top)


def checkout_pr(path: str, number: int, branch_hint: str | None = None) -> dict[str, Any]:
    top = validate_path(path)
    try:
        number = int(number)
    except (TypeError, ValueError):
        raise GitError("Invalid pull request number.")
    if number <= 0:
        raise GitError("Invalid pull request number.")
    name = f"pr-{number}"
    with _lock_for(top):
        _run(["fetch", "origin", f"+pull/{number}/head:refs/heads/{name}"], cwd=top, need_auth=True, timeout=150)
        _run(["switch", name], cwd=top)
    return status(top)


# ------------------------------------------------------------------ clone
def clone(owner: str, repo: str, dest: str) -> dict[str, Any]:
    if not NAME_RE.match(owner or "") or not NAME_RE.match(repo or ""):
        raise GitError("Invalid repository name.")
    if not dest or not str(dest).strip():
        raise GitError("Choose a folder to clone into.")
    target = Path(os.path.expanduser(str(dest).strip())).resolve()
    if target.exists():
        if not target.is_dir() or any(target.iterdir()):
            raise GitError(f"{target} already exists and isn't empty. Pick another folder.")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://github.com/{owner}/{repo}.git"
    _run(["clone", "--", url, str(target)], need_auth=True, timeout=300)
    info = repo_info(str(target))
    info["status"] = status(str(target))
    return info


# ------------------------------------------------------------------ history / branches / stash
SHA_RE = re.compile(r"^[0-9a-fA-F]{4,40}$")
STASH_RE = re.compile(r"^stash@\{\d+\}$")


def _valid_sha(sha: str) -> str:
    sha = (sha or "").strip()
    if not SHA_RE.match(sha):
        raise GitError("Invalid commit hash.")
    return sha


def log(path: str, limit: int = 40, skip: int = 0) -> dict[str, Any]:
    top = validate_path(path)
    limit = max(1, min(100, int(limit)))
    skip = max(0, int(skip))
    if not _has_head(top):
        return {"commits": [], "has_more": False}
    fmt = "%H%x1f%h%x1f%an%x1f%ae%x1f%aI%x1f%D%x1f%s%x1f%b%x1e"
    proc = _run(
        ["log", f"--max-count={limit + 1}", f"--skip={skip}", f"--format={fmt}"],
        cwd=top,
    )
    commits: list[dict[str, Any]] = []
    for raw in proc.stdout.split("\x1e"):
        raw = raw.strip("\r\n")
        if not raw:
            continue
        parts = raw.split("\x1f")
        if len(parts) < 8:
            continue
        refs = [r.strip() for r in parts[5].split(",") if r.strip()] if parts[5] else []
        commits.append({
            "sha": parts[0],
            "short_sha": parts[1],
            "author": parts[2],
            "email": parts[3],
            "date": parts[4],
            "refs": refs,
            "subject": parts[6],
            "body": parts[7].strip(),
        })
    has_more = len(commits) > limit
    return {"commits": commits[:limit], "has_more": has_more}


def show_commit(path: str, sha: str) -> dict[str, Any]:
    top = validate_path(path)
    sha = _valid_sha(sha)
    fmt = "%H%x1f%h%x1f%an%x1f%ae%x1f%aI%x1f%D%x1f%s%x1f%b"
    meta_proc = _run(["show", "-s", f"--format={fmt}", sha], cwd=top)
    parts = meta_proc.stdout.strip("\r\n").split("\x1f")
    if len(parts) < 8:
        raise GitError("Could not read commit details.")
    refs = [r.strip() for r in parts[5].split(",") if r.strip()] if parts[5] else []
    commit_info = {
        "sha": parts[0],
        "short_sha": parts[1],
        "author": parts[2],
        "email": parts[3],
        "date": parts[4],
        "refs": refs,
        "subject": parts[6],
        "body": parts[7].strip(),
    }
    diff_proc = _run(
        [
            "-c", "core.quotePath=false",
            "show", "--format=", "--patch", "--no-color", "--no-ext-diff",
            "--unified=3", "--src-prefix=a/", "--dst-prefix=b/", sha,
        ],
        cwd=top,
    )
    raw_diff, truncated = truncate_diff(diff_proc.stdout, LARGE_DIFF_LIMIT)
    files: list[dict[str, Any]] = []
    chunks = re.split(r"(?=^diff --git )", raw_diff, flags=re.MULTILINE)
    for chunk in chunks:
        if not chunk.startswith("diff --git "):
            continue
        parsed = parse_git_diff(chunk)
        filename = parsed["new_path"] or parsed["old_path"] or ""
        if not filename:
            continue
        if parsed["old_path"] is None:
            st_label = "added"
        elif parsed["new_path"] is None:
            st_label = "removed"
        elif parsed["old_path"] != parsed["new_path"]:
            st_label = "renamed"
        else:
            st_label = "modified"
        files.append({
            "filename": filename,
            "previous_filename": parsed["old_path"] if st_label == "renamed" else None,
            "status": st_label,
            "additions": parsed["additions"],
            "deletions": parsed["deletions"],
            "hunks": parsed["hunks"],
            "binary": parsed["binary"],
        })
    return {"commit": commit_info, "files": files, "truncated": truncated}


def delete_branch(path: str, name: str, force: bool = False) -> dict[str, Any]:
    top = validate_path(path)
    name = _valid_branch(name)
    with _lock_for(top):
        _run(["branch", "-D" if force else "-d", name], cwd=top)
        return status(top)


def stash_list(path: str) -> list[dict[str, Any]]:
    top = validate_path(path)
    proc = _run(["stash", "list", "--format=%gd%x1f%aI%x1f%gs"], cwd=top)
    items: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        parts = line.split("\x1f")
        if len(parts) >= 3 and parts[0]:
            items.append({"ref": parts[0], "date": parts[1], "message": parts[2]})
    return items


def stash_push(path: str, message: str = "") -> dict[str, Any]:
    top = validate_path(path)
    args = ["stash", "push", "--include-untracked"]
    msg = (message or "").strip()
    if msg:
        args.extend(["-m", msg])
    with _lock_for(top):
        _run(args, cwd=top)
        return status(top)


def stash_pop(path: str, ref: str = "stash@{0}") -> dict[str, Any]:
    top = validate_path(path)
    ref = (ref or "stash@{0}").strip()
    if not STASH_RE.match(ref):
        raise GitError("Invalid stash reference.")
    with _lock_for(top):
        _run(["stash", "pop", ref], cwd=top)
        return status(top)
