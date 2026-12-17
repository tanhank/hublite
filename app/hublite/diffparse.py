"""Turn unified diffs and GitHub patches into structured hunks for the UI.

Also reconstructs per-hunk / per-line patches so the UI can stage a subset of
changes with `git apply`. CRLF line endings are preserved because lines are
split on "\n" only (a trailing "\r" stays part of the line text).
"""
from __future__ import annotations

import re
from typing import Any

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@ ?(.*)$")


def _diff_lines(text: str) -> list[str]:
    lines = (text or "").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def parse_hunks(text: str) -> list[dict[str, Any]]:
    hunks: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    old_rem = new_rem = 0
    old_no = new_no = 0
    lines = _diff_lines(text)
    i = 0
    while i < len(lines):
        raw = lines[i]
        m = HUNK_RE.match(raw)
        if m:
            old_start = int(m.group(1))
            new_start = int(m.group(3))
            old_lines = int(m.group(2)) if m.group(2) is not None else 1
            new_lines = int(m.group(4)) if m.group(4) is not None else 1
            old_no, new_no = old_start, new_start
            old_rem, new_rem = old_lines, new_lines
            cur = {
                "header": m.group(5) or "",
                "old_start": old_start,
                "old_lines": old_lines,
                "new_start": new_start,
                "new_lines": new_lines,
                "lines": [],
            }
            hunks.append(cur)
            i += 1
            continue
        if raw.startswith("\\"):
            # "\ No newline at end of file" belongs to the previous line,
            # even when the marker follows the final line of the hunk.
            if cur is not None and cur["lines"]:
                cur["lines"][-1]["no_newline"] = True
            i += 1
            continue
        if cur is None:
            i += 1
            continue
        if old_rem <= 0 and new_rem <= 0:
            # The hunk is complete; the next line may start a new hunk.
            cur = None
            continue
        if raw.startswith("+"):
            if new_rem > 0:
                cur["lines"].append({"kind": "add", "old_no": None, "new_no": new_no, "text": raw[1:]})
                new_no += 1
                new_rem -= 1
        elif raw.startswith("-"):
            if old_rem > 0:
                cur["lines"].append({"kind": "del", "old_no": old_no, "new_no": None, "text": raw[1:]})
                old_no += 1
                old_rem -= 1
        elif raw.startswith(" "):
            if old_rem > 0 and new_rem > 0:
                cur["lines"].append({"kind": "ctx", "old_no": old_no, "new_no": new_no, "text": raw[1:]})
                old_no += 1
                new_no += 1
                old_rem -= 1
                new_rem -= 1
        elif raw == "":
            # Some patches omit the leading space on blank context lines.
            if old_rem > 0 and new_rem > 0:
                cur["lines"].append({"kind": "ctx", "old_no": old_no, "new_no": new_no, "text": ""})
                old_no += 1
                new_no += 1
                old_rem -= 1
                new_rem -= 1
        i += 1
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
    for line in _diff_lines(text):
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


def truncate_diff(text: str, limit: int) -> tuple[str, bool]:
    """Cut a diff at a line boundary so parsing never sees half a line."""
    if len(text) <= limit:
        return text, False
    cut = text.rfind("\n", 0, limit)
    if cut < 0:
        return "", True
    return text[: cut + 1], True


