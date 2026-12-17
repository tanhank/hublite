"""GitHub token discovery and storage.

Order: HUBLITE_TOKEN env var -> token saved by HubLite in the OS keyring ->
the GitHub CLI's stored login (`gh auth token`). Tokens never reach the web UI.
"""
from __future__ import annotations

import os
import subprocess
import threading

try:
    import keyring  # type: ignore[import-untyped]
except ImportError:
    keyring = None  # type: ignore[assignment]

SERVICE = "hublite"
ACCOUNT = "github-token"

_lock = threading.Lock()
_token: str | None = None
_source: str = "none"
_loaded = False


def _gh_token() -> str | None:
    try:
        out = subprocess.run(
            ["gh", "auth", "token"], capture_output=True, text=True, timeout=12, check=False
        )
        token = out.stdout.strip()
        return token or None
    except (OSError, subprocess.SubprocessError):
        return None


def _keyring_token() -> str | None:
    if keyring is None:
        return None
    try:
        return keyring.get_password(SERVICE, ACCOUNT) or None
    except Exception:
        return None


def _load(force: bool = False) -> None:
    global _token, _source, _loaded
    with _lock:
        if _loaded and not force:
            return
        env = os.environ.get("HUBLITE_TOKEN", "").strip()
        if env:
            _token, _source = env, "environment"
        else:
            saved = _keyring_token()
            if saved:
                _token, _source = saved, "keychain"
            else:
                gh = _gh_token()
                _token, _source = (gh, "gh") if gh else (None, "none")
        _loaded = True


def get_token() -> str | None:
    _load()
    return _token


def source() -> str:
    _load()
    return _source


def reload_token() -> str | None:
    """Force re-discovery of the token from env, keyring, or `gh auth token`."""
    _load(force=True)
    return _token


def save_token(token: str) -> None:
    global _token, _source, _loaded
    if keyring is None:
        raise RuntimeError(
            "Python `keyring` package is not installed. Install `python3-keyring` (or `pip install keyring`), "
            "or authenticate via `gh auth login` / `HUBLITE_TOKEN`."
        )
    token = token.strip()
    keyring.set_password(SERVICE, ACCOUNT, token)
    with _lock:
        _token, _source, _loaded = token, "keychain", True


def clear_saved_token() -> None:
    global _loaded
    if keyring is not None:
        try:
            keyring.delete_password(SERVICE, ACCOUNT)
        except Exception:
            pass
    with _lock:
        _loaded = False
    _load(force=True)
