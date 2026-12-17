"""Version-conscious project adapters. Never read credential stores or session databases."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from .core import SafetyError, START, END, safe_path, read_file


AGENTS = {
    "claude": {"label": "Claude Code", "commands": ("claude",), "home": ".claude", "rule": "CLAUDE.md"},
    "codex": {"label": "Codex", "commands": ("codex",), "home": ".codex", "rule": "AGENTS.md"},
    "cursor": {"label": "Cursor", "commands": ("cursor",), "home": ".cursor", "rule": ".cursor/rules/harnessdna.mdc"},
    "opencode": {"label": "OpenCode", "commands": ("opencode",), "home": ".config/opencode", "rule": "AGENTS.md"},
}


def discover(root: Path | None = None) -> list[dict]:
    result = []
    for name, agent in AGENTS.items():
        directories = [Path.home() / agent["home"]]
        if name == "codex" and os.environ.get("CODEX_HOME"):
            directories.append(Path(os.environ["CODEX_HOME"]))
        if name == "opencode":
            directories.append(Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))) / "opencode")
        if name == "cursor" and os.name == "nt":
            directories.append(Path(os.environ.get("APPDATA", str(Path.home() / "AppData/Roaming"))) / "Cursor")
        executable = next((p for cmd in agent["commands"] if (p := shutil.which(cmd))), None)
        detected = [str(p) for p in directories if p.is_dir()]
        project_rule = bool(root and (root / agent["rule"]).is_file())
        result.append({"id": name, "label": agent["label"], "executable": executable,
                       "config_dirs": detected, "project_rule": project_rule,
                       "detected": bool(executable or detected or project_rule)})
    return result


def unmanaged(value: str) -> str:
    if START not in value and END not in value:
        return value
    if value.count(START) != 1 or value.count(END) != 1 or value.index(START) >= value.index(END):
        raise SafetyError("Malformed HarnessDNA markers; repair manually.")
    return value[:value.index(START)] + value[value.index(END) + len(END):]


def rule_sources(root: Path):
    paths = {"CLAUDE.md": "claude", "AGENTS.md": "shared", ".cursorrules": "cursor"}
    cursor = safe_path(root, ".cursor/rules")
    if cursor.is_dir():
        for path in sorted(cursor.glob("*.mdc"))[:100]:
            if path.name != "harnessdna.mdc":
                paths[path.relative_to(root).as_posix()] = "cursor"
    for folder, agent in ((".claude/skills", "claude"), (".cursor/skills", "cursor"), (".agents/skills", "shared"), (".opencode/skills", "opencode")):
        path = safe_path(root, folder)
        if path.is_dir():
            for child in sorted(path.iterdir())[:100]:
                relative = (child / "SKILL.md").relative_to(root).as_posix()
                paths[relative] = f"{agent}:skill"
    for relative, source in paths.items():
        text = read_file(safe_path(root, relative))
        if text is not None:
            text = unmanaged(text).strip()
            if text:
                yield relative, source, text
