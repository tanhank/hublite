"""Turn unified diffs and GitHub patches into structured hunks for the UI."""
from __future__ import annotations

import re
from typing import Any

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")


def parse_hunks(text: str) -> list[dict[str, Any]]:
    hunks: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    old_no = new_no = 0
    for raw in (text or "").splitlines():
        m = HUNK_RE.match(raw)
        if m:
            old_start = int(m.group(1))
            new_start = int(m.group(3))
            old_no, new_no = old_start, new_start
            cur = {
                "header": m.group(5) or "",
                "old_start": old_start,
                "old_lines": int(m.group(2) or 1),
                "new_start": new_start,
                "new_lines": int(m.group(4) or 1),
                "lines": [],
            }
            hunks.append(cur)
            continue
        if cur is None:
            continue
        if raw.startswith("\\"):
            continue
        if raw.startswith("+"):
            cur["lines"].append({"kind": "add", "old_no": None, "new_no": new_no, "text": raw[1:]})
            new_no += 1
        elif raw.startswith("-"):
            cur["lines"].append({"kind": "del", "old_no": old_no, "new_no": None, "text": raw[1:]})
            old_no += 1
        elif raw.startswith(" "):
            cur["lines"].append({"kind": "ctx", "old_no": old_no, "new_no": new_no, "text": raw[1:]})
            old_no += 1
            new_no += 1
        elif raw == "":
            # Some patches omit the leading space on blank context lines.
            cur["lines"].append({"kind": "ctx", "old_no": old_no, "new_no": new_no, "text": ""})
            old_no += 1
            new_no += 1
    return hunks


def stats(hunks: list[dict[str, Any]]) -> tuple[int, int]:
    adds = sum(1 for h in hunks for ln in h["lines"] if ln["kind"] == "add")
    dels = sum(1 for h in hunks for ln in h["lines"] if ln["kind"] == "del")
    return adds, dels


def _clean_path(raw: str) -> str:
    raw = raw.strip().split("\t")[0]
    if raw.startswith('"') and raw.endswith('"'):
        raw = raw[1:-1]
    if raw == "/dev/null":
        return raw
    if raw.startswith(("a/", "b/")):
        raw = raw[2:]
    return raw


def parse_git_diff(text: str) -> dict[str, Any]:
    """Parse a single-file `git diff` output."""
    binary = "Binary files " in text or "GIT binary patch" in text
    old_path = new_path = None
    for line in text.splitlines():
        if line.startswith("--- "):
            old_path = _clean_path(line[4:])
        elif line.startswith("+++ "):
            new_path = _clean_path(line[4:])
    if old_path == "/dev/null":
        old_path = None
    if new_path == "/dev/null":
        new_path = None
    hunks = parse_hunks(text)
    adds, dels = stats(hunks)
    return {
        "old_path": old_path,
        "new_path": new_path,
        "binary": binary,
        "hunks": hunks,
        "additions": adds,
        "deletions": dels,
        "empty": not hunks and not binary,
    }
