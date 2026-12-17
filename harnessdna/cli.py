"""Command-line interface; all mutations are project-scoped."""
from __future__ import annotations

import argparse
import difflib
import json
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


def parser():
    p = argparse.ArgumentParser(prog="hdna", description="One Intelligence. Every Agent.")
    p.add_argument("--project", default=".", help="Existing project directory")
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
    config.add_argument("--opencode-version", type=int, choices=[1, 2], default=2)
    config.add_argument("--apply", action="store_true")
    sub.add_parser("mcp")
    sub.add_parser("desktop")
    return p


def display(value):
    print(json.dumps(value, indent=2, ensure_ascii=True))


def main(argv=None):
    args = parser().parse_args(argv)
    if args.action == "desktop":
        from .desktop import main as desktop
        desktop()
        return 0
    try:
        store = Store()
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
