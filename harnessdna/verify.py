"""Check what earlier chats did against the machine as it is now.

Agents write their file edits to their own archives as structured tool records,
so no guessing from prose is needed. Only metadata is read here: file contents
are never opened and nothing from a transcript is executed.
"""
from __future__ import annotations

from datetime import datetime, timezone
import os
import re
import shutil
import subprocess

from .core import NO_WINDOW, redact

TOLERANCE = 3  # Seconds between a tool writing a file and logging it.
MAX_FILES_PER_SESSION = 500
CLAUDE_EDITS = {"Write": "file_path", "Edit": "file_path", "MultiEdit": "file_path", "NotebookEdit": "notebook_path"}
OPENCODE_EDITS = {"write", "edit", "multiedit"}
CURSOR_EDITS = {"write", "strreplace", "searchreplace", "editfile", "editnotebook", "multiedit", "delete", "deletefile"}


def seconds(value):
    """ISO text or epoch milliseconds to epoch seconds; None when absent."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value / 1000
    try:
        stamp = datetime.fromisoformat(value)
        return (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).timestamp()
    except (TypeError, ValueError):
        return None


class Edits:
    """Last successful edit of each file in one session."""

    def __init__(self, directory=""):
        self.directory = directory
        self.pending = {}
        self.files = {}

    def add(self, path, action, start=None, end=None):
        if not isinstance(path, str) or not path or len(path) > 4096:
            return
        if not os.path.isabs(path):
            if not os.path.isabs(self.directory):
                return
            path = os.path.join(self.directory, path)
        self.files.pop(path, None)
        self.files[path] = (os.path.normpath(path), action, start, end if end is not None else start)

    def result(self):
        return tuple(self.files.values())[-MAX_FILES_PER_SESSION:]

    def claude(self, row, content):
        """A tool_use counts only once its tool_result reports success."""
        stamp = seconds(row.get("timestamp"))
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use" and block.get("name") in CLAUDE_EDITS and isinstance(block.get("input"), dict):
                self.pending[str(block.get("id"))] = (block["input"].get(CLAUDE_EDITS[block["name"]]), stamp)
            elif block.get("type") == "tool_result":
                found = self.pending.pop(str(block.get("tool_use_id")), None)
                if found and block.get("is_error") is not True:
                    self.add(found[0], "edit", found[1], stamp)

    def codex(self, payload, stamp):
        item = payload.get("item") if payload.get("type") == "item_completed" else None
        if isinstance(item, dict) and item.get("type") == "FileChange" and item.get("status") == "completed":
            changes, start, end = item.get("changes"), seconds(payload.get("started_at_ms")), seconds(payload.get("completed_at_ms"))
        elif payload.get("type") == "patch_apply_end" and payload.get("success") is True:
            changes, start, end = payload.get("changes"), None, None
        else:
            return
        end = end if end is not None else seconds(stamp)
        for path, change in changes.items() if isinstance(changes, dict) else []:
            change = change if isinstance(change, dict) else {}
            moved = change.get("move_path")
            self.add(path, "delete" if change.get("type") == "delete" or moved else "edit", start, end)
            if moved:
                self.add(moved, "edit", start, end)

    def opencode(self, part):
        state = part.get("state") if isinstance(part.get("state"), dict) else {}
        if part.get("type") != "tool" or state.get("status") != "completed":
            return
        clock = state.get("time") if isinstance(state.get("time"), dict) else {}
        start, end = seconds(clock.get("start")), seconds(clock.get("end"))
        if part.get("tool") in OPENCODE_EDITS and isinstance(state.get("input"), dict):
            self.add(state["input"].get("filePath"), "edit", start, end)
        elif part.get("tool") in {"apply_patch", "patch"} and isinstance(state.get("metadata"), dict):
            for change in state["metadata"].get("files") or []:
                if isinstance(change, dict):
                    self.add(change.get("movePath") or change.get("filePath"),
                             "delete" if change.get("type") == "delete" else "edit", start, end)

    def cursor(self, content):
        """Cursor records neither results nor times, so these stay unconfirmed."""
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict) or block.get("type") != "tool_use" or not isinstance(block.get("input"), dict):
                continue
            name = re.sub(r"[^a-z]", "", str(block.get("name")).lower())
            if name in CURSOR_EDITS:
                given = block["input"]
                self.add(next((given[k] for k in ("path", "file_path", "target_file", "target_notebook") if given.get(k)), None),
                         "delete" if name.startswith("delete") else "edit")


def _when(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat(timespec="seconds")


def file_state(path, action, start, end, later=None):
    """Compare one recorded edit with the disk. ``later`` is (agent, time) or None."""
    if path.startswith(("\\\\", "//")):
        return "unknown", "network path not checked"
    try:
        modified = os.stat(path).st_mtime
    except (FileNotFoundError, NotADirectoryError):
        return ("same", "still deleted") if action == "delete" else ("missing", "file no longer exists")
    except (OSError, ValueError):
        return "unknown", "file could not be checked"
    if action == "delete":
        return "changed", "deleted in this chat but exists again"
    if later:
        return "changed", f"edited later by {later[0]} at {_when(later[1])}"
    if end is None:
        return "unknown", f"edit time not recorded; file last modified {_when(modified)}"
    if modified > end + TOLERANCE:
        return "changed", f"modified after this chat edited it, at {_when(modified)}"
    if modified < (start if start is not None else end) - TOLERANCE:
        return "changed", f"replaced by an older copy dated {_when(modified)}"
    return "same", "not modified since this chat edited it"


def commits_since(root, since):
    """Subjects of commits made after ``since``; None when Git cannot tell."""
    git = shutil.which("git")
    if not git or not (root / ".git").exists():
        return None
    try:
        output = subprocess.run([git, "-C", str(root), "--no-optional-locks", "-c", "core.fsmonitor=false", "log",
                                 f"--since={since}", "--max-count=20", "--format=%h %cI %s"],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=True, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    return [redact(line[:200])[0] for line in output.stdout.decode("utf-8", "replace").splitlines()]