def _apply_selection(
    old_path: str | None,
    new_path: str | None,
    hunks: list[dict[str, Any]],
    selected: dict[int, set[int]] | None,
) -> str:
    """Build a unified patch containing all context lines and only the selected
    change (add/del) lines. `selected=None` keeps every change line."""
    all_changes = {(hi, li) for hi, h in enumerate(hunks) for li, ln in enumerate(h["lines"]) if ln["kind"] != "ctx"}
    if selected is None:
        chosen = all_changes
    else:
        chosen = {(hi, li) for hi, idxs in selected.items() for li in idxs if (hi, li) in all_changes}
    if not chosen:
        raise ValueError("No lines selected.")

    any_old_deleted = any(ln["kind"] == "del" for h in hunks for ln in h["lines"])
    all_old_deleted = all(
        (hi, li) in chosen
        for hi, h in enumerate(hunks)
        for li, ln in enumerate(h["lines"])
        if ln["kind"] == "del"
    )

    a_path = old_path or new_path or ""
    b_path = new_path or old_path or ""
    old_hdr = "/dev/null" if old_path is None else f"a/{old_path}"
    if new_path is None and any_old_deleted and not all_old_deleted:
        # Partial deletion: the file still exists, so use a normal header.
        new_hdr = f"b/{b_path}"
    elif new_path is None:
        new_hdr = "/dev/null"
    else:
        new_hdr = f"b/{new_path}"

    out = [f"diff --git a/{a_path} b/{b_path}", f"--- {old_hdr}", f"+++ {new_hdr}"]

    delta = 0
    for hi, h in enumerate(hunks):
        # Build the new-side patch lines. Old-side lines (context and all
        # deletions) stay as they are; an unselected deletion becomes context
        # because the line remains in the old file. Unselected additions are
        # dropped. Only selected deletions become "-" and selected additions
        # become "+".
        rendered: list[tuple[str, dict[str, Any]]] = []
        selected_here = 0
        for li, ln in enumerate(h["lines"]):
            kind = ln["kind"]
            picked = (hi, li) in chosen
            if kind == "ctx":
                rendered.append((" ", ln))
            elif kind == "del":
                if picked:
                    rendered.append(("-", ln))
                    selected_here += 1
                else:
                    rendered.append((" ", ln))
            elif kind == "add":
                if picked:
                    rendered.append(("+", ln))
                    selected_here += 1
        if selected_here == 0:
            continue
        # Old side is every context line (including converted deletions) plus
        # selected deletions, which equals the original hunk's old side.
        old_lines = sum(1 for p, ln in rendered if p != "+")
        new_lines = sum(1 for p, ln in rendered if p != "-")
        old_start = h["old_start"]
        new_start = old_start + delta
        adds = sum(1 for p, _ in rendered if p == "+")
        dels = sum(1 for p, _ in rendered if p == "-")
        header = f"@@ -{old_start},{old_lines} +{new_start},{new_lines} @@"
        if h.get("header"):
            header += f" {h['header']}"
        out.append(header)
        for prefix, ln in rendered:
            out.append(prefix + ln["text"])
            if ln.get("no_newline"):
                out.append("\\ No newline at end of file")
        delta += adds - dels
    return "\n".join(out) + "\n"


def reverse_diff(diff: dict[str, Any]) -> tuple[str | None, str | None, list[dict[str, Any]]]:
    """Swap old/new sides and add/del lines of a parsed diff."""
    hunks: list[dict[str, Any]] = []
    for h in diff["hunks"]:
        lines: list[dict[str, Any]] = []
        for ln in h["lines"]:
            kind = ln["kind"]
            if kind == "add":
                lines.append({"kind": "del", "old_no": ln["new_no"], "new_no": None, "text": ln["text"], **({"no_newline": True} if ln.get("no_newline") else {})})
            elif kind == "del":
                lines.append({"kind": "add", "old_no": None, "new_no": ln["old_no"], "text": ln["text"], **({"no_newline": True} if ln.get("no_newline") else {})})
            else:
                lines.append({"kind": "ctx", "old_no": ln["new_no"], "new_no": ln["old_no"], "text": ln["text"], **({"no_newline": True} if ln.get("no_newline") else {})})
        hunks.append({
            "header": h.get("header", ""),
            "old_start": h["new_start"],
            "old_lines": h["new_lines"],
            "new_start": h["old_start"],
            "new_lines": h["old_lines"],
            "lines": lines,
        })
    return diff.get("new_path"), diff.get("old_path"), hunks


def build_patch(
    old_path: str | None,
    new_path: str | None,
    hunks: list[dict[str, Any]],
    selected: dict[int, set[int]] | None = None,
) -> str:
    """Reconstruct a unified diff patch from parsed hunks.

    `selected` maps hunk index to the set of line indexes (within
    `hunk["lines"]`) to include. Context lines are always included. If
    `selected` is None, every change line is included.
    """
    return _apply_selection(old_path, new_path, hunks, selected)
