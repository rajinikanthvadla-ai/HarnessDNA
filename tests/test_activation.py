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
from unittest.mock import patch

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
        # OpenCode creates this file on first run; it takes precedence.
        jsonc = path.with_suffix(".jsonc")
        jsonc.write_text('{"$schema":"https://opencode.ai/config.json"}')
        rows = activation.apply(activation.prepare(["opencode"],self.paths))
        self.assertEqual(("configured",str(jsonc)),(rows[0]["status"],rows[0]["path"]))
        self.assertTrue(json.loads(jsonc.read_text())["mcp"]["harnessdna_global"]["enabled"])
        original = '{\n  // keep me\n  "mcp": {}\n}'
        jsonc.write_text(original)
        row = activation.prepare(["opencode"],self.paths)[0]
        self.assertEqual("blocked",row["status"])
        self.assertIn("harnessdna_global",row["detail"])
        self.assertEqual(original,jsonc.read_text())

    def test_opencode_layout_detected(self):
        path = self.paths["opencode"]
        path.parent.mkdir(parents=True)
        path.write_text('{"mcp":{"existing":{"type":"local","command":["other"]}}}')
        activation.apply(activation.prepare(["opencode"],self.paths))
        self.assertEqual({"existing","harnessdna_global"},set(json.loads(path.read_text())["mcp"]))
        path.write_text('{"mcp":{"servers":{"existing":{"type":"local","command":["other"]}}}}')
        activation.apply(activation.prepare(["opencode"],self.paths))
        self.assertEqual({"existing","harnessdna_global"},set(json.loads(path.read_text())["mcp"]["servers"]))

    def test_moved_install_is_refreshed(self):
        old = ["C:\\Old\\python.exe","C:\\Old\\HarnessDNA\\harnessdna\\entry.py","global-mcp","--agent"]
        for path in self.paths.values():
            path.parent.mkdir(parents=True,exist_ok=True)
        self.paths["claude"].write_text(json.dumps({"mcpServers":{"harnessdna_global":{"type":"stdio","command":old[0],"args":old[1:]+["claude"],"env":{"KEEP":"1"}}}}))
        self.paths["opencode"].write_text(json.dumps({"mcp":{"harnessdna_global":{"type":"local","command":old+["opencode"]}}}))
        self.paths["codex"].write_text('model = "x" # note\n\n[mcp_servers.harnessdna_global]\ncommand = %s\nargs = %s\nstartup_timeout_sec = 30\n\n[mcp_servers.other]\ncommand = "keep"\n'
                                       % (json.dumps(old[0]),json.dumps(old[1:]+["codex"])))
        agents = ["claude","codex","opencode"]
        self.assertEqual({"failed"},{r["status"] for r in activation.diagnose(agents,self.paths)})
        self.assertEqual({"configured"},{r["status"] for r in activation.apply(activation.prepare(agents,self.paths))})
        self.assertEqual("1",json.loads(self.paths["claude"].read_text())["mcpServers"]["harnessdna_global"]["env"]["KEEP"])
        text = self.paths["codex"].read_text()
        servers = tomllib.loads(text)["mcp_servers"]
        self.assertIn("# note",text)
        self.assertEqual({"command":"keep"},servers["other"])
        self.assertEqual(30,servers["harnessdna_global"]["startup_timeout_sec"])
        self.assertEqual(sys.executable and str(Path(sys.executable).resolve()),servers["harnessdna_global"]["command"])

    def test_doctor_starts_servers_but_never_foreign_commands(self):
        with patch.dict(os.environ,{"HARNESSDNA_HOME":str(self.root/"doctor")}):
            self.assertEqual({"not registered"},{r["status"] for r in activation.diagnose(list(self.paths),self.paths)})
            activation.apply(activation.prepare(list(self.paths),self.paths))
            self.assertEqual({"working"},{r["status"] for r in activation.diagnose(list(self.paths),self.paths)})
        self.paths["cursor"].write_text('{"mcpServers":{"harnessdna_global":{"command":"foreign","args":["global-mcp"]}}}')
        with patch("harnessdna.activation.subprocess.run") as run:
            self.assertEqual("failed",activation.diagnose(["cursor"],self.paths)[0]["status"])
            run.assert_not_called()

    def test_library_location_survives_filtered_environment(self):
        # Codex does not forward variables such as HARNESSDNA_HOME.
        _, attachment = self.make_attachment()
        with patch.dict(os.environ,{"HARNESSDNA_HOME":str(self.store.directory)}):
            activation.apply(activation.prepare(["claude"],self.paths))
        entry = json.loads(self.paths["claude"].read_text())["mcpServers"]["harnessdna_global"]
        call = {"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"session_attachment_get","arguments":{"attachment_id":attachment["id"]}}}
        env = {k:v for k,v in os.environ.items() if k != "HARNESSDNA_HOME"}
        output = subprocess.run([entry["command"],*entry["args"]],input=json.dumps(call)+"\n",capture_output=True,text=True,env=env,check=True)
        self.assertIn("Implement authentication",json.loads(output.stdout)["result"]["content"][0]["text"])

    def test_bom_config_accepted(self):
        path = self.paths["cursor"]
        path.parent.mkdir()
        path.write_bytes(b'\xef\xbb\xbf{"setting":true}')
        self.assertEqual("configured",activation.apply(activation.prepare(["cursor"],self.paths))[0]["status"])
        self.assertTrue(json.loads(path.read_text(encoding="utf-8"))["setting"])

    def test_read_only_tools_are_annotated(self):
        tools = handle(self.store,None,{"jsonrpc":"2.0","id":1,"method":"tools/list"},agent="codex")["result"]["tools"]
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in tools))
        every = handle(self.store,"p",{"jsonrpc":"2.0","id":1,"method":"tools/list"})["result"]["tools"]
        self.assertFalse(next(t for t in every if t["name"]=="memory_propose")["annotations"]["readOnlyHint"])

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
