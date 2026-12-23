"""Portable profiles and explicit MCP registration snippets."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from .core import SafetyError, safe_path, atomic_write, read_file
from .adapters import AGENTS

PROFILE = ".harnessdna/profile.json"


def profile(root):
    raw = read_file(safe_path(root, PROFILE))
    if raw is None:
        return {"version": 1, "agents": list(AGENTS), "watch_interval_seconds": 5}
    result = json.loads(raw)
    if not isinstance(result, dict) or result.get("version") != 1:
        raise SafetyError("Unsupported profile version.")
    agents = result.get("agents")
    interval = result.get("watch_interval_seconds", 5)
    if not isinstance(agents, list) or not agents or any(not isinstance(a, str) or a not in AGENTS for a in agents):
        raise SafetyError("Profile agents must be supported agent IDs.")
    if type(interval) is not int or not 2 <= interval <= 3600:
        raise SafetyError("Watch interval must be 2–3600 seconds.")
    return {"version": 1, "agents": list(dict.fromkeys(agents)), "watch_interval_seconds": interval}


def init(root):
    path = safe_path(root, PROFILE)
    if not path.exists():
        atomic_write(path, json.dumps(profile(root), indent=2) + "\n")
    return path


def mcp_snippets(root):
    from .activation import server_args
    command, *args = server_args("--project", str(root), "mcp")
    entry = {"command": command, "args": args}
    quote = lambda value: json.dumps(value, ensure_ascii=False)
    return {
        "claude_project_mcp_json": {"mcpServers": {"harnessdna": entry}},
        "cursor_project_mcp_json": {"mcpServers": {"harnessdna": entry}},
        "codex_config_toml": "[mcp_servers.harnessdna]\ncommand = " + quote(command) + "\nargs = [" + ", ".join(map(quote, args)) + "]\n",
        "opencode_v2": {"mcp": {"servers": {"harnessdna": {"type": "local", "command": [command, *args]}}}},
        "opencode_v1": {"mcp": {"harnessdna": {"type": "local", "command": [command, *args], "enabled": True}}},
    }


def registration_plan(root, agents, opencode_version=None):
    """Merge only the HarnessDNA MCP entry into recognized project formats.

    Existing conflicting entries, JSONC, TOML with ambiguous tables, or detected
    secrets cause a refusal; no global settings are accessed.
    """
    import tomllib
    from .activation import opencode_nested
    from .core import digest, redact
    snippets = mcp_snippets(root)
    steps = []
    for agent in list(dict.fromkeys(agents)):
        if agent == "claude":
            relative, keys, entry = ".mcp.json", ["mcpServers"], snippets["claude_project_mcp_json"]["mcpServers"]["harnessdna"]
        elif agent == "cursor":
            relative, keys, entry = ".cursor/mcp.json", ["mcpServers"], snippets["cursor_project_mcp_json"]["mcpServers"]["harnessdna"]
        elif agent == "opencode":
            relative = "opencode.json"
            raw = read_file(safe_path(root, "opencode.jsonc"))
            if raw is not None:
                relative = "opencode.jsonc"
            else:
                raw = read_file(safe_path(root, relative))
            try:
                current = json.loads(raw) if raw is not None else {}
            except json.JSONDecodeError:
                raise SafetyError(f"{relative} has comments or invalid JSON; merge the generated snippet manually.") from None
            nested = opencode_nested(current if isinstance(current, dict) else {}, opencode_version)
            keys = ["mcp", "servers"] if nested else ["mcp"]
            entry = snippets["opencode_v2"]["mcp"]["servers"]["harnessdna"] if nested else snippets["opencode_v1"]["mcp"]["harnessdna"]
        elif agent == "codex":
            relative = ".codex/config.toml"
        else:
            raise SafetyError("Unsupported agent.")
        before = read_file(safe_path(root, relative))
        if before is not None and redact(before)[1]:
            raise SafetyError(f"Possible credential in {relative}; merge manually instead.")
        if agent == "codex":
            old = before or ""
            parsed = tomllib.loads(old)
            existing = parsed.get("mcp_servers", {}).get("harnessdna")
            desired = tomllib.loads(snippets["codex_config_toml"])["mcp_servers"]["harnessdna"]
            if existing == desired:
                continue
            if existing is not None:
                raise SafetyError("Existing Codex HarnessDNA config differs; merge manually.")
            after = old + (("\n" if old.endswith("\n") else "\n\n") if old else "") + snippets["codex_config_toml"]
            tomllib.loads(after)
        else:
            document = json.loads(before) if before is not None else {}
            if not isinstance(document, dict):
                raise SafetyError(f"Invalid JSON object: {relative}")
            parent = document
            for key in keys:
                parent = parent.setdefault(key, {})
                if not isinstance(parent, dict):
                    raise SafetyError(f"Invalid container {key} in {relative}")
            existing = parent.get("harnessdna")
            if existing == entry:
                continue
            if "harnessdna" in parent:
                raise SafetyError(f"Existing HarnessDNA MCP entry conflicts in {relative}.")
            parent["harnessdna"] = entry
            after = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
        steps.append({"path": relative, "before": before, "after": after,
                      "expected": digest(before) if before is not None else None})
    return steps
