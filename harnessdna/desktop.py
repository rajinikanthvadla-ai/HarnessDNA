"""Cross-platform desktop workspace for the HarnessDNA local core."""
from __future__ import annotations

import difflib
import json
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .adapters import AGENTS, discover
from .config import init, profile, mcp_snippets, registration_plan
from .core import Store
from .handoff import handoff
from .sync import capture, plan, apply
from .session_ui import SessionWorkspace

NAVY = "#101827"
PURPLE = "#7056d9"
PALE = "#f4f5f9"


class App:
    def __init__(self, window):
        self.window, self.store = window, Store()
        self.project = self.root = None
        self.steps = []
        self.watch = tk.BooleanVar(value=False)
        self.autosync = tk.BooleanVar(value=False)
        self.status = tk.StringVar(value="Browse all sessions, or open a project to sync its rules.")
        self.path = tk.StringVar(value="No project selected")
        window.title("HarnessDNA — One Intelligence. Every Agent.")
        window.geometry("1120x760")
        window.minsize(850, 650)
        window.configure(bg=PALE)
        style = ttk.Style(window)
        style.theme_use("clam")
        style.configure("TFrame", background=PALE)
        style.configure("TLabel", background=PALE, foreground=NAVY)
        style.configure("TButton", padding=(12, 8))
        style.configure("Accent.TButton", background=PURPLE, foreground="white", font=("TkDefaultFont", 10, "bold"))
        style.map("Accent.TButton", background=[("active", "#5b45b5")])
        style.configure("Treeview", rowheight=27, background="white", fieldbackground="white", foreground=NAVY)
        style.configure("Treeview.Heading", background="#e6e8f1", foreground=NAVY)
        header = tk.Frame(window, bg=NAVY, padx=24, pady=18)
        header.pack(fill="x")
        tk.Label(header, text="HarnessDNA", font=("TkDefaultFont", 23, "bold"), fg="white", bg=NAVY).pack(side="left")
        tk.Label(header, text="LOCAL INTELLIGENCE WORKSPACE", font=("TkDefaultFont", 10), fg="#c4b5fd", bg=NAVY).pack(side="left", padx=20)
        ttk.Button(header, text="Open project", command=self.choose, style="Accent.TButton").pack(side="right")
        outer = ttk.Frame(window, padding=18)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, textvariable=self.path, font=("TkDefaultFont", 11, "bold")).pack(anchor="w", pady=(0, 12))
        self.tabs = ttk.Notebook(outer)
        self.tabs.pack(fill="both", expand=True)
        self.session_workspace = SessionWorkspace(self)
        self._overview()
        self._memory()
        self._sync()
        self._handoff()
        self._mcp()
        ttk.Label(outer, textvariable=self.status, wraplength=1000).pack(anchor="w", pady=(12, 0))
        window.after(3000, self.tick)

    def tab(self, name):
        frame = ttk.Frame(self.tabs, padding=16)
        self.tabs.add(frame, text=name)
        return frame

    def button(self, parent, label, handler, accent=False):
        ttk.Button(parent, text=label, command=lambda: self.run(handler),
                   style="Accent.TButton" if accent else "TButton").pack(side="left", padx=(0, 8))

    def text(self, parent, height=10):
        widget = tk.Text(parent, height=height, wrap="word", relief="flat", padx=10, pady=10, bg="white", fg=NAVY)
        widget.pack(fill="both", expand=True, pady=8)
        return widget

    def output(self, widget, text):
        widget.delete("1.0", "end")
        widget.insert("1.0", text)

    def run(self, handler):
        if self.root is None:
            messagebox.showinfo("Select project", "Choose an existing project folder first.")
            return
        try:
            handler()
        except Exception as exc:
            self.status.set(str(exc))
            messagebox.showerror("HarnessDNA", str(exc))

    def choose(self):
        path = filedialog.askdirectory()
        if not path:
            return
        try:
            self.project, self.root = self.store.project(path)
            self.path.set(str(self.root))
            self.watch.set(False)
            self.autosync.set(False)
            self.steps = []
            self.output(self.preview, "")
            self.output(self.handoff_output, "")
            self.output(self.mcp_output, "")
            self.refresh()
            self.status.set("Project connected. Nothing is synchronized until you approve it.")
        except Exception as exc:
            messagebox.showerror("HarnessDNA", str(exc))

    def _overview(self):
        panel = self.tab("Overview")
        ttk.Label(panel, text="Connected tools", font=("TkDefaultFont", 16, "bold")).pack(anchor="w")
        ttk.Label(panel, text="Detection is based on local executables, configuration directories and project rules.").pack(anchor="w", pady=(4, 12))
        self.agents = ttk.Treeview(panel, columns=("name", "status", "detail"), show="headings", height=5)
        for field, label, width in (("name", "Agent", 160), ("status", "Detection", 130), ("detail", "Local evidence", 560)):
            self.agents.heading(field, text=label)
            self.agents.column(field, width=width)
        self.agents.pack(fill="x")
        self.counts = ttk.Label(panel, text="No project selected.")
        self.counts.pack(anchor="w", pady=14)
        bar = ttk.Frame(panel)
        bar.pack(fill="x")
        self.button(bar, "Refresh", self.refresh)
        self.button(bar, "Capture project context", self.do_capture, True)
        self.button(bar, "Initialize profile", lambda: self.status.set(str(init(self.root))))
        ttk.Checkbutton(panel, text="Automatically capture rule and skill changes while this window is open", variable=self.watch).pack(anchor="w", pady=(18, 2))
        ttk.Checkbutton(panel, text="Also sync approved memory automatically (requires capture enabled)", variable=self.autosync).pack(anchor="w")
        ttk.Label(panel, text="New records stay pending until reviewed. No credentials or agent session databases are imported.", wraplength=760).pack(anchor="w", pady=12)

    def _memory(self):
        panel = self.tab("Memory review")
        self.memlist = ttk.Treeview(panel, columns=("id", "kind", "state", "source", "flag"), show="headings", height=8)
        for key, label, width in (("id", "ID", 55), ("kind", "Kind", 75), ("state", "Review", 90), ("source", "Source", 380), ("flag", "Flagged", 70)):
            self.memlist.heading(key, text=label)
            self.memlist.column(key, width=width)
        self.memlist.pack(fill="x")
        self.memlist.bind("<<TreeviewSelect>>", lambda _: self.show_memory())
        self.body = self.text(panel, 8)
        bar = ttk.Frame(panel)
        bar.pack(fill="x")
        self.button(bar, "Approve selected", lambda: self.review(True), True)
        self.button(bar, "Reject selected", lambda: self.review(False))
        self.button(bar, "Save text as new pending note", self.new_memory)
        ttk.Label(panel, text="Select a record to review its full text, or clear/edit the text box and save a new note.").pack(anchor="w", pady=6)

    def _sync(self):
        panel = self.tab("Sync & history")
        ttk.Label(panel, text="Review changes before writing agent rules", font=("TkDefaultFont", 15, "bold")).pack(anchor="w")
        self.preview = self.text(panel, 12)
        bar = ttk.Frame(panel)
        bar.pack(fill="x")
        self.button(bar, "Preview", self.do_plan)
        self.button(bar, "Apply preview", self.do_apply, True)
        self.history = ttk.Treeview(panel, columns=("id", "path", "time", "restored"), show="headings", height=4)
        for key, label, width in (("id", "Snapshot", 75), ("path", "File", 300), ("time", "Time (UTC)", 240), ("restored", "Restored", 85)):
            self.history.heading(key, text=label)
            self.history.column(key, width=width)
        self.history.pack(fill="x", pady=10)
        actions = ttk.Frame(panel)
        actions.pack(fill="x")
        self.button(actions, "Restore selected snapshot", self.restore)

    def _handoff(self):
        panel = self.tab("Handoff")
        ttk.Label(panel, text="Continue the task in a different agent", font=("TkDefaultFont", 15, "bold")).pack(anchor="w")
        bar = ttk.Frame(panel)
        bar.pack(fill="x", pady=10)
        self.from_agent = tk.StringVar(value="claude")
        self.to_agent = tk.StringVar(value="codex")
        ttk.Label(bar, text="From").pack(side="left")
        ttk.Combobox(bar, textvariable=self.from_agent, values=list(AGENTS), state="readonly", width=14).pack(side="left", padx=8)
        ttk.Label(bar, text="To").pack(side="left")
        ttk.Combobox(bar, textvariable=self.to_agent, values=list(AGENTS), state="readonly", width=14).pack(side="left", padx=8)
        ttk.Label(panel, text="Current task, failed attempts, tests and next steps").pack(anchor="w")
        self.task = tk.Text(panel, height=5, wrap="word", relief="flat", padx=10, pady=10)
        self.task.pack(fill="x", pady=8)
        bar = ttk.Frame(panel)
        bar.pack(fill="x")
        self.button(bar, "Generate handoff", self.generate_handoff, True)
        self.button(bar, "Copy handoff", lambda: self.copy(self.handoff_output))
        self.handoff_output = self.text(panel)

    def _mcp(self):
        panel = self.tab("MCP integration")
        ttk.Label(panel, text="Connect agents to local project memory", font=("TkDefaultFont", 15, "bold")).pack(anchor="w")
        ttk.Label(panel, text="Generate the version-specific registration snippets. Merge into the agent's config after review. No settings are overwritten.", wraplength=750).pack(anchor="w", pady=10)
        bar = ttk.Frame(panel)
        bar.pack(fill="x")
        self.button(bar, "Generate snippets", lambda: self.output(self.mcp_output, json.dumps(mcp_snippets(self.root), indent=2)), True)
        self.button(bar, "Copy snippets", lambda: self.copy(self.mcp_output))
        self.button(bar, "Preview MCP setup", self.preview_mcp)
        self.button(bar, "Apply preview", self.do_apply)
        self.mcp_output = self.text(panel)

    def preview_mcp(self):
        self.steps = registration_plan(self.root, profile(self.root)["agents"])
        diff = "\n".join("".join(difflib.unified_diff((s["before"] or "").splitlines(keepends=True),
                                 s["after"].splitlines(keepends=True), fromfile=s["path"], tofile=s["path"] + " (proposed)")) for s in self.steps)
        self.output(self.mcp_output, diff or "Already configured.")
        self.status.set(f"{len(self.steps)} proposed MCP changes. Review before applying.")

    def copy(self, widget):
        self.window.clipboard_clear()
        self.window.clipboard_append(widget.get("1.0", "end-1c"))
        self.status.set("Copied to clipboard.")

    def refresh(self):
        for widget in (self.agents, self.memlist, self.history):
            widget.delete(*widget.get_children())
        for agent in discover(self.root):
            detail = agent["executable"] or ", ".join(agent["config_dirs"]) or ("Project rules" if agent["project_rule"] else "No local evidence")
            self.agents.insert("", "end", values=(agent["label"], "Detected" if agent["detected"] else "Not detected", detail))
        self.records = {str(row["id"]): row for row in self.store.memories(self.project)}
        for key, row in self.records.items():
            self.memlist.insert("", "end", iid=key, values=(key, row["kind"], row["state"], row["source"], "Yes" if row["flagged"] else "—"))
        for row in self.store.history(self.project):
            self.history.insert("", "end", iid=str(row["id"]), values=(row["id"], row["path"], row["created"], "Yes" if row["restored"] else "No"))
        self.counts.configure(text=f"{sum(r['state']=='pending' for r in self.records.values())} pending review   ·   {sum(r['state']=='approved' for r in self.records.values())} approved (latest 100)")
        self.steps = []

    def show_memory(self):
        if self.memlist.selection():
            row = self.records[self.memlist.selection()[0]]
            self.output(self.body, row["body"])

    def review(self, approved):
        if not self.memlist.selection():
            return
        row = self.records[self.memlist.selection()[0]]
        allow = False
        if approved and row["flagged"]:
            allow = messagebox.askyesno("Flagged record", "This record matched a heuristic security check. Have you reviewed it and accept the remaining risk?")
            if not allow:
                return
        self.store.review(self.project, row["id"], approved, allow_flagged=allow)
        self.refresh()
        self.status.set("Memory review saved.")

    def new_memory(self):
        ident = self.store.remember(self.project, self.body.get("1.0", "end-1c"))
        self.refresh()
        self.memlist.selection_set(str(ident))
        self.status.set(f"Memory {ident} awaits approval.")

    def do_capture(self):
        ids = capture(self.store, self.project, self.root)
        self.refresh()
        self.status.set(f"Captured {len(ids)} source records. Review pending memories.")

    def do_plan(self):
        self.steps = plan(self.store, self.project, self.root, profile(self.root)["agents"])
        diff = "\n".join("".join(difflib.unified_diff((s["before"] or "").splitlines(keepends=True),
                                 s["after"].splitlines(keepends=True), fromfile=s["path"], tofile=s["path"] + " (proposed)")) for s in self.steps)
        self.output(self.preview, diff or "Already synchronized.")
        self.status.set(f"{len(self.steps)} proposed changes.")

    def do_apply(self):
        if not self.steps:
            self.status.set("Generate a new preview first.")
            return
        if messagebox.askyesno("Apply changes", f"Write {len(self.steps)} planned changes? Previous content will be kept locally for rollback."):
            result = apply(self.store, self.project, self.root, self.steps)
            self.refresh()
            self.status.set(f"Applied {len(result)} changes.")

    def restore(self):
        if self.history.selection() and messagebox.askyesno("Restore snapshot", "Restore this file if it has not changed since sync?"):
            result = self.store.rollback(self.project, self.root, int(self.history.selection()[0]))
            self.refresh()
            self.status.set(f"Restored {result}")

    def generate_handoff(self):
        self.output(self.handoff_output, handoff(self.store, self.project, self.root, self.from_agent.get(), self.to_agent.get(), self.task.get("1.0", "end-1c")))

    def tick(self):
        try:
            if self.root and self.watch.get():
                ids = capture(self.store, self.project, self.root)
                if ids != getattr(self, "last_ids", None):
                    self.last_ids = ids
                    self.refresh()
                    self.status.set("Project changes captured. Review new records.")
                if self.autosync.get():
                    steps = plan(self.store, self.project, self.root, profile(self.root)["agents"])
                    if steps:
                        apply(self.store, self.project, self.root, steps)
                        self.refresh()
                        self.status.set(f"Automatically synchronized {len(steps)} rule files.")
        except Exception as exc:
            self.watch.set(False)
            self.autosync.set(False)
            self.status.set(f"Watch stopped: {exc}")
        finally:
            self.window.after(3000, self.tick)


def main():
    window = tk.Tk()
    App(window)
    window.mainloop()
