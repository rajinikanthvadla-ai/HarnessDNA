"""Synthetic provider-shaped transcript fixtures; no private user conversations."""
from datetime import datetime, timezone
import json
import re
import subprocess
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from harnessdna.core import Store, SafetyError
from harnessdna import activation
from harnessdna.sessions import SessionStore, MAX_ATTACHMENT, MAX_CONTINUE, MAX_LINE
from harnessdna.mcp import handle


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / "project-a"
        self.other = self.base / "project-b"
        self.root.mkdir()
        self.other.mkdir()
        self.store = Store(self.base / "data")
        self.hub = SessionStore(self.store)
        self.pid, _ = self.store.project(self.root)

    def write_jsonl(self, path, rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        return path

    def codex(self, folder=None, native="cx-1", workspace=None):
        path = (folder or self.base) / f"rollout-{native}.jsonl"
        return self.write_jsonl(path, [
            {"type":"session_meta","timestamp":"2026-01-01T12:00:00Z","payload":{"id":native,"cwd":str(workspace or self.root)}},
            {"type":"response_item","payload":{"type":"message","role":"developer","content":[{"type":"input_text","text":"internal instructions"}]}},
            {"type":"response_item","payload":{"type":"message","role":"user","content":[{"type":"input_text","text":"Build authentication"}]}},
            {"type":"event_msg","timestamp":"2026-01-01T12:01:00Z","payload":{"type":"user_message","message":"Build authentication"}},
            {"type":"event_msg","timestamp":"2026-01-01T12:02:00Z","payload":{"type":"agent_message","message":"Use JWT with pytest"}},
            {"type":"response_item","payload":{"type":"function_call_output","output":"private terminal results"}},
        ])

    def claude(self, folder=None, native="cl-1", workspace=None):
        path = (folder or self.base) / f"{native}.jsonl"
        return self.write_jsonl(path, [
            {"type":"user","uuid":"m1","sessionId":native,"cwd":str(workspace or self.other),"message":{"role":"user","content":"Review the database"}},
            {"type":"assistant","uuid":"m2","sessionId":native,"message":{"role":"assistant","content":[{"type":"thinking","thinking":"hidden reasoning"},{"type":"text","text":"Use PostgreSQL"},{"type":"tool_use","input":{"private":"do not index"}}]}},
            {"type":"user","uuid":"m3","sessionId":native,"message":{"role":"user","content":[{"type":"tool_result","content":"secret tool output"}]}},
            {"type":"assistant","uuid":"m4","sessionId":native,"isSidechain":True,"message":{"role":"assistant","content":"subagent hidden"}},
        ])

    def test_discovery_across_all_workspaces(self):
        codex = self.base / "codex"
        claude = self.base / "claude"
        self.codex(codex)
        self.claude(claude)
        roots = [("claude",claude,"*.jsonl"),("codex",codex,"rollout-*.jsonl")]
        report = self.hub.scan(roots=roots)
        self.assertEqual(2, report["updated"])
        self.assertEqual(2, len(self.hub.projects()))
        self.assertEqual(1, len(self.hub.list(query="PostgreSQL")))
        self.assertEqual(0, self.hub.scan(roots=roots)["updated"])
        self.assertEqual(1, len(self.hub.list(agent="codex")))

    def test_codex_deduplicate_and_filter(self):
        ident, _ = self.hub.ingest("codex",self.codex())
        messages = self.hub.get(ident)["messages"]
        self.assertEqual(["Build authentication","Use JWT with pytest"],[m["body"] for m in messages])
        self.assertNotIn("private terminal results", str(messages))
        self.assertNotIn("internal instructions", str(messages))

    def test_claude_filter(self):
        ident, _ = self.hub.ingest("claude",self.claude())
        messages = self.hub.get(ident)["messages"]
        self.assertEqual(["Review the database","Use PostgreSQL"], [m["body"] for m in messages])

    def test_active_session_update_and_partial_tail(self):
        path = self.codex()
        ident, _ = self.hub.ingest("codex",path)
        with path.open("a",encoding="utf-8") as f:
            f.write(json.dumps({"type":"event_msg","timestamp":"2026-01-01T12:03:00Z","payload":{"type":"user_message","message":"Run tests"}})+"\n")
            f.write('{"type":"event_msg"')
        second, updated = self.hub.ingest("codex",path)
        self.assertEqual(ident,second)
        self.assertTrue(updated)
        self.assertEqual(3,self.hub.get(ident)["total"])

    def test_cursor_export(self):
        path = self.base / "cursor.md"
        path.write_text("# Cursor conversation\n\nUse Redis.\napi_key=private-test-token",encoding="utf-8")
        ident, _ = self.hub.ingest("cursor", path, str(self.root))
        row = self.hub.get(ident)
        self.assertEqual("transcript",row["messages"][0]["role"])
        self.assertNotIn("private-test-token",str(row))
        self.assertIn("Redis",str(row))
        self.assertEqual(str(self.root),row["directory"])

    def test_opencode_export(self):
        path = self.base / "open.json"
        path.write_text(json.dumps({"info":{"id":"ses_1","directory":str(self.root),"title":"API"},
            "messages":[{"info":{"role":"user"},"parts":[{"type":"text","text":"Make API"}]},
                        {"type":"assistant","content":[{"type":"text","text":"Done"},{"type":"tool","text":"hidden"}]}]}),encoding="utf-8")
        ident, _ = self.hub.ingest("opencode",path)
        self.assertEqual(["Make API","Done"],[m["body"] for m in self.hub.get(ident)["messages"]])

    def test_opencode_cli_invocation(self):
        listing = [{"id":"ses_good","updated":100},{"id":"--danger","updated":1}]
        exported = {"info":{"id":"ses_good","directory":str(self.root)},"messages":[{"type":"user","content":[{"type":"text","text":"Hello"}]}]}
        def refresh(version):
            calls = []
            def fake_run(args, **kwargs):
                if args[1] == "--version":
                    return subprocess.CompletedProcess(args, 0, stdout=version)
                calls.append(args[1:])
                kwargs["stdout"].write(json.dumps(exported if "export" in args else listing).encode())
            with patch("harnessdna.sessions.shutil.which",return_value="/fake/opencode"), patch("harnessdna.sessions.subprocess.run",side_effect=fake_run):
                return self.hub.refresh_opencode()["updated"], calls
        updated, calls = refresh("1.19.6\n")
        self.assertEqual(1,updated)
        self.assertEqual("db",calls[0][0])
        self.assertEqual(["export","ses_good"],calls[1])
        self.assertEqual(2,len(calls))
        self.assertEqual(0,refresh("1.19.6\n")[0])
        listing[0]["updated"] = 101
        self.assertEqual((1,[["session","list","--max-count","50","--format","json"],["session","export","ses_good"]]),refresh("2.6.7\n"))

    def test_oversized_record_does_not_lose_conversation(self):
        path = self.codex()
        lines = path.read_text(encoding="utf-8").splitlines()
        lines.insert(1,json.dumps({"type":"response_item","payload":{"image":"x"*(MAX_LINE+10)}}))
        path.write_text("\n".join(lines)+"\n",encoding="utf-8")
        ident, _ = self.hub.ingest("codex",path)
        self.assertEqual(2,self.hub.get(ident)["total"])

    def test_claude_client_noise_is_not_chat(self):
        path = self.base/"noise.jsonl"
        texts = ["<command-name>/clear</command-name>","<local-command-stdout>ok</local-command-stdout>","<system-reminder>hidden</system-reminder>Real question"]
        self.write_jsonl(path,[{"type":"user","sessionId":"n","cwd":str(self.root),"uuid":str(i),"message":{"role":"user","content":t}} for i,t in enumerate(texts)])
        ident, _ = self.hub.ingest("claude",path)
        self.assertEqual("Real question",self.hub.list()[0]["title"])
        self.assertEqual(1,self.hub.get(ident)["total"])

    def test_cursor_native_transcripts(self):
        self.hub.ingest("codex",self.codex())
        encoded = re.sub(r"[^A-Za-z0-9]+","-",str(self.root)).strip("-")
        base = self.base/"projects"
        for name, project in (("one",encoded),("two","c-Unknown-place")):
            folder = base/project/"agent-transcripts"/name
            folder.mkdir(parents=True)
            self.write_jsonl(folder/f"{name}.jsonl",[
                {"role":"user","message":{"content":[{"type":"text","text":"<user_query>\nAdd login\n</user_query>"}]}},
                {"role":"assistant","message":{"content":[{"type":"text","text":"Done"},{"type":"tool_use","name":"x"}]}}])
        self.write_jsonl(base/"other.jsonl",[{"role":"user","message":{"content":"not a transcript"}}])
        report = self.hub.scan(roots=[("cursor",base,"*.jsonl")])
        self.assertEqual((2,[]),(report["updated"],report["errors"]))
        rows = {r["directory"]:r for r in self.hub.list(agent="cursor")}
        known = self.hub.list(agent="codex")[0]["directory"]
        self.assertEqual({known,"(cursor: c-Unknown-place)"},set(rows))
        self.assertEqual("Add login",rows[known]["title"])

    def call_continue(self, agent, workspace, cwd=None, **extra):
        request={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"continue_previous_work","arguments":{"workspace":str(workspace),**extra}}}
        with patch("harnessdna.mcp.Path.cwd",return_value=cwd or self.base), patch.object(SessionStore,"roots",return_value=self.sources):
            result = handle(self.store,None,request,agent=agent)["result"]
        text = result["content"][0]["text"]
        return text if result.get("isError") else json.loads(text)

    def automatic_setup(self):
        """One chat per agent in self.root and a private one in self.other."""
        for root in (self.root,self.other):
            (root/".git").mkdir()
        def codex(name, root, text):
            self.write_jsonl(self.base/"arch"/f"{name}.jsonl",[{"type":"session_meta","payload":{"id":name,"cwd":str(root)}},
                {"type":"event_msg","timestamp":"2026-01-01T10:00:00Z","payload":{"type":"user_message","message":text}}])
        (self.base/"arch").mkdir()
        codex("mine",self.root,"Use JWT with 15 minute expiry")
        codex("sub",self.root/"api","Subfolder decision")
        codex("private",self.other,"PRIVATE OTHER PROJECT")
        folder = self.base/"cur"/re.sub(r"[^A-Za-z0-9]+","-",str(self.root)).strip("-")/"agent-transcripts"/"one"
        folder.mkdir(parents=True)
        self.write_jsonl(folder/"one.jsonl",[{"role":"user","message":{"content":[{"type":"text","text":"Cursor chose Redis"}]}}])
        self.sources = [("codex",self.base/"arch","*.jsonl"),("cursor",self.base/"cur","*.jsonl")]

    def test_automatic_mode_finds_project_chats_without_an_attachment(self):
        self.automatic_setup()
        self.assertIn("Automatic mode is off",self.call_continue("claude",self.root))
        listing = {"jsonrpc":"2.0","id":1,"method":"tools/list"}
        names = lambda: [t["name"] for t in handle(self.store,None,listing,agent="claude")["result"]["tools"]]
        self.assertNotIn("continue_previous_work",names())
        activation.save_settings(self.store,["claude","codex","cursor"],True,False,True)
        self.assertIn("continue_previous_work",names())
        start = {"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}
        self.assertIn("continue_previous_work",handle(self.store,None,start,agent="claude")["result"]["instructions"])
        self.assertNotIn("instructions",handle(self.store,None,start,agent="opencode")["result"])
        text = json.dumps(self.call_continue("claude",self.root))
        for expected in ("15 minute expiry","Subfolder decision","Cursor chose Redis"):
            self.assertIn(expected,text)
        self.assertNotIn("PRIVATE",text)
        self.assertEqual(1,len(self.call_continue("claude",self.root,query="15 minute")["conversations"]))
        self.assertEqual("claude",self.hub.auto_reads()[0]["agent"])

    def test_automatic_mode_stays_in_the_open_project(self):
        self.automatic_setup()
        activation.save_settings(self.store,["claude","cursor"],True,False,True)
        self.assertIn("only reads the project",self.call_continue("claude",self.other,cwd=self.root))
        self.assertIn("not found",self.call_continue("claude",self.base/"missing"))
        self.assertIn("absolute path",self.call_continue("claude","."))
        self.assertIn("specific project",self.call_continue("cursor",Path.home()))

    def test_automatic_mode_through_a_linked_folder(self):
        self.automatic_setup()
        link = self.base/"link"
        try:
            link.symlink_to(self.root,target_is_directory=True)
        except OSError:
            self.skipTest("Symlinks not available")
        self.write_jsonl(self.base/"arch"/"linked.jsonl",[{"type":"session_meta","payload":{"id":"linked","cwd":str(link)}},
            {"type":"event_msg","payload":{"type":"user_message","message":"Saved through the link"}}])
        activation.save_settings(self.store,["claude","codex"],True,False,True)
        for workspace in (link,self.root):
            text = json.dumps(self.call_continue("claude",workspace))
            self.assertIn("Saved through the link",text)
            self.assertIn("15 minute expiry",text)
            self.assertNotIn("PRIVATE",text)

    def test_automatic_mode_leaves_out_the_asking_chat(self):
        self.automatic_setup()
        stamp = datetime.now(timezone.utc).isoformat()
        self.write_jsonl(self.base/"arch"/"live.jsonl",[{"type":"session_meta","payload":{"id":"live","cwd":str(self.root)}},
            {"type":"event_msg","timestamp":stamp,"payload":{"type":"user_message","message":"continue my work"}}])
        activation.save_settings(self.store,["claude","codex"],True,False,True)
        self.assertNotIn("continue my work",json.dumps(self.call_continue("codex",self.root)))
        self.assertIn("continue my work",json.dumps(self.call_continue("claude",self.root)))

    def test_automatic_mode_bounded(self):
        self.automatic_setup()
        self.write_jsonl(self.base/"arch"/"big.jsonl",[{"type":"session_meta","payload":{"id":"big","cwd":str(self.root)}}]+
            [{"type":"event_msg","timestamp":"2026-02-01T10:00:00Z","payload":{"type":"user_message","message":"x"*30000}}]*3)
        activation.save_settings(self.store,["claude","codex","cursor"],True,False,True)
        rows = self.call_continue("claude",self.root)["conversations"]
        self.assertGreater(len(rows),1)
        self.assertLessEqual(sum(len(r["text"]) for r in rows),MAX_CONTINUE)

    def test_library_sorted_by_conversation_time(self):
        for name, stamp in (("new","2026-03-01T10:00:00Z"),("old","2026-01-01T10:00:00Z")):
            path = self.base/f"{name}.jsonl"
            self.write_jsonl(path,[{"type":"session_meta","payload":{"id":name,"cwd":str(self.root)}},
                                   {"type":"event_msg","timestamp":stamp,"payload":{"type":"user_message","message":name}}])
            self.hub.ingest("codex",path)
        self.assertEqual(["new","old"],[r["title"] for r in self.hub.list()])

    def test_malformed_archive_does_not_destroy_data(self):
        path = self.codex()
        ident, _ = self.hub.ingest("codex",path)
        with path.open("a",encoding="utf-8") as f:
            f.write("not JSON\n")
        with self.assertRaises(SafetyError):
            self.hub.ingest("codex",path)
        self.assertEqual(2,self.hub.get(ident)["total"])

    def test_attachment_mcp_scope_and_multiple_sessions(self):
        a, _ = self.hub.ingest("codex",self.codex())
        b, _ = self.hub.ingest("claude",self.claude())
        with self.assertRaises(SafetyError):
            self.hub.attach([a,b],"claude",self.root)
        result = self.hub.attach([a,b],"claude",self.root,True)
        self.assertIn("Use JWT",result["body"])
        self.assertIn("PostgreSQL",result["body"])
        self.assertIn(result["id"],result["prompt"])
        request={"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"session_attachment_get","arguments":{"attachment_id":result["id"]}}}
        reply = handle(self.store,self.pid,request)
        self.assertFalse(reply["result"].get("isError"))
        self.assertIn("PostgreSQL",reply["result"]["content"][0]["text"])
        other, _ = self.store.project(self.other)
        reply = handle(self.store,other,request)
        self.assertTrue(reply["result"]["isError"])

    def test_forget_drops_attachments_and_prevents_reingest(self):
        path = self.codex()
        ident, _ = self.hub.ingest("codex",path)
        att=self.hub.attach([ident],"claude",self.root)
        self.hub.forget(ident)
        self.assertEqual([], self.hub.list())
        self.assertEqual((None, False),self.hub.ingest("codex",path,force=True))
        with self.assertRaises(SafetyError):
            self.hub.attachment(self.pid,att["id"])
        self.assertTrue(path.exists())

    def test_global_note_visible_in_multiple_projects(self):
        ident=self.hub.global_note("Use type hints.")
        for root in (self.root,self.other):
            pid,_=self.store.project(root)
            reply=handle(self.store,pid,{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"global_memory_search","arguments":{"query":"type hints"}}})
            self.assertIn("Use type hints.", reply["result"]["content"][0]["text"])
        self.hub.delete_note(ident)
        self.assertEqual([],self.hub.global_notes())

    def test_attachment_bounded(self):
        path=self.base/"large.jsonl"
        rows=[{"type":"session_meta","payload":{"id":"large","cwd":str(self.root)}}]
        rows += [{"type":"event_msg","payload":{"type":"user_message","message":"x"*30000}} for _ in range(6)]
        self.write_jsonl(path,rows)
        ident,_=self.hub.ingest("codex",path)
        attachment=self.hub.attach([ident],"claude",self.root)
        self.assertLessEqual(len(attachment["body"]),MAX_ATTACHMENT)
        self.assertIn("truncated",attachment["body"])

    def test_symlink_archive_ignored(self):
        target=self.codex()
        folder=self.base/"archives"
        folder.mkdir()
        try:
            (folder/"rollout-link.jsonl").symlink_to(target)
        except OSError:
            self.skipTest("Symlinks not available")
        result=self.hub.scan(roots=[("codex",folder,"rollout-*.jsonl")])
        self.assertEqual(0,result["updated"])
        self.assertEqual([],self.hub.list())


if __name__ == "__main__":
    unittest.main()
