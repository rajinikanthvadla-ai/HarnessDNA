"""Portable handoff summaries; no provider-specific session replay."""
from __future__ import annotations

import shutil
import subprocess

from .adapters import AGENTS
from .core import NO_WINDOW, SafetyError, redact
from .sync import context


def git_summary(root) -> str:
    git = shutil.which("git")
    if not git:
        return "Git unavailable."
    try:
        output = subprocess.run([git, "-C", str(root), "--no-optional-locks", "status", "--short", "--branch"],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=5, check=False, creationflags=NO_WINDOW)
        if output.returncode:
            return "Git status unavailable."
        # Do not read source diffs, untracked file contents, remotes or credential configuration.
        return redact(output.stdout[:8000])[0] or "Clean working tree."
    except (OSError, subprocess.TimeoutExpired):
        return "Git status unavailable."


def handoff(store, project, root, source: str, destination: str, task: str) -> str:
    if source not in AGENTS or destination not in AGENTS or source == destination:
        raise SafetyError("Choose two different supported agents.")
    task = task.strip()
    if not task or len(task) > 8000:
        raise SafetyError("Task summary must contain 1–8000 characters.")
    task = redact(task)[0]
    status = "\n".join("> " + line for line in git_summary(root).splitlines())
    task = "\n".join("> " + line for line in task.splitlines())
    return f"""# HarnessDNA handoff

From {AGENTS[source]['label']} to {AGENTS[destination]['label']}

## Current task and next steps

{task}

## Working tree status

{status}

## Approved reference memory

{context(store, project)}

Review the current files and tests before continuing. This is a portable summary, not an imported conversation or a permission grant.
"""
