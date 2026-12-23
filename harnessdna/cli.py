"""Command-line interface; all mutations are project-scoped."""
from __future__ import annotations

import argparse
import difflib
import json
from pathlib import Path
import sqlite3
import sys
import time

from . import __version__
from .adapters import AGENTS, discover
from .config import init, profile, mcp_snippets, registration_plan
from .core import SafetyError, Store
from .handoff import handoff
from .mcp import serve
from .sync import capture, plan, apply
from .sessions import SessionStore, PARSERS
from . import activation
from .rescue import rescue


def parser():
    p = argparse.ArgumentParser(prog="hdna", description="One Intelligence. Every Agent.")
    p.add_argument("--project", default=".", help="Existing project directory")
    p.add_argument("--store", type=Path, help="Library directory (default: HARNESSDNA_HOME or the per-user data directory)")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="action", required=True)
    sub.add_parser("init")
    sub.add_parser("discover")
    sub.add_parser("capture", help="Import project rules and skills as pending memory")
    add = sub.add_parser("remember")
    add.add_argument("body")
    add.add_argument("--kind", choices=["note", "rule", "handoff", "skill"], default="note")
    ls = sub.add_parser("memory")
    ls.add_argument("--state", choices=["pending", "approved", "rejected"])
    ls.add_argument("--query", default="")
    for action in ("approve", "reject"):
        review = sub.add_parser(action)
        review.add_argument("id", type=int)
        if action == "approve":
            review.add_argument("--allow-flagged", action="store_true")
    sync = sub.add_parser("sync", help="Preview by default; --apply writes managed blocks")
    sync.add_argument("--apply", action="store_true")
    sync.add_argument("--agents", nargs="+", choices=list(AGENTS))
    sub.add_parser("history")
    rollback = sub.add_parser("rollback")
    rollback.add_argument("id", type=int)
    watch = sub.add_parser("watch", help="Poll and capture updates; optionally apply approved context")
    watch.add_argument("--apply", action="store_true")
    h = sub.add_parser("handoff")
    h.add_argument("source", choices=list(AGENTS))
    h.add_argument("destination", choices=list(AGENTS))
    h.add_argument("--task", required=True)
    sub.add_parser("mcp-config")
    config = sub.add_parser("configure-mcp", help="Preview local project MCP registration")
    config.add_argument("--agents", nargs="+", choices=list(AGENTS))
    config.add_argument("--opencode-version", type=int, choices=[1, 2], help="Force a layout; detected by default")
    config.add_argument("--apply", action="store_true")
    sub.add_parser("mcp")
    sub.add_parser("desktop")
    res = sub.add_parser("rescue", help="Agent stopped mid-task? Continue its last chat of this project in another agent")
    res.add_argument("--workspace", default=".", help="Project folder (default: current folder)")
    res.add_argument("--from", dest="source", choices=list(PARSERS), default="", help="Only take over a chat from this agent")
    res.add_argument("--to", dest="target", choices=list(AGENTS), default="", help="Agent to continue in; asked when omitted")
    res.add_argument("--query", default="", help="Word or phrase the chat must contain")
    res.add_argument("--no-start", action="store_true", help="Only write the hand-over file and print the prompt")
    res.add_argument("--yes", action="store_true", help="Consent to reading local chats and handing them to --to without asking")
    activate = sub.add_parser("activate", help="Connect agents once for every project")
    activate.add_argument("--agents", nargs="+", choices=list(AGENTS))
    activate.add_argument("--apply", action="store_true", help="Write selected user-level MCP registrations")
    activate.add_argument("--capture", action="store_true", help="Consent to index selected local conversation archives now and on future desktop launches")
    activate.add_argument("--auto", action="store_true", help="Automatic mode: --capture, and connected agents may fetch earlier chats of the project they are open in")
    activate.add_argument("--opencode-cli", action="store_true", help="Also consent to local OpenCode CLI export")
    activate.add_argument("--opencode-version", type=int, choices=[1, 2], help="Force a layout; detected by default")
    doctor = sub.add_parser("doctor", help="Check that each agent's registered HarnessDNA server really starts")
    doctor.add_argument("--agents", nargs="+", choices=list(AGENTS))
    gmcp = sub.add_parser("global-mcp", help="User-scoped MCP connection")
    gmcp.add_argument("--agent", required=True, choices=list(AGENTS))
    sessions = sub.add_parser("sessions", help="Universal session library (no project registration required)")
    cmds = sessions.add_subparsers(dest="session_action", required=True)
    for name in ("scan", "watch"):
        scan = cmds.add_parser(name, help="Import authorized local session archives")
        scan.add_argument("--agents", nargs="+", choices=list(PARSERS), default=list(PARSERS))
        scan.add_argument("--consent", action="store_true", help="Allow reading local chat history")
        scan.add_argument("--opencode-cli", action="store_true", help="Also invoke the local OpenCode session export CLI (opt-in)")
        if name == "watch":
            scan.add_argument("--interval", type=int, default=10)
    imp = cmds.add_parser("import")
    imp.add_argument("agent", choices=list(PARSERS))
    imp.add_argument("file")
    imp.add_argument("--workspace", default="", help="Workspace metadata for Cursor exports")
    ls = cmds.add_parser("list")
    ls.add_argument("--query", default="")
    ls.add_argument("--agent", choices=list(PARSERS), default="")
    ls.add_argument("--workspace", default="")
    ls.add_argument("--limit", type=int, default=100)
    cmds.add_parser("projects")
    cmds.add_parser("reads", help="Show which chats agents fetched in automatic mode")
    check = cmds.add_parser("check", help="Compare files edited in a project's recent chats with the disk now")
    check.add_argument("--workspace", default=".")
    check.add_argument("--query", default="")
    show = cmds.add_parser("show")
    show.add_argument("id")
    show.add_argument("--offset", type=int, default=0)
    show.add_argument("--limit", type=int, default=200)
    att = cmds.add_parser("attach")
    att.add_argument("ids", nargs="+")
    att.add_argument("--to", required=True, choices=list(AGENTS))
    att.add_argument("--target-project", required=True)
    att.add_argument("--allow-cross-project", action="store_true")
    forget = cmds.add_parser("forget")
    forget.add_argument("id")
    forget.add_argument("--yes", action="store_true")
    notes = cmds.add_parser("global-memory")
    notes.add_argument("--add")
    notes.add_argument("--query", default="")
    notes.add_argument("--delete", type=int)
    return p


