"""Record shapes copied from Claude Code 2.1.357, Codex 0.180.0 and OpenCode 1.19.6."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

from harnessdna.core import Store
from harnessdna.sessions import SessionStore, parse_opencode_document
from harnessdna.verify import file_state


def iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


class VerifyTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.hub = SessionStore(Store(self.base / "data"))
        self.root = self.base / "work"
        self.root.mkdir()
        self.at = time.time() - 3600

    def file(self, name, modified=None):
        path = self.root / name
        path.write_text(name)
        os.utime(path, (modified or self.at,) * 2)
        return path

    def ingest(self, agent, name, rows):
        path = self.base / f"{name}.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return self.hub.ingest(agent, path)[0]

    def claude(self, *paths, name="claude", failed=(), at=None):
        at = at or self.at
        base = {"sessionId": name, "cwd": str(self.root)}
        rows = [{**base, "type": "user", "timestamp": iso(at - 60), "message": {"role": "user", "content": "Do it"}}]
        for index, path in enumerate(paths):
            rows += [{**base, "type": "assistant", "timestamp": iso(at - 40), "message": {"role": "assistant", "content": [
                        {"type": "tool_use", "id": f"t{index}", "name": "Write", "input": {"file_path": str(path), "content": "SECRET BODY"}}]}},
                     {**base, "type": "user", "timestamp": iso(at), "message": {"role": "user", "content": [
                        {"type": "tool_result", "tool_use_id": f"t{index}", "content": "x", "is_error": path in failed}]}}]
        return self.ingest("claude", name, rows)

    def codex(self, path, at):
        return self.ingest("codex", "codex", [
            {"type": "session_meta", "payload": {"id": "codex", "cwd": str(self.root)}},
            {"type": "event_msg", "timestamp": iso(at), "payload": {"type": "user_message", "message": "Change it"}},
            {"type": "event_msg", "timestamp": iso(at), "payload": {"type": "item_completed", "started_at_ms": at * 1000, "completed_at_ms": at * 1000,
             "item": {"type": "FileChange", "status": "completed", "changes": {str(path): {"type": "update"}}}}}])

    def states(self, title="Do it"):
        found = self.hub.continue_work("user", str(self.root))
        row = next(r for r in found["conversations"] if r["title"] == title)
        return {Path(item["path"]).name: item for item in row["files_checked_now"]}

    def test_same_changed_missing_and_restored(self):
        same, changed, missing, restored, refused = (self.root / n for n in ("same", "changed", "missing", "restored", "refused"))
        self.file("same")
        self.file("changed", self.at + 600)
        self.file("restored", self.at - 86400)
        self.claude(same, changed, missing, restored, refused, failed=(refused,))
        states = self.states()
        self.assertEqual({"same": "same", "changed": "changed", "missing": "missing", "restored": "changed"},
                         {name: item["state"] for name, item in states.items()})
        self.assertIn("older copy", states["restored"]["why"])
        self.assertNotIn("SECRET BODY", json.dumps(self.hub.continue_work("user", str(self.root))))

    def test_later_edit_names_the_other_agent(self):
        path = self.file("shared", self.at + 600)
        self.claude(path)
        self.codex(path, self.at + 600)
        self.assertIn("edited later by codex", self.states()["shared"]["why"])
        self.assertEqual("same", self.states("Change it")["shared"]["state"])

    def test_file_outside_the_project_is_checked(self):
        config = self.base / "config.toml"
        config.write_text("x")
        self.claude(config)
        self.assertEqual("changed", self.states()["config.toml"]["state"])

    def test_opencode_and_cursor_records(self):
        path = self.file("oc")
        session = parse_opencode_document({"info": {"id": "ses_1", "directory": str(self.root)}, "messages": [
            {"info": {"role": "user"}, "parts": [{"type": "text", "text": "Hi"}, {"type": "tool", "tool": "write", "state": {
                "status": "completed", "input": {"filePath": str(path)}, "time": {"start": self.at * 1000, "end": self.at * 1000}}}]}]})
        self.assertEqual([(str(path), "edit")], [f[:2] for f in session.files])
        self.ingest("cursor", "cur", [{"role": "assistant", "message": {"content": [
            {"type": "text", "text": "ok"}, {"type": "tool_use", "name": "StrReplace", "input": {"path": str(path)}}]}}])
        with self.hub.store.connect() as db:
            self.assertIsNone(db.execute("SELECT ended FROM session_files").fetchone()["ended"])
        self.assertEqual("unknown", file_state(str(path), "edit", None, None)[0])

    def test_network_paths_are_not_contacted(self):
        self.assertEqual("unknown", file_state("\\\\host\\share\\x", "edit", 1, 1)[0])

    @unittest.skipUnless(shutil.which("git"), "Git unavailable")
    def test_commits_after_the_chat_are_listed(self):
        self.claude(self.file("same"))
        for args in (["init"], ["-c", "user.name=F", "-c", "user.email=f@example.invalid", "commit", "--allow-empty", "-m", "Finish login"]):
            subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)
        found = self.hub.continue_work("user", str(self.root))
        self.assertIn("Finish login", found["commits_since_newest_chat"][0])


if __name__ == "__main__":
    unittest.main()
