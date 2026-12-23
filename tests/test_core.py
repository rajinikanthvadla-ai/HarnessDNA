import io
import json
import os
from pathlib import Path
import tempfile
import unittest

from harnessdna.core import Store, SafetyError, START, END, redact
from harnessdna.adapters import discover
from harnessdna.sync import capture, plan, apply, context
from harnessdna.handoff import handoff
from harnessdna.config import init, profile, mcp_snippets, registration_plan
from harnessdna.mcp import serve, handle


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.store = Store(self.base / "data")
        self.root = self.base / "project"
        self.root.mkdir()
        self.project, self.root = self.store.project(self.root)

    def approve(self, body="Use pytest and FastAPI.", source="manual", kind="note"):
        value = self.store.remember(self.project, body, source, kind)
        self.store.review(self.project, value, True)
        return value

    def test_discovery(self):
        self.assertEqual({a["id"] for a in discover(self.root)}, {"claude","codex","cursor","opencode"})

    def test_capture_and_dedupe(self):
        (self.root / "AGENTS.md").write_text("Use pytest.", encoding="utf-8")
        first = capture(self.store, self.project, self.root)
        self.assertEqual(first, capture(self.store, self.project, self.root))
        self.assertEqual(self.store.memories(self.project)[0]["state"], "pending")
        self.store.review(self.project, first[0], True)
        steps = plan(self.store, self.project, self.root)
        apply(self.store, self.project, self.root, steps)
        self.assertEqual(first, capture(self.store, self.project, self.root))
        self.assertEqual([], plan(self.store, self.project, self.root))

    def test_rule_revision_supersedes(self):
        one = self.approve("Version one", "shared:AGENTS.md", "rule")
        two = self.approve("Version two", "shared:AGENTS.md", "rule")
        self.assertNotEqual(one, two)
        self.assertNotIn("Version one", context(self.store, self.project))
        self.assertIn("Version two", context(self.store, self.project))

    def test_flagged_and_redaction(self):
        ident = self.store.remember(self.project, "api_key=super-secret-token")
        row = self.store.memories(self.project)[0]
        self.assertNotIn("super-secret-token", row["body"])
        self.assertTrue(row["flagged"])
        with self.assertRaises(SafetyError):
            self.store.review(self.project, ident, True)
        self.store.review(self.project, ident, True, allow_flagged=True)
        self.assertNotIn("super-secret-token", context(self.store, self.project))

    def test_redacts_common_credential_shapes(self):
        for text in ("OPENAI_API_KEY=hunter2value","DB_PASSWORD=hunter2value",'{"password": "hunter2value"}',
                     "AWS_SECRET_ACCESS_KEY=hunter2value","Authorization: Bearer hunter2value","postgres://user:hunter2value@db/app"):
            self.assertNotIn("hunter2value",redact(text)[0],text)
        for text in ("Fix the password reset page","See http://localhost:8080/docs and a@b.example"):
            self.assertEqual((text,False),redact(text))

    def test_isolation(self):
        self.approve("private project")
        other = self.base / "other"
        other.mkdir()
        project, _ = self.store.project(other)
        self.assertEqual([], self.store.memories(project))
        with self.assertRaises(SafetyError):
            self.store.review(project, 1, True)

    def test_preserve_native_and_restore(self):
        target = self.root / "CLAUDE.md"
        native = "Original native rules.\r\n"
        target.write_bytes(native.encode())
        self.approve()
        steps = plan(self.store, self.project, self.root, ["claude"])
        result = apply(self.store, self.project, self.root, steps)
        self.assertTrue(target.read_bytes().startswith(native.encode()))
        self.assertIn(START, target.read_text())
        self.store.rollback(self.project, self.root, result[0]["snapshot"])
        self.assertEqual(native.encode(), target.read_bytes())

    def test_rollback_created_and_edit_conflict(self):
        self.approve()
        result = apply(self.store, self.project, self.root, plan(self.store, self.project, self.root, ["codex"]))
        target = self.root / "AGENTS.md"
        original = target.read_bytes()
        target.write_text("external edit", encoding="utf-8")
        with self.assertRaises(SafetyError):
            self.store.rollback(self.project, self.root, result[0]["snapshot"])
        target.write_bytes(original)
        self.store.rollback(self.project, self.root, result[0]["snapshot"])
        self.assertFalse(target.exists())

    def test_concurrent_edit(self):
        self.approve()
        steps = plan(self.store, self.project, self.root)
        (self.root / "AGENTS.md").write_text("changed")
        with self.assertRaises(SafetyError):
            apply(self.store, self.project, self.root, steps)
        self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_malformed_markers(self):
        self.approve()
        (self.root / "AGENTS.md").write_text(START)
        with self.assertRaises(SafetyError):
            plan(self.store, self.project, self.root)

    def test_cursor_collision(self):
        self.approve()
        file = self.root / ".cursor/rules/harnessdna.mdc"
        file.parent.mkdir(parents=True)
        file.write_text("original Cursor rule")
        with self.assertRaises(SafetyError):
            plan(self.store, self.project, self.root)

    def test_symlink_rejected(self):
        self.approve()
        outside = self.base / "outside"
        outside.write_text("private")
        try:
            (self.root / "AGENTS.md").symlink_to(outside)
        except OSError:
            self.skipTest("Symlink unavailable")
        with self.assertRaises(SafetyError):
            plan(self.store, self.project, self.root)
        self.assertEqual("private", outside.read_text())

    def test_mcp_pending_and_search(self):
        self.approve("Use PostgreSQL")
        def request(ident, method, params):
            return handle(self.store, self.project, {"jsonrpc":"2.0","id":ident,"method":method,"params":params})
        reply = request(1, "tools/call", {"name":"memory_propose","arguments":{"body":"private proposal"}})
        self.assertFalse(reply["result"].get("isError"))
        reply = request(2, "tools/call", {"name":"memory_search","arguments":{"query":""}})
        result = json.loads(reply["result"]["content"][0]["text"])
        self.assertEqual(["Use PostgreSQL"], [r["body"] for r in result["records"]])
        reply = request(3, "tools/call", {"name":"memory_search","arguments":{"project":"other","query":""}})
        self.assertTrue(reply["result"]["isError"])

    def test_mcp_stdio_protocol(self):
        inp = io.BytesIO(b'{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18"}}\n{"jsonrpc":"2.0","method":"notifications/initialized"}\n{"jsonrpc":"2.0","id":2,"method":"tools/list"}\n')
        out = io.StringIO()
        serve(self.store, self.project, inp, out)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(2, len(lines))
        self.assertEqual("2025-06-18", lines[0]["result"]["protocolVersion"])
        self.assertEqual(4, len(lines[1]["result"]["tools"]))

    def test_mcp_config_merge_and_restore(self):
        config = self.root / ".mcp.json"
        original = '{"mcpServers":{"other":{"command":"other"}}}'
        config.write_text(original, encoding="utf-8")
        steps = registration_plan(self.root, ["claude", "codex", "cursor", "opencode"])
        completed = apply(self.store, self.project, self.root, steps)
        self.assertEqual(4, len(completed))
        self.assertIn("other", json.loads(config.read_text())["mcpServers"])
        self.assertEqual([], registration_plan(self.root, ["claude", "codex", "cursor", "opencode"]))
        for row in completed:
            self.store.rollback(self.project, self.root, row["snapshot"])
        self.assertEqual(original, config.read_text())

    def test_mcp_config_conflict(self):
        config = self.root / ".mcp.json"
        config.write_text('{"mcpServers":{"harnessdna":{"command":"other"}}}')
        with self.assertRaises(SafetyError):
            registration_plan(self.root, ["claude"])

    def test_revoke_removes_context(self):
        ident = self.approve("temporary information")
        apply(self.store, self.project, self.root, plan(self.store, self.project, self.root))
        self.store.review(self.project, ident, False)
        apply(self.store, self.project, self.root, plan(self.store, self.project, self.root))
        self.assertNotIn("temporary information", (self.root / "AGENTS.md").read_text())

    def test_profile_and_handoff(self):
        init(self.root)
        self.assertEqual(4, len(profile(self.root)["agents"]))
        self.approve("architecture decision")
        result = handoff(self.store, self.project, self.root, "claude", "codex", "finish tests")
        self.assertIn("finish tests", result)
        self.assertIn("architecture decision", result)
        self.assertIn("Codex", result)
        self.assertIn(str(self.root), mcp_snippets(self.root)["claude_project_mcp_json"]["mcpServers"]["harnessdna"]["args"])


if __name__ == "__main__":
    unittest.main()