def display(value):
    print(json.dumps(value, indent=2, ensure_ascii=True))


def session_command(args, store):
    hub = SessionStore(store)
    action = args.session_action
    if action in {"scan", "watch"}:
        if not args.consent:
            raise SafetyError("Session archives contain private chats. Pass --consent only after reviewing SECURITY.md.")
        if action == "watch" and not 2 <= args.interval <= 3600:
            raise SafetyError("Watch interval must be 2–3600 seconds.")
        while True:
            display(hub.scan(args.agents))
            if args.opencode_cli and "opencode" in args.agents:
                display({"opencode_cli": hub.refresh_opencode()})
            if action == "scan":
                break
            time.sleep(args.interval)
    elif action == "import":
        ident, changed = hub.ingest(args.agent, args.file, args.workspace, force=True)
        display({"id": ident, "updated": changed})
    elif action == "list":
        display(hub.list(args.query, args.agent, args.workspace, args.limit))
    elif action == "projects":
        display(hub.projects())
    elif action == "check":
        found = hub.continue_work("user", str(Path(args.workspace).expanduser().resolve()), args.query)
        for row in found["conversations"]:
            del row["text"]
        display(found)
    elif action == "reads":
        display(hub.auto_reads())
    elif action == "show":
        display(hub.get(args.id, args.limit, args.offset))
    elif action == "attach":
        display(hub.attach(args.ids, args.to, args.target_project, args.allow_cross_project))
    elif action == "forget":
        if not args.yes:
            raise SafetyError("Forgetting deletes indexed chat and related attachments. Confirm with --yes.")
        hub.forget(args.id)
        display({"forgotten": args.id})
    elif action == "global-memory":
        if args.add is not None and args.delete is not None:
            raise SafetyError("Choose either add or delete.")
        if args.add is not None:
            display({"id": hub.global_note(args.add), "scope": "all connected projects"})
        elif args.delete is not None:
            hub.delete_note(args.delete)
            display({"deleted": args.delete})
        else:
            display(hub.global_notes(args.query))
    return 0


