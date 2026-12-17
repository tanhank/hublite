"""Small JSON-backed store for recent repos and local checkouts."""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any, Callable

CONFIG_DIR = Path(os.environ.get("HUBLITE_CONFIG_DIR", Path.home() / ".config" / "hublite"))
STATE_FILE = CONFIG_DIR / "state.json"
_lock = threading.RLock()
_data: dict[str, Any] | None = None


def _default() -> dict[str, Any]:
    return {"recent": [], "locals": []}


def _normalize(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        return _default()
    data.setdefault("recent", [])
    data.setdefault("locals", [])
    if not isinstance(data["recent"], list):
        data["recent"] = []
    if not isinstance(data["locals"], list):
        data["locals"] = []
    return data


def _load_unlocked() -> dict[str, Any]:
    global _data
    if _data is not None:
        return _data
    try:
        raw = json.loads(STATE_FILE.read_text())
        _data = _normalize(raw)
    except (OSError, ValueError):
        _data = _default()
    return _data


def _write_unlocked(data: dict[str, Any]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    os.replace(tmp, STATE_FILE)


def load() -> dict[str, Any]:
    with _lock:
        return copy.deepcopy(_load_unlocked())


def save(data: dict[str, Any]) -> None:
    global _data
    with _lock:
        normalized = _normalize(copy.deepcopy(data))
        _write_unlocked(normalized)
        _data = normalized


def mutate(fn: Callable[[dict[str, Any]], None]) -> dict[str, Any]:
    """Run a read-modify-write under one lock and persist atomically."""
    with _lock:
        data = _load_unlocked()
        fn(data)
        _write_unlocked(data)
        return copy.deepcopy(data)


def remember_repo(repo: dict[str, Any]) -> None:
    owner = repo.get("owner", {}).get("login") if isinstance(repo.get("owner"), dict) else repo.get("owner")
    name = repo.get("name")
    if not owner or not name:
        return
    entry = {
        "owner": owner,
        "name": name,
        "full_name": f"{owner}/{name}",
        "description": repo.get("description"),
        "private": bool(repo.get("private")),
        "default_branch": repo.get("default_branch") or "main",
        "pushed_at": repo.get("pushed_at"),
        "avatar_url": (repo.get("owner") or {}).get("avatar_url") if isinstance(repo.get("owner"), dict) else None,
    }

    def apply(data: dict[str, Any]) -> None:
        recent = [r for r in data["recent"] if r.get("full_name") != entry["full_name"]]
        recent.insert(0, entry)
        data["recent"] = recent[:12]

    mutate(apply)


def add_local(entry: dict[str, Any]) -> None:
    def apply(data: dict[str, Any]) -> None:
        locals_ = [r for r in data["locals"] if r.get("path") != entry.get("path")]
        locals_.insert(0, entry)
        data["locals"] = locals_[:20]

    mutate(apply)


def remove_local(path: str) -> None:
    def apply(data: dict[str, Any]) -> None:
        data["locals"] = [r for r in data["locals"] if r.get("path") != path]

    mutate(apply)


def reset_cache() -> None:
    """Drop the in-memory copy (used by tests and after external edits)."""
    global _data
    with _lock:
        _data = None
