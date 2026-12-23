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

In **All sessions**, select **Activate HarnessDNA**, choose your installed
agents, approve the configuration preview and optional local history capture,
then restart those agents. HarnessDNA registers its own user-level MCP
entry, so you do not configure every project separately.

**3. Continue work.** Search a previous conversation, select one or more
sessions, select a target agent and project, and create an attachment.
Copy the generated retrieval prompt into the new session. The target agent
can fetch the approved context through HarnessDNA MCP. If registration is
blocked by an incompatible config, copy the context directly instead.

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
- **Explicit sharing:** only selected attachments and intentionally shared
  global notes are exposed to global MCP.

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
