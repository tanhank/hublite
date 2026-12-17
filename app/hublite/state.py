"""Small JSON-backed store for recent repos and local checkouts."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

CONFIG_DIR = Path(os.environ.get("HUBLITE_CONFIG_DIR", Path.home() / ".config" / "hublite"))
STATE_FILE = CONFIG_DIR / "state.json"
_lock = threading.Lock()


def _default() -> dict[str, Any]:
    return {"recent": [], "locals": []}


def load() -> dict[str, Any]:
    with _lock:
        try:
            data = json.loads(STATE_FILE.read_text())
            if not isinstance(data, dict):
                return _default()
            data.setdefault("recent", [])
            data.setdefault("locals", [])
            return data
        except (OSError, ValueError):
            return _default()


def save(data: dict[str, Any]) -> None:
    with _lock:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2))
        os.replace(tmp, STATE_FILE)


def remember_repo(repo: dict[str, Any]) -> None:
    owner = repo.get("owner", {}).get("login") if isinstance(repo.get("owner"), dict) else repo.get("owner")
    name = repo.get("name")
    if not owner or not name:
        return
    data = load()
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
    recent = [r for r in data["recent"] if r.get("full_name") != entry["full_name"]]
    recent.insert(0, entry)
    data["recent"] = recent[:12]
    save(data)


def add_local(entry: dict[str, Any]) -> None:
    data = load()
    locals_ = [r for r in data["locals"] if r.get("path") != entry.get("path")]
    locals_.insert(0, entry)
    data["locals"] = locals_[:20]
    save(data)


def remove_local(path: str) -> None:
    data = load()
    data["locals"] = [r for r in data["locals"] if r.get("path") != path]
    save(data)
