"""User-scoped, previewable connection of the four agents to HarnessDNA."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

from .adapters import AGENTS, discover
from .core import NO_WINDOW, SafetyError, atomic_write, data_directory

SERVER = "harnessdna_global"
MAX_CONFIG = 4 * 1024 * 1024


def executable_args(args):
    executable = Path(sys.executable).resolve()
    if getattr(sys, "frozen", False):
        if executable.stem.lower() != "hdna":
            name = "hdna.exe" if sys.platform == "win32" else "hdna"
            candidates = [executable.parent / name]
            if sys.platform == "darwin" and len(executable.parents) > 3:
                candidates.append(executable.parents[3] / name)
            executable = next((p for p in candidates if p.is_file()), None)
            if not executable:
                raise SafetyError("Keep the hdna companion executable beside HarnessDNA.")
        return [str(executable), *args]
    return [str(executable), str(Path(__file__).with_name("entry.py").resolve()), *args]


def server_args(*args):
    # Agents start MCP servers with a filtered environment (Codex drops most
    # variables), so pin the library location instead of relying on it.
    return executable_args(["--store", str(data_directory()), *args])


def config_paths(home=None, env=None):
    home = Path.home() if home is None else Path(home)
    env = os.environ if env is None else env
    claude_home = Path(env["CLAUDE_CONFIG_DIR"]).expanduser() if env.get("CLAUDE_CONFIG_DIR") else home
    return {
        "claude": claude_home / ".claude.json",
        "codex": Path(env.get("CODEX_HOME", str(home / ".codex"))).expanduser() / "config.toml",
        "cursor": home / ".cursor/mcp.json",
        "opencode": Path(env.get("XDG_CONFIG_HOME", str(home / ".config"))).expanduser() / "opencode/opencode.json",
    }


def _read(path):
    # Refuse symlinks/junctions in the config path itself. The application
    # only accesses explicitly configured user-level destinations.
    for part in (path, *path.parents):
        if part.is_symlink() or getattr(part, "is_junction", lambda: False)():
            raise SafetyError("Configuration is linked; merge the snippet manually.")
    if not path.exists():
        return None
    if not path.is_file():
        raise SafetyError("Configuration is not a regular file.")
    with path.open("rb") as file:
        data = file.read(MAX_CONFIG + 1)
    if len(data) > MAX_CONFIG:
        raise SafetyError("Configuration exceeds size limit; merge manually.")
    return data.decode("utf-8-sig")  # Windows editors often add a BOM.


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SafetyError("Config contains duplicate JSON keys; merge manually.")
        result[key] = value
    return result


def _is_ours(entry):
    """True for an entry written by HarnessDNA, wherever it was installed then."""
    if not isinstance(entry, dict):
        return False
    command, args = entry.get("command"), entry.get("args", [])
    parts = (command if isinstance(command, list) else [command]) + (args if isinstance(args, list) else [])
    if not parts or not all(isinstance(part, str) for part in parts):
        return False
    names = {re.split(r"[\\/]", part)[-1].lower() for part in parts}
    return "global-mcp" in parts and bool(names & {"entry.py", "hdna", "hdna.exe"})


def _refresh_toml(source, parsed, value):
    """Repoint our own table after the folder or Python moved; touch nothing else."""
    header = re.search(rf"^\[mcp_servers\.{SERVER}\][^\n]*\n", source, re.MULTILINE)
    conflict = SafetyError("Existing global HarnessDNA server differs; remove or update it manually.")
    if not header:
        raise conflict
    following = re.search(r"^\[", source[header.end():], re.MULTILINE)
    end = header.end() + following.start() if following else len(source)
    table = source[header.end():end]
    for key, pattern in (("command", r"^command[ \t]*=[^\r\n]*"), ("args", r"^args[ \t]*=[ \t]*\[.*?\][ \t]*(?=\r?$)")):
        line = f"{key} = {json.dumps(value[key], ensure_ascii=False)}"
        table = re.sub(pattern, lambda _: line, table, count=1, flags=re.MULTILINE | re.DOTALL)
    after = source[:header.end()] + table + source[end:]
    try:
        result = tomllib.loads(after)
    except tomllib.TOMLDecodeError:
        raise conflict from None
    parsed["mcp_servers"][SERVER].update(value)
    if result != parsed:
        raise conflict
    return after


def opencode_nested(doc, version=None):
    """OpenCode 2.x nests servers; it also reads the 1.x layout, so default to that."""
    if version is not None:
        return version == 2
    mcp = doc.get("mcp")
    return isinstance(mcp, dict) and isinstance(mcp.get("servers"), dict) and "type" not in mcp["servers"]


def opencode_file(path):
    """OpenCode creates opencode.jsonc on first run and it overrides opencode.json."""
    commented = path.with_suffix(".jsonc")
    return commented if commented.exists() else path


def _merge(agent, before, command, opencode_version):
    command, *args = command
    if agent == "codex":
        source = before or ""
        parsed = tomllib.loads(source)
        existing = parsed.get("mcp_servers", {}).get(SERVER)
        value = {"command": command, "args": args}
        if existing is not None:
            if existing == value:
                return before
            if not _is_ours(existing):
                raise SafetyError("Existing global HarnessDNA server differs; remove or update it manually.")
            return _refresh_toml(source, parsed, value)
        # TOML basic string escapes follow JSON for these path and argument values.
        block = f"[mcp_servers.{SERVER}]\ncommand = {json.dumps(command, ensure_ascii=False)}\nargs = {json.dumps(args, ensure_ascii=False)}\n"
        after = source + ("\n\n" if source else "") + block
        tomllib.loads(after)
        return after
    doc = json.loads(before, object_pairs_hook=_unique) if before is not None else {}
    if not isinstance(doc, dict):
        raise SafetyError("Expected JSON object.")
    parent = doc
    if agent == "opencode":
        nested = opencode_nested(doc, opencode_version)
        keys = ("mcp", "servers") if nested else ("mcp",)
        value = {"type": "local", "command": [command, *args]}
        if not nested:
            value["enabled"] = True
        if isinstance(doc.get("mcp"), dict):
            old = doc["mcp"]
            if opencode_version == 2 and any(k != "servers" for k in old):
                raise SafetyError("OpenCode MCP schema may be v1; choose version 1 explicitly.")
            if opencode_version == 1 and "servers" in old:
                raise SafetyError("OpenCode MCP schema appears to be v2.")
    else:
        keys = ("mcpServers",)
        value = {"command": command, "args": args}
        if agent == "claude":
            value["type"] = "stdio"
    for key in keys:
        parent = parent.setdefault(key, {})
        if not isinstance(parent, dict):
            raise SafetyError("Invalid MCP settings; merge manually.")
    if SERVER in parent:
        current = parent[SERVER]
        if isinstance(current, dict) and all(current.get(key) == item for key, item in value.items()):
            return before
        if not _is_ours(current):
            raise SafetyError("Existing global HarnessDNA server differs; review it manually.")
        value = {**current, **value}
    parent[SERVER] = value
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"


def prepare(agents, paths=None, opencode_version=None):
    if not agents or any(a not in AGENTS for a in agents):
        raise SafetyError("Select at least one supported agent.")
    paths = config_paths() if paths is None else paths
    results = []
    for agent in dict.fromkeys(agents):
        path = opencode_file(paths[agent]) if agent == "opencode" else paths[agent]
        command = server_args("global-mcp", "--agent", agent)
        row = {"agent": agent, "path": str(path), "status": "ready", "detail": ""}
        try:
            before = _read(path)
            after = _merge(agent, before, command, opencode_version)
            row.update(before=before, after=after, status="configured" if after == before else "ready")
        except (SafetyError, OSError, ValueError, TypeError, AttributeError) as exc:
            if path.suffix == ".jsonc" and isinstance(exc, json.JSONDecodeError):
                snippet = json.dumps({"mcp": {SERVER: {"type": "local", "command": command, "enabled": True}}})
                exc = SafetyError(f"File has comments that would be lost. Add this yourself: {snippet}")
            row.update(status="blocked", detail=str(exc) if isinstance(exc, SafetyError) else "Unsupported or invalid configuration; review manually.")
        results.append(row)
    return results


def public(rows):
    # Never expose whole config files, which may contain third-party credentials.
    return [{key: row.get(key, "") for key in ("agent", "path", "status", "detail")} for row in rows]


def apply(rows):
    for row in rows:
        if row["status"] != "ready":
            continue
        try:
            path = Path(row["path"])
            if _read(path) != row["before"]:
                raise SafetyError("Configuration changed after preview; try activation again.")
            atomic_write(path, row["after"])
            row["status"] = "configured"
        except (OSError, SafetyError, UnicodeError) as exc:
            row.update(status="blocked", detail=str(exc) if isinstance(exc, SafetyError) else "Write failed; review configuration.")
    return public(rows)


def _registered(agent, path):
    text = _read(path)
    if text is None:
        return None
    if agent == "codex":
        return tomllib.loads(text).get("mcp_servers", {}).get(SERVER)
    if path.suffix == ".jsonc":  # Whole-line comments only; enough to read our entry back.
        text = re.sub(r"^\s*//[^\n]*$", "", text, flags=re.MULTILINE)
    doc = json.loads(text)
    if agent != "opencode":
        return doc.get("mcpServers", {}).get(SERVER)
    mcp = doc.get("mcp", {})
    return (mcp["servers"] if opencode_nested(doc) else mcp).get(SERVER)


def diagnose(agents, paths=None, timeout=20):
    """Start each registered server exactly as the agent would and list its tools."""
    paths = config_paths() if paths is None else paths
    request = "".join(json.dumps(message) + "\n" for message in (
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "hdna-doctor", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
    results = []
    for agent in dict.fromkeys(agents):
        path = opencode_file(paths[agent]) if agent == "opencode" else paths[agent]
        row = {"agent": agent, "path": str(path), "status": "not registered", "detail": "Run activation for this agent."}
        results.append(row)
        try:
            entry = _registered(agent, path)
            if entry is None:
                continue
            if not _is_ours(entry):
                row.update(status="failed", detail="The harnessdna_global entry was not written by HarnessDNA; not running it.")
                continue
            command = entry["command"] if isinstance(entry["command"], list) else [entry["command"], *entry.get("args", [])]
            output = subprocess.run(command, input=request, capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=timeout, creationflags=NO_WINDOW)
            replies = [json.loads(line) for line in output.stdout.splitlines() if line.strip()]
            tools = [tool["name"] for reply in replies if reply.get("id") == 2 for tool in reply["result"]["tools"]]
            if "session_attachment_get" in tools:
                row.update(status="working", detail="Server starts and answers. Restart the agent if it does not list harnessdna_global.")
            else:
                row.update(status="failed", detail="Server started but did not answer. Activate again to refresh the entry.")
        except FileNotFoundError:
            row.update(status="failed", detail="Registered Python or HarnessDNA folder no longer exists. Activate again to refresh the entry.")
        except subprocess.TimeoutExpired:
            row.update(status="failed", detail="Server did not answer in time.")
        except (SafetyError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            row.update(status="failed", detail=str(exc) if isinstance(exc, SafetyError) else "Configuration could not be read.")
    return results


DEFAULTS = {"agents": [], "auto_capture": False, "opencode_cli": False, "auto_context": False}


def settings_path(store):
    return store.directory / "activation.json"


def load_settings(store):
    try:
        doc = json.loads(settings_path(store).read_text(encoding="utf-8"))
        if not isinstance(doc, dict):
            return dict(DEFAULTS, agents=[])
        agents = doc.get("agents", [])
        if not isinstance(agents, list):
            agents = []
        return {"agents": [a for a in agents if isinstance(a, str) and a in AGENTS],
                "auto_capture": doc.get("auto_capture") is True, "opencode_cli": doc.get("opencode_cli") is True,
                "auto_context": doc.get("auto_context") is True}
    except (OSError, ValueError):
        return dict(DEFAULTS, agents=[])


def save_settings(store, agents, auto_capture, opencode_cli=False, auto_context=False):
    if any(a not in AGENTS for a in agents):
        raise SafetyError("Invalid activation agent selection.")
    atomic_write(settings_path(store), json.dumps({"agents": list(dict.fromkeys(agents)), "auto_capture": bool(auto_capture),
                                                  "opencode_cli": bool(opencode_cli), "auto_context": bool(auto_context)}, indent=2) + "\n")


def detected_agents():
    return [row["id"] for row in discover() if row["detected"]]
