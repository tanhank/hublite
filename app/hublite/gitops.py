"""Local git operations, delegated to the system `git` binary."""
from __future__ import annotations

import os
import re
import stat
import subprocess
import threading
from pathlib import Path
from typing import Any

from . import auth, state
from .diffparse import parse_git_diff

NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
BRANCH_RE = re.compile(r"^[A-Za-z0-9._/-]+$")
LARGE_DIFF_LIMIT = 400_000

_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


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
            '  *) printf \'%s\\n\' "$HUBLITE_GIT_TOKEN" ;;\n'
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
        )
    except FileNotFoundError as exc:
        raise GitError("`git` isn't installed. Install git and try again.") from exc
    except subprocess.TimeoutExpired as exc:
        raise GitError("Git took too long to respond. Check your connection and try again.", "network") from exc
    if check and proc.returncode != 0:
        raise GitError(_short_error(proc.stderr, proc.stdout))
    return proc


# ------------------------------------------------------------------ paths/remotes
def validate_path(path: str) -> str:
    if not path or not str(path).strip():
        raise GitError("Choose a repository folder first.")
    p = Path(os.path.expanduser(str(path).strip())).resolve()
    if not p.is_dir():
        raise GitError("That folder doesn't exist.")
    proc = _run(["rev-parse", "--show-toplevel"], cwd=str(p), check=False)
    if proc.returncode != 0:
        raise GitError("That folder isn't a git repository.")
    return proc.stdout.strip()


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


def status(path: str) -> dict[str, Any]:
    top = validate_path(path)
    proc = _run(["-c", "core.quotePath=false", "status", "--porcelain=v2", "--branch"], cwd=top)
    branch = ""
    upstream = ""
    ahead = behind = 0
    oid = ""
    has_head = False
    files: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        if line.startswith("# branch.oid "):
            oid = line[len("# branch.oid "):].strip()
            has_head = oid != "(initial)"
        elif line.startswith("# branch.head "):
            branch = line[len("# branch.head "):].strip()
        elif line.startswith("# branch.upstream "):
            upstream = line[len("# branch.upstream "):].strip()
        elif line.startswith("# branch.ab "):
            parts = line.split()
            if len(parts) >= 4:
                try:
                    ahead, behind = int(parts[2].lstrip("+")), int(parts[3].lstrip("-"))
                except ValueError:
                    pass
        elif line.startswith("1 "):
            parts = line.split(" ", 8)
            if len(parts) < 9:
                continue
            xy, file_path = parts[1], parts[8]
            files.append(_file_entry(file_path, xy[0], xy[1], None, False))
        elif line.startswith("2 "):
            parts = line.split(" ", 9)
            if len(parts) < 10:
                continue
            xy, rest = parts[1], parts[9]
            file_path, _, orig = rest.partition("\t")
            files.append(_file_entry(file_path, xy[0], xy[1], orig or None, False))
        elif line.startswith("u "):
            parts = line.split(" ", 10)
            if len(parts) < 11:
                continue
            xy, file_path = parts[1], parts[10]
            files.append(_file_entry(file_path, xy[0], xy[1], None, True))
        elif line.startswith("? "):
            files.append(_file_entry(line[2:], ".", "?", None, False, untracked=True))
    return {
        "path": top,
        "branch": branch,
        "detached": branch == "HEAD",
        "has_head": has_head,
        "upstream": upstream,
        "ahead": ahead,
        "behind": behind,
        "files": files,
        "dirty": bool(files),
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
    if not file_path or p.is_absolute() or ".." in p.parts:
        raise GitError("Invalid file path.")
    return file_path


# ------------------------------------------------------------------ diffs
def diff_file(path: str, file_path: str, staged: bool = False, untracked: bool = False) -> dict[str, Any]:
    top = validate_path(path)
    rel = _safe_rel(file_path)
    base = ["-c", "core.quotePath=false", "diff", "--no-color", "--no-ext-diff", "--unified=3"]
    if untracked:
        proc = _run([*base, "--no-index", "--", "/dev/null", rel], cwd=top, check=False)
        if proc.returncode not in (0, 1):
            raise GitError(_short_error(proc.stderr, proc.stdout))
    elif staged:
        proc = _run([*base, "--cached", "--", rel], cwd=top)
    else:
        proc = _run([*base, "--", rel], cwd=top)
    text = proc.stdout
    if len(text) > LARGE_DIFF_LIMIT:
        text = text[:LARGE_DIFF_LIMIT]
        truncated = True
    else:
        truncated = False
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


def commit(path: str, message: str, amend: bool = False) -> dict[str, Any]:
    top = validate_path(path)
    message = (message or "").strip()
    if not message:
        raise GitError("Write a commit message first.")
    with _lock_for(top):
        st = status(top)
        has_staged = any(f["staged"] for f in st["files"])
        if not has_staged and not amend:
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
    st = status(top)
    if st["detached"] or not st["branch"]:
        raise GitError("You're on a detached HEAD. Switch to a branch before pushing.")
    args = ["push"] if st["upstream"] else ["push", "-u", "origin", st["branch"]]
    with _lock_for(top):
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
