# HarnessDNA

**One Intelligence. Every Agent.**

Portable conversation context for Claude Code, Codex, Cursor and OpenCode.
Search past sessions across projects, then attach selected conversations to a
new agent instead of explaining everything again.

[Quick start](#quick-start) · [Advanced usage](docs/USAGE.md) · [Security](SECURITY.md) · [Architecture](docs/ARCHITECTURE.md)

## Quick start

**1. Download.** Clone the repository or download the ZIP from GitHub.

```bash
git clone https://github.com/rajinikanthvadla-ai/HarnessDNA.git
cd HarnessDNA
```

Install Python 3.11+ with Tk if not already installed. No API key, license
key, or cloud account is required by HarnessDNA.

**2. Open and activate.** Run one command from the extracted folder:

```bash
python -m harnessdna desktop
```

On Windows you can double-click `start-windows.cmd`; on macOS run
`bash start-mac.command` (or use `python3` instead of `python`).

Close your agents, select **Activate HarnessDNA**, keep **Automatic mode**
ticked, review the confirmation, then restart the agents. This is done once,
not per project.

**3. Continue work.** Open the same project in any connected agent and type:

```text
continue my previous work
```

The agent fetches the recent chats of that project from your other agents by
itself. The HarnessDNA window does not need to be open. Mention a topic
("continue the login work") to narrow it down.

**Earlier chats are checked, not trusted.** The agent also receives a list of the
files those chats edited, each marked `same`, `changed`, `missing` or `unknown`
against the disk now, plus commits made since. It is told to check each claim
before acting. See the same check yourself, without an agent:

```bash
python -m harnessdna sessions check --workspace /path/to/project
```

To pick exact conversations yourself, or to bring one from another project,
select them in **All sessions**, create an attachment and paste its prompt.

**Check it.** Select **Test connections**, or run the command below. It starts
each registered server the way the agent does and reports `working`, `failed`
or `not registered`. If you move this folder or upgrade Python, activate again;
HarnessDNA refreshes its own entry.

```bash
python -m harnessdna doctor
```

## How it works

```mermaid
flowchart LR
 A[Agent conversations] --> B[Local session library]
 B --> C[Select conversations]
 C --> D[Handoff passport]
 D --> E[New agent session via MCP]
```

- **Universal library:** find conversations across your workspaces.
- **One-time connection:** register MCP once per supported agent.
- **Handoff passport:** selected context, source session references, context
  integrity hash and a target Git HEAD/status checkpoint. The retrieval tool
  reports when that checkpoint changes.
- **Automatic mode (opt-in):** an agent can fetch recent chats of the project it
  is open in. Every fetch is listed by `hdna sessions reads`; untick it to stop.
- **Explicit sharing:** with automatic mode off, only selected attachments and
  intentionally shared global notes are exposed to global MCP.

| Agent | Capture |
| --- | --- |
| Claude Code | Local archive polling |
| Codex | Local archive polling |
| OpenCode | Opt-in CLI/export polling, all projects on 1.x |
| Cursor | Agent transcript polling (experimental); Markdown export import |

## Project status

**v0.3.0-alpha.1 · Experimental source release.** Capture and retrieval were
exercised on Linux with the real Claude Code 2.1.357, Codex 0.180.0 and OpenCode
1.19.6 clients against a stub model. Cursor and OpenCode 2.x follow their
published formats but have not been run end to end. Archive formats and MCP
registration vary by client version. Native interoperability and packaged
Mac/Windows builds require validation. The library is local but unencrypted;
capture needs consent. A handoff is portable reference context, not native
chat replay. Git checkpoint verification does not prove file contents are
unchanged.

See [advanced commands](docs/USAGE.md) for CLI activation, connection
troubleshooting, rollback and development. [Security policy](SECURITY.md).

Founded by **Rajinikanth Vadla** · [Apache-2.0](LICENSE)
