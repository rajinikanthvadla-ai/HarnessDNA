"""Global session workspace for the desktop UI, independent of project selection."""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

from .adapters import AGENTS
from .sessions import SessionStore
from . import activation


class SessionWorkspace:
    def __init__(self, app):
        self.app = app
        self.hub = SessionStore(app.store)
        self.events = queue.Queue()
        self.busy = False
        self.last_attachment = None
        prefs = activation.load_settings(app.store)
        self.capture_agents = prefs["agents"] or list(AGENTS)
        self.watch = tk.BooleanVar(value=prefs["auto_capture"])
        self.opencode_cli = tk.BooleanVar(value=prefs["opencode_cli"])
        self.automatic = tk.BooleanVar(value=prefs["auto_context"])
        self.query = tk.StringVar()
        self.agent = tk.StringVar(value="all")
        self.target = tk.StringVar(value="claude")
        self.workspace = tk.StringVar(value="all")
        panel = app.tab("All sessions")
        heading = ttk.Frame(panel)
        heading.pack(fill="x")
        ttk.Label(heading, text="Universal sessions", font=("TkDefaultFont", 17, "bold")).pack(side="left")
        ttk.Checkbutton(heading, text="Automatic mode: agents find earlier chats of the open project", variable=self.automatic,
                        command=self.toggle_automatic).pack(side="left", padx=20)
        self.count = ttk.Label(heading, text="")
        self.count.pack(side="right")
        filters = ttk.Frame(panel)
        filters.pack(fill="x", pady=(12, 6))
        ttk.Entry(filters, textvariable=self.query, width=30).pack(side="left", padx=(0, 8))
        ttk.Button(filters, text="Search", command=self.refresh).pack(side="left", padx=(0, 8))
        ttk.Combobox(filters, textvariable=self.agent, values=["all", *AGENTS], state="readonly", width=12).pack(side="left", padx=(0, 8))
        self.project_filter = ttk.Combobox(filters, textvariable=self.workspace, values=["all"], state="readonly", width=25)
        self.project_filter.pack(side="left", padx=(0, 8))
        ttk.Button(filters, text="Refresh", command=self.refresh).pack(side="right")
        controls = ttk.Frame(panel)
        controls.pack(fill="x", pady=(0, 8))
        ttk.Button(controls, text="Activate HarnessDNA", command=self.activate, style="Accent.TButton").pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="Capture now", command=self.confirm_scan).pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="Import export file", command=self.import_export).pack(side="left", padx=(0, 8))
        ttk.Button(controls, text="Test connections", command=self.test_connections).pack(side="left", padx=(0, 8))
        ttk.Checkbutton(controls, text="Auto capture", variable=self.watch, command=self.toggle_watch).pack(side="left")
        ttk.Checkbutton(controls, text="OpenCode CLI", variable=self.opencode_cli, command=self.toggle_opencode).pack(side="left", padx=8)
        self.scan_status = ttk.Label(panel, text="Activate once to connect supported agents, then search and attach sessions.", wraplength=820)
        self.scan_status.pack(anchor="w", pady=(0, 7))
        self.table = ttk.Treeview(panel, columns=("agent", "title", "directory", "updated", "messages"), show="headings", height=6, selectmode="extended")
        for key, label, width in (("agent", "Agent", 80), ("title", "Conversation", 280),
                                  ("directory", "Workspace", 270), ("updated", "Last active (UTC)", 130), ("messages", "Messages", 65)):
            self.table.heading(key, text=label)
            self.table.column(key, width=width)
        self.table.pack(fill="x")
        self.table.bind("<<TreeviewSelect>>", lambda _: self.show())
        bar = ttk.Frame(panel)
        bar.pack(fill="x", pady=(8, 0))
        ttk.Label(bar, text="Attach to").pack(side="left")
        ttk.Combobox(bar, textvariable=self.target, values=list(AGENTS), state="readonly", width=12).pack(side="left", padx=8)
        ttk.Button(bar, text="Create attachment", command=self.attach, style="Accent.TButton").pack(side="left", padx=(0, 8))
        ttk.Button(bar, text="Forget selected", command=self.forget).pack(side="right")
        # Reserve the copy buttons before the expanding text box, which would
        # otherwise push them out of the window at the default size.
        bar2 = ttk.Frame(panel)
        bar2.pack(side="bottom", fill="x")
        self.transcript = app.text(panel, 8)
        self.shown = None
        ttk.Button(bar2, text="Copy full attachment", command=lambda: self.copy("body")).pack(side="left", padx=(0, 8))
        ttk.Button(bar2, text="Copy MCP retrieval prompt", command=lambda: self.copy("prompt")).pack(side="left")
        memory = app.tab("Global memory")
        ttk.Label(memory, text="Developer-owned global memory", font=("TkDefaultFont", 16, "bold")).pack(anchor="w")
        ttk.Label(memory, text="Only add notes you want all connected projects to access. Session transcripts are not automatically shared.",
                  wraplength=800).pack(anchor="w", pady=6)
        self.note_table = ttk.Treeview(memory, columns=("id", "body", "created"), show="headings", height=8)
        for key, label, width in (("id", "ID", 50), ("body", "Shared note", 500), ("created", "Created", 200)):
            self.note_table.heading(key, text=label)
            self.note_table.column(key, width=width)
        self.note_table.pack(fill="x")
        self.note_table.bind("<<TreeviewSelect>>", lambda _: self.show_note())
        self.notes = app.text(memory, 7)
        actions = ttk.Frame(memory)
        actions.pack(fill="x")
        ttk.Button(actions, text="Share new note globally", command=self.save_note, style="Accent.TButton").pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="Delete selected note", command=self.delete_note).pack(side="left")
        self.refresh_notes()
        self.refresh()
        app.window.after(250, self.poll)
        app.window.after(10000, self.tick)
        if self.watch.get():
            app.window.after(500, self.start_scan)

    def activate(self):
        dialog = tk.Toplevel(self.app.window)
        dialog.title("Activate HarnessDNA")
        dialog.transient(self.app.window)
        dialog.grab_set()
        dialog.geometry("560x510")
        panel = ttk.Frame(dialog, padding=18)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text="Connect once. Use every project.", font=("TkDefaultFont", 16, "bold")).pack(anchor="w")
        ttk.Label(panel, text="HarnessDNA adds its own user-level MCP entry to the selected agents. Close running agents first, then restart them after activation.", wraplength=490).pack(anchor="w", pady=12)
        found = set(activation.detected_agents())
        selected = {name: tk.BooleanVar(value=name in found) for name in AGENTS}
        for name, info in AGENTS.items():
            ttk.Checkbutton(panel, text=info["label"] + ("  ·  detected" if name in found else "  ·  not detected"), variable=selected[name]).pack(anchor="w", pady=3)
        # Pre-selected, and spelled out in the confirmation before anything is read.
        automatic = tk.BooleanVar(value=True)
        ttk.Checkbutton(panel, text="Automatic mode: just type “continue my previous work” in any agent", variable=automatic).pack(anchor="w", pady=(14, 0))
        capture = tk.BooleanVar(value=False)
        ttk.Checkbutton(panel, text="Capture chats while this app is open (included in automatic mode)", variable=capture).pack(anchor="w")
        cli = tk.BooleanVar(value=self.opencode_cli.get() or "opencode" in found)
        ttk.Checkbutton(panel, text="Also run the OpenCode CLI to export its sessions (its plugins may load)", variable=cli).pack(anchor="w")
        ttk.Label(panel, text="Private conversations stay in an unencrypted local index. Choose only workspaces you are authorized to capture.", wraplength=490).pack(anchor="w", pady=5)
        def connect():
            agents = [name for name, value in selected.items() if value.get()]
            if not agents:
                messagebox.showinfo("Activate", "Select at least one agent.", parent=dialog)
                return
            try:
                plan = activation.prepare(agents)
                details = "\n".join(f"{r['agent']}: {r['status']} ({r['path']})" for r in activation.public(plan))
                consent = ""
                if automatic.get():
                    consent = "\n\nAutomatic mode also reads the selected agents' chat history on this PC, and lets each of them fetch recent chats of the project it is open in. What an agent fetches goes to its AI provider."
                if cli.get() and "opencode" in agents:
                    consent += "\n\nOpenCode chats are exported by running the OpenCode CLI, which may load its plugins."
                if not messagebox.askyesno("Review activation", details + consent + "\n\nAdd HarnessDNA's global MCP entry to the ready configurations?", parent=dialog):
                    return
                results = activation.apply(plan)
                self.capture_agents = agents
                self.automatic.set(automatic.get())
                self.watch.set(capture.get() or automatic.get())
                self.opencode_cli.set(cli.get())
                self.save_preferences()
                report = "\n".join(f"{r['agent']}: {r['status']} {r['detail']}" for r in results)
                dialog.destroy()
                self.scan_status.configure(text="Activation saved. Restart the agents, open your project and type: continue my previous work" if automatic.get()
                                           else "Activation saved. Restart connected agents. Select a chat and create an attachment.")
                messagebox.showinfo("Activation results", report + "\n\nRestart agents; confirm harnessdna_global appears in their MCP tools.", parent=self.app.window)
                if self.watch.get():
                    self.start_scan()
            except Exception as exc:
                messagebox.showerror("Activation", str(exc), parent=dialog)
        ttk.Button(panel, text="Review and activate", command=connect, style="Accent.TButton").pack(anchor="e", pady=15)

    def test_connections(self):
        if self.busy:
            return
        self.busy = True
        self.scan_status.configure(text="Starting each registered HarnessDNA server…")
        def worker():
            try:
                self.events.put(("doctor", activation.diagnose(list(AGENTS))))
            except Exception as exc:
                self.events.put(("error", type(exc).__name__))
        threading.Thread(target=worker, daemon=True).start()

    def refresh(self):
        selection = self.table.selection()
        self.table.delete(*self.table.get_children())
        rows = self.hub.list(self.query.get(), "" if self.agent.get() == "all" else self.agent.get(),
                             "" if self.workspace.get() == "all" else self.workspace.get(), 500)
        for row in rows:
            self.table.insert("", "end", iid=row["id"], values=(row["agent"], row["title"], row["directory"],
                                                                   row["updated"][:16].replace("T", " "), row["messages"]))
        keep = [ident for ident in selection if self.table.exists(ident)]
        if keep:
            self.table.selection_set(keep)
        projects = self.hub.projects()
        self.project_filter.configure(values=["all", *[p["directory"] for p in projects]])
        self.count.configure(text=f"{sum(p['sessions'] for p in projects)} sessions · {len(projects)} workspaces")

    def show(self):
        selected = self.table.selection()
        # Refresh restores the selection; do not overwrite a displayed attachment.
        if not selected or selected == self.shown:
            return
        self.shown = selected
        try:
            row = self.hub.get(selected[0], 100)
            output = f"{row['title']}\n{row['agent']} · {row['directory']}\n{row['total']} messages (showing first {len(row['messages'])})\n\n"
            output += "\n\n".join(f"{m['role'].upper()}\n{m['body']}" for m in row["messages"])
            self.app.output(self.transcript, output)
        except Exception as exc:
            messagebox.showerror("Session library", str(exc))

    def confirm_scan(self):
        if messagebox.askyesno("Capture conversations", "Read the selected agents’ local chat archives and export inbox? Chats may contain sensitive material. The local index is not encrypted."):
            self.start_scan()

    def save_preferences(self):
        activation.save_settings(self.app.store, self.capture_agents, self.watch.get(), self.opencode_cli.get(), self.automatic.get())

    def toggle_automatic(self):
        if self.automatic.get():
            if messagebox.askyesno("Automatic mode", "Read the connected agents' chat history on this PC, and let each agent fetch recent chats of the project it is open in? What an agent fetches goes to its AI provider."):
                self.watch.set(True)
                self.start_scan()
            else:
                self.automatic.set(False)
        self.save_preferences()

    def toggle_watch(self):
        if self.watch.get():
            if not messagebox.askyesno("Automatic capture", "Continuously index supported session archives while this app is open? You can disable this any time."):
                self.watch.set(False)
            else:
                self.start_scan()
        self.save_preferences()

    def toggle_opencode(self):
        if self.opencode_cli.get() and not messagebox.askyesno("OpenCode CLI", "Allow HarnessDNA to run local OpenCode session list/export commands? Your OpenCode user plugins may load. Only enable if you trust the installed CLI and its configuration."):
            self.opencode_cli.set(False)
        self.save_preferences()

    def start_scan(self):
        if self.busy:
            return
        self.busy = True
        self.scan_status.configure(text="Capturing session archives…")
        include_opencode = self.opencode_cli.get() and "opencode" in self.capture_agents
        agents = list(self.capture_agents)
        def worker():
            try:
                result = self.hub.scan(agents)
                if include_opencode:
                    try:
                        extra = self.hub.refresh_opencode()
                        result["scanned"] += extra["scanned"]
                        result["updated"] += extra["updated"]
                        result["errors"].extend(extra["errors"])
                    except Exception as exc:
                        result["errors"].append({"agent": "opencode", "error": type(exc).__name__})
                self.events.put(("ok", result))
            except Exception as exc:
                self.events.put(("error", type(exc).__name__))
        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        try:
            status, value = self.events.get_nowait()
        except queue.Empty:
            pass
        else:
            self.busy = False
            if status == "ok":
                if value["updated"]:
                    self.refresh()
                self.scan_status.configure(text=f"Capture complete: {value['scanned']} inspected, {value['updated']} updated, {len(value['errors'])} reported errors.")
            elif status == "doctor":
                self.scan_status.configure(text="Connections: " + ", ".join(f"{r['agent']} {r['status']}" for r in value))
                messagebox.showinfo("Connections", "\n\n".join(f"{r['agent']}: {r['status']}\n{r['detail']}" for r in value), parent=self.app.window)
            else:
                self.scan_status.configure(text=f"Failed: {value}")
        self.app.window.after(250, self.poll)

    def tick(self):
        if self.watch.get():
            self.start_scan()
        self.app.window.after(10000, self.tick)

    def import_export(self):
        agent = simpledialog.askstring("Import conversation", "Agent: claude, codex, cursor, or opencode", parent=self.app.window)
        if not agent:
            return
        agent = agent.strip().lower()
        if agent not in AGENTS:
            messagebox.showerror("Import conversation", "Unsupported agent.")
            return
        filename = filedialog.askopenfilename(title="Select a local conversation export")
        if not filename:
            return
        directory = filedialog.askdirectory(title="Optional: associate Cursor export with a workspace") if agent == "cursor" else ""
        try:
            result, _ = self.hub.ingest(agent, filename, directory, force=True)
            self.refresh()
            self.scan_status.configure(text=f"Imported session {result}" if result else "No supported chat messages found.")
        except Exception as exc:
            messagebox.showerror("Import conversation", str(exc))

    def attach(self):
        ids = list(self.table.selection())
        if not ids:
            messagebox.showinfo("Attach session", "Select one or more sessions first.")
            return
        directory = filedialog.askdirectory(title="Choose the target agent's project")
        if not directory:
            return
        allow = messagebox.askyesnocancel("Confirm attachment", "Allow selected conversations to cross workspace boundaries? Yes allows cross-project sharing; No restricts the selection to its original workspace; Cancel aborts.")
        if allow is None:
            return
        try:
            self.last_attachment = self.hub.attach(ids, self.target.get(), directory, allow)
            self.app.output(self.transcript, self.last_attachment["body"])
            self.scan_status.configure(text="Attachment created. Copy the retrieval prompt into the new session of your activated agent.")
        except Exception as exc:
            messagebox.showerror("Attach session", str(exc))

    def copy(self, key):
        if self.last_attachment:
            self.app.window.clipboard_clear()
            self.app.window.clipboard_append(self.last_attachment[key])
            self.scan_status.configure(text="Copied to clipboard. Open the selected agent's new session and paste.")
        else:
            messagebox.showinfo("Attach session", "Create an attachment first.")

    def forget(self):
        ids = self.table.selection()
        if ids and messagebox.askyesno("Forget sessions", "Delete selected sessions from HarnessDNA and revoke related attachments? Original agent files are left unchanged."):
            try:
                for ident in ids:
                    self.hub.forget(ident)
                self.last_attachment = None
                self.app.output(self.transcript, "")
                self.refresh()
            except Exception as exc:
                messagebox.showerror("Forget session", str(exc))

    def refresh_notes(self):
        self.note_table.delete(*self.note_table.get_children())
        self.note_rows = {str(r["id"]): r for r in self.hub.global_notes()}
        for ident, row in self.note_rows.items():
            self.note_table.insert("", "end", iid=ident, values=(ident, " ".join(row["body"].split())[:160], row["created"]))

    def show_note(self):
        selected = self.note_table.selection()
        if selected:
            self.app.output(self.notes, self.note_rows[selected[0]]["body"])

    def save_note(self):
        if messagebox.askyesno("Share note", "Expose this note to all configured HarnessDNA project MCP servers?"):
            try:
                self.hub.global_note(self.notes.get("1.0", "end-1c"))
                self.app.output(self.notes, "")
                self.refresh_notes()
            except Exception as exc:
                messagebox.showerror("Global memory", str(exc))

    def delete_note(self):
        selected = self.note_table.selection()
        if selected and messagebox.askyesno("Delete note", "Remove this globally shared note?"):
            try:
                self.hub.delete_note(int(selected[0]))
                self.app.output(self.notes, "")
                self.refresh_notes()
            except Exception as exc:
                messagebox.showerror("Global memory", str(exc))