def main(argv=None):
    args = parser().parse_args(argv)
    if args.action == "desktop":
        try:
            from .desktop import main as desktop
        except ImportError as exc:
            print(f"HarnessDNA: the desktop needs Python with Tcl/Tk ({exc}). Reinstall Python with Tcl/Tk, or use the CLI: python -m harnessdna --help", file=sys.stderr)
            return 1
        desktop()
        return 0
    for stream in (sys.stdout, sys.stderr):
        # Windows consoles default to a legacy code page that cannot print all chats.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        store = Store(args.store.expanduser().resolve() if args.store else None)
        if args.action == "global-mcp":
            serve(store, None, agent=args.agent)
            return 0
        if args.action == "rescue":
            return rescue(store, args.workspace, args.source, args.target, args.query, args.yes, not args.no_start)
        if args.action == "doctor":
            rows = activation.diagnose(args.agents or activation.detected_agents())
            display(rows)
            return 0 if rows and all(row["status"] == "working" for row in rows) else 1
        if args.action == "activate":
            agents = args.agents or activation.detected_agents()
            if not agents:
                raise SafetyError("No agents detected; choose --agents claude codex cursor opencode explicitly.")
            rows = activation.prepare(agents, opencode_version=args.opencode_version)
            display(activation.apply(rows) if args.apply else activation.public(rows))
            if args.apply:
                activation.save_settings(store, agents, args.capture or args.auto, args.opencode_cli, args.auto)
                if args.capture or args.auto:
                    hub = SessionStore(store)
                    display(hub.scan(agents))
                    if args.opencode_cli and "opencode" in agents:
                        display({"opencode_cli": hub.refresh_opencode()})
            else:
                print("Preview only. Add --apply to connect; add --capture to authorize indexing.", file=sys.stderr)
            return 0
        if args.action == "sessions":
            return session_command(args, store)
        project, root = store.project(args.project)
        action = args.action
        if action == "init":
            print(init(root))
        elif action == "discover":
            display(discover(root))
        elif action == "capture":
            display({"memory_ids": capture(store, project, root), "review_required": True})
        elif action == "remember":
            display({"memory_id": store.remember(project, args.body, kind=args.kind), "review_required": True})
        elif action == "memory":
            display(store.memories(project, state=args.state, query=args.query))
        elif action in {"approve", "reject"}:
            store.review(project, args.id, action == "approve", allow_flagged=getattr(args, "allow_flagged", False))
            display({"id": args.id, "state": "approved" if action == "approve" else "rejected"})
        elif action in {"sync", "configure-mcp"}:
            agents = args.agents or profile(root)["agents"]
            steps = plan(store, project, root, agents) if action == "sync" else registration_plan(root, agents, args.opencode_version)
            if args.apply:
                display(apply(store, project, root, steps))
            else:
                if not steps:
                    print("Already synchronized.")
                for step in steps:
                    print("".join(difflib.unified_diff((step["before"] or "").splitlines(keepends=True),
                                                       step["after"].splitlines(keepends=True),
                                                       fromfile=step["path"], tofile=step["path"] + " (proposed)")))
        elif action == "history":
            display(store.history(project))
        elif action == "rollback":
            print(store.rollback(project, root, args.id))
        elif action == "handoff":
            print(handoff(store, project, root, args.source, args.destination, args.task))
        elif action == "mcp-config":
            display(mcp_snippets(root))
        elif action == "mcp":
            serve(store, project)
        elif action == "watch":
            previous = None
            print("Watching project. New changes require review. Ctrl+C to stop.", flush=True)
            while True:
                try:
                    ids = capture(store, project, root)
                    if ids != previous:
                        display({"captured": ids})
                        previous = ids
                    if args.apply:
                        changes = apply(store, project, root, plan(store, project, root, profile(root)["agents"]))
                        if changes:
                            display(changes)
                except (SafetyError, OSError, UnicodeError, sqlite3.Error, ValueError) as exc:
                    print(f"Watch paused for this cycle: {exc}", file=sys.stderr)
                time.sleep(profile(root)["watch_interval_seconds"])
        return 0
    except KeyboardInterrupt:
        return 130
    except (SafetyError, OSError, UnicodeError, sqlite3.Error, ValueError) as exc:
        print(f"HarnessDNA: {exc}", file=sys.stderr)
        return 1


def app():
    """Installed `harnessdna` command: the window without arguments, else the CLI."""
    return main(sys.argv[1:] or ["desktop"])
