"""Bounded Git metadata checkpoint for an explicit handoff target.

No diffs, file contents, remotes, or credential configuration are collected.
A matching checkpoint means HEAD and status match, not byte-for-byte files.
"""
from __future__ import annotations
import hashlib
import shutil
import subprocess

from .core import NO_WINDOW


def checkpoint(root):
    git = shutil.which("git")
    if not git:
        return {"available": False}
    def call(*args):
        result = subprocess.run([git, "-C", str(root), "--no-optional-locks", "-c", "core.fsmonitor=false", *args],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=5, check=True,
                                creationflags=NO_WINDOW)
        return result.stdout
    try:
        head = call("rev-parse", "HEAD").strip().decode("ascii")
        status = call("status", "--porcelain=v1", "-z", "--untracked-files=normal")
        if len(status) > 1024 * 1024:
            return {"available": False}
        return {"available": True, "head": head, "status_sha256": hashlib.sha256(status).hexdigest()}
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return {"available": False}


def compare(expected, current):
    if not expected.get("available") or not current.get("available"):
        return "unavailable"
    return "matching-head-and-status" if expected == current else "changed-head-or-status"
