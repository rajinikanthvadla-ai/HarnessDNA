# HarnessDNA

**One Intelligence. Every Agent.**

A local-first intelligence workspace for AI coding agents. Keep project context,
developer knowledge, compatible project rules and the same memory MCP server
available when you move between Claude Code, Codex, Cursor and OpenCode.

HarnessDNA is an independent open-source project founded by **Rajinikanth Vadla**.

> **Status: v0.1.0-alpha.1 — early development.** The core works against local
> fixtures. Native client interoperability and packaged macOS/Windows builds
> need real-device verification. Do not use it with confidential projects
> until you have reviewed the security model.

## Why HarnessDNA?

Agent-specific instruction files and tools can fragment project knowledge.
HarnessDNA keeps a single project-scoped store, records where knowledge came
from, requests human approval, and renders shared context into each supported
agent's native project rules. It also exposes memory over local MCP and creates
portable handoffs for unfinished tasks.

```mermaid
flowchart LR
  C[Claude Code] <--> A[Project adapters]
  D[Codex] <--> A
  U[Cursor] <--> A
  O[OpenCode] <--> A
  A <--> R[Capture and review]
  R <--> M[(Local SQLite memory)]
  M <--> S[Managed rule sync]
  M <--> P[Project-scoped MCP]
  M <--> H[Handoff summary]
  UI[Desktop and CLI] <--> R
  UI <--> S
  UI <--> H
```

## Alpha capabilities

- Discover local CLI executables, config directory evidence and project rules.
- Capture project rule and skill Markdown as pending, deduplicated records.
- Review, approve, reject and search memory with per-project isolation.
- Preview and apply shared project rules; preserve native content and recover
  snapshots if the target has not changed.
- Poll project files and capture new knowledge while the application or CLI
  watch process is running; optionally synchronize approved context.
- Register the same project-bound memory MCP server in compatible project
  configs, with preview, conflict refusal and rollback.
- Create an agent handoff containing a user-written task summary, Git status
  and approved project context.
- Run without a hosted backend, LLM API keys or telemetry.

## Quick start

Install Python 3.11 or newer (including Tk for the desktop), then:

```sh
git clone https://github.com/rajinikanthvadla-ai/HarnessDNA.git
cd HarnessDNA
python -m venv .venv
```

Activate on macOS/Linux:

```sh
source .venv/bin/activate
```

On Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

Install the local package and open the GUI:

```sh
python -m pip install .
harnessdna
```

You can also run from the cloned repository without installing any third-party
runtime packages: `python -m harnessdna desktop`.

### First CLI workflow

Run from your target project or pass `--project /path/to/project` **before**
the subcommand. Start with a disposable project.

```sh
hdna init
hdna discover
hdna capture
hdna memory --state pending
hdna remember "Use FastAPI for the API and pytest for verification."
hdna memory --state pending
hdna approve 1
hdna sync
hdna sync --apply
hdna configure-mcp
hdna configure-mcp --apply
hdna handoff claude codex --task "Finish authentication tests; review current changes."
```

Replace `1` with the ID you have actually reviewed. The agent-specific
configuration must be trusted by the client; reopen or restart its session as
required. On an existing project, always review the preview. The MCP registration
stores an absolute local executable path, so do not commit machine-specific
generated config. For OpenCode v1, use `--opencode-version 1`.

### Continuous local sync

```sh
hdna watch
# Optional: also write approved context when it changes
hdna watch --apply
```

Stop with Ctrl+C. This is polling, not an OS background service. The desktop
provides corresponding capture and auto-sync toggles while it is open.

### Recovery

```sh
hdna history
hdna rollback 1
hdna memory --query authentication
```

Use the actual snapshot ID. Turn off auto-sync before restoring a snapshot.
Rollback refuses if the target has since changed. The store is local, not encrypted.

## Client integration matrix (alpha targets)

| Agent | Shared project rules | Project MCP registration |
| --- | --- | --- |
| Claude Code | `CLAUDE.md` | `.mcp.json` |
| Codex | `AGENTS.md` | `.codex/config.toml` |
| Cursor | `.cursor/rules/harnessdna.mdc` | `.cursor/mcp.json` |
| OpenCode | `AGENTS.md` | `opencode.json` (v1/v2) |

Rules are updated only within clearly delimited managed sections. Codex and
OpenCode share a single AGENTS.md target. Cursor-specific rule applicability,
config trust and client's own instruction precedence remain client-controlled.
Generates configuration via `hdna mcp-config` if manual registration is preferred.
JSONC and conflicting entries are intentionally not overwritten.

References: [Claude Code](https://code.claude.com/docs/en/overview),
[Codex](https://developers.openai.com/codex/),
[Cursor rules](https://cursor.com/docs/context/rules),
[OpenCode instructions](https://opencode.ai/docs/instructions/),
[OpenCode MCP](https://opencode.ai/docs/mcp-servers/).

## Security and limits

HarnessDNA never automatically imports raw sessions, private keys, login state,
agent permissions, or API credentials. Pattern-based redaction is incomplete.
Review every captured record; an agent-generated proposal remains pending.
Local backups may contain original project-file content, and the database is
not encrypted. Do not select projects containing secrets in rules or settings.
Approved memory is data, not a new authority or a system prompt.
See [SECURITY.md](SECURITY.md) and [Architecture](docs/ARCHITECTURE.md).

This alpha does **not** replay proprietary chat history, execute other agents,
transfer billing or model settings, install executable skills, synchronize
global user settings, or guarantee agent adherence. It does not silently
replace entire configuration files with cross-provider copies. There is no
automatic login, cloud sync, signed installer, or always-on OS daemon yet.

## Development

```sh
python -m unittest discover -s tests -v
python -m compileall -q harnessdna
```

The CI workflow defines source tests on Linux, macOS and Windows and experimental
desktop/CLI packaging. See [Build and packaging](docs/BUILD.md).

## Roadmap

- Broader supported-client compatibility tests and native packaging.
- Explicit user-approved session import adapters and provenance-aware retrieval.
- Safe declarative skills and compatible settings distribution.
- Versioned protocol and public agent handoff benchmarks.
- Signed installers, stronger local secret handling and optional encrypted sync.

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).
Licensed under [Apache-2.0](LICENSE).
