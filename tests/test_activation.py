"""Activation and passport tests run against isolated synthetic configuration."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

from harnessdna import activation
from harnessdna.core import Store, SafetyError
from harnessdna.sessions import SessionStore
from harnessdna.mcp import handle


class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir()
        self.paths = activation.config_paths(self.home, {})
        self.store = Store(self.root / "data")
        self.project = self.root / "work"
        self.project.mkdir()

    def test_preview_and_merge_all(self):
        path = self.paths["cursor"]
        path.parent.mkdir()
        path.write_text(json.dumps({"mcpServers":{"existing":{"command":"other","env":{"TOKEN":"secret"}}},"setting":True}))
        rows = activation.prepare(list(self.paths), self.paths)
        self.assertTrue(all(row["status"] == "ready" for row in rows))
        self.assertNotIn("secret", str(activation.public(rows)))
        self.assertFalse(self.paths["codex"].exists())
        result = activation.apply(rows)
        self.assertTrue(all(r["status"] == "configured" for r in result))
        cursor = json.loads(path.read_text())
        self.assertEqual("secret",cursor["mcpServers"]["existing"]["env"]["TOKEN"])
        self.assertTrue(cursor["setting"])
        self.assertIn("harnessdna_global", cursor["mcpServers"])
        self.assertIn("harnessdna_global", tomllib.loads(self.paths["codex"].read_text())["mcp_servers"])
        self.assertTrue(all(row["status"] == "configured" for row in activation.prepare(list(self.paths),self.paths)))

    def test_conflicts_and_concurrent_edit(self):
        path = self.paths["cursor"]
        path.parent.mkdir()
        path.write_text('{"mcpServers":{"harnessdna_global":{"command":"foreign"}}}')
        self.assertEqual("blocked",activation.prepare(["cursor"],self.paths)[0]["status"])
        path.write_text("{}")
        rows = activation.prepare(["cursor"],self.paths)
        path.write_text('{"setting":true}')
        self.assertEqual("blocked",activation.apply(rows)[0]["status"])
        self.assertEqual({"setting":True},json.loads(path.read_text()))

    def test_opencode_version_and_jsonc(self):
        path = self.paths["opencode"]
        path.parent.mkdir(parents=True)
        path.write_text('{"mcp":{"existing":{"type":"local","command":["other"]}}}')
        self.assertEqual("blocked",activation.prepare(["opencode"],self.paths,2)[0]["status"])
        self.assertEqual("configured",activation.apply(activation.prepare(["opencode"],self.paths,1))[0]["status"])
        path.with_suffix(".jsonc").write_text("{}")
        self.assertEqual("blocked", activation.prepare(["opencode"],self.paths)[0]["status"])

    def test_activation_preferences(self):
        activation.save_settings(self.store,["claude","codex"],True)
        self.assertEqual(["claude","codex"],activation.load_settings(self.store)["agents"])
        self.assertTrue(activation.load_settings(self.store)["auto_capture"])

    def make_attachment(self):
        hub = SessionStore(self.store)
        file = self.root / "rollout-test.jsonl"
        file.write_text("\n".join(json.dumps(x) for x in [
            {"type":"session_meta","payload":{"id":"test","cwd":str(self.project)}},
            {"type":"event_msg","payload":{"type":"user_message","message":"Implement authentication"}}]))
        ident,_ = hub.ingest("codex",file)
        return hub,hub.attach([ident],"claude",self.project)

    def test_global_mcp_from_another_directory(self):
        hub, attachment = self.make_attachment()
        call = {"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"session_attachment_get","arguments":{"attachment_id":attachment["id"]}}}
        args = activation.executable_args(["global-mcp","--agent","claude"])
        env = dict(os.environ, HARNESSDNA_HOME=str(self.store.directory))
        env.pop("PYTHONPATH",None)
        output = subprocess.run(args,input=json.dumps(call)+"\n",capture_output=True,text=True,cwd=self.project,env=env,check=True)
        result = json.loads(output.stdout)["result"]
        self.assertFalse(result.get("isError"))
        self.assertIn("Implement authentication",result["content"][0]["text"])
        self.assertIn("context_integrity",result["content"][0]["text"])
        other = handle(self.store,None,call,agent="codex")
        self.assertTrue(other["result"]["isError"])
        tools = handle(self.store,None,{"jsonrpc":"2.0","id":1,"method":"tools/list"},agent="claude")
        self.assertEqual({"global_memory_search","session_attachment_get"},{t["name"] for t in tools["result"]["tools"]})

    @unittest.skipUnless(shutil.which("git"),"Git unavailable")
    def test_passport_git_checkpoint(self):
        def git(*args):
            subprocess.run(["git","-C",str(self.project),*args],check=True,capture_output=True)
        git("init")
        git("-c","user.name=Fixture","-c","user.email=fixture@example.invalid","commit","--allow-empty","-m","test")
        hub, attachment = self.make_attachment()
        result = hub.attachment_for_agent("claude",attachment["id"])
        self.assertEqual("verified",result["passport"]["context_integrity"])
        self.assertEqual("matching-head-and-status",result["passport"]["git"])
        (self.project/"new-file.txt").write_text("new")
        result = hub.attachment_for_agent("claude",attachment["id"])
        self.assertEqual("changed-head-or-status",result["passport"]["git"])

    def test_duplicate_json_refused(self):
        path = self.paths["cursor"]
        path.parent.mkdir()
        path.write_text('{"setting":1,"setting":2}')
        self.assertEqual("blocked",activation.prepare(["cursor"],self.paths)[0]["status"])


if __name__ == "__main__":
    unittest.main()
