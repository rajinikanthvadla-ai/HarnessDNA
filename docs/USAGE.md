# HarnessDNA — advanced usage

**One Intelligence. Every Agent.**

The universal, local-first session and intelligence layer for AI coding agents.
Search conversations across all your projects. Attach selected sessions to a new
agent. Continue work with portable context instead of rebuilding your knowledge.

HarnessDNA is an independent open-source project founded by **Rajinikanth Vadla**.

> **v0.3.0-alpha.2 — experimental.** The session adapters, storage and MCP
> handoff are tested using synthetic provider-shaped fixtures. Real client
> versions and native desktop binaries still need validation. Review
> [the security policy](../SECURITY.md) before indexing private conversations.

## One session library

HarnessDNA indexes local conversation archives across workspaces, without
requiring you to register each project individually. It identifies supported
records, captures user and assistant text, reduces duplicate events, and
does not intentionally collect tool outputs, hidden reasoning or credential
stores. Imported text stays on the device.

```mermaid
flowchart LR
  C[Claude Code archive] --> A[Session collectors]
  D[Codex archives] --> A
  O[OpenCode CLI and exports] --> A
  U[Cursor Markdown exports] --> A
  A --> S[(Global session index)]
  S --> UI[Desktop and CLI search]
  S --> H[Explicit multi-session attachment]
  H --> M[Target workspace MCP]
  H --> P[Copyable continuation context]
  G[Developer global notes] --> M
  R[Approved project memory] --> M
```

| Integration | Conversation capture | Attachment |
| --- | --- | --- |
| Claude Code | Opt-in local JSONL scan and polling | MCP / copied context |
| Codex | Opt-in live and archived JSONL scan and polling | MCP / copied context |
| Cursor | Opt-in agent transcript scan (experimental); Markdown exports | MCP / copied context |
| OpenCode | JSON export import; optional local CLI list/export polling | MCP / copied context |

The archive parsers are experimental and version-dependent. The Cursor adapter
reads `~/.cursor/projects/*/agent-transcripts` and has not been verified against
a live client. Cursor stores no exact workspace path, so a session is linked to
a workspace only when another agent or project already identifies it. Only supported text
records are collected; not every event or proprietary internal session state
is portable. Attachments are bounded snapshots, not native chat replay.

## Quick start

Install Python 3.11 or newer (including Tk for the desktop).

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

```sh
python -m pip install .
harnessdna
```

Alternatively run `python -m harnessdna desktop` from the cloned repository.

The **All sessions** tab works without opening a project. Choose Capture all
archives after reviewing the consent prompt. Search across workspaces, select
multiple rows, choose a target agent and folder, and create an attachment.
Copy the full attachment or the MCP retrieval prompt. Start a new session in
the target agent and paste the selected context or retrieval prompt.

## One-time user-level activation

Run from the downloaded source directory (or use hdna if installed):

```sh
python -m harnessdna activate --agents claude codex cursor opencode
python -m harnessdna activate --agents claude codex cursor opencode --apply --capture
```

Use `--auto` instead of `--capture` to also let agents fetch earlier chats of the
project they are open in, and add `--opencode-cli` to include OpenCode. Review
what was fetched with `python -m harnessdna sessions reads`.

The first command previews; the second connects the selected agents and
explicitly consents to local archive capture while the desktop app is open.
Use only the agents you have installed. Close and restart them around activation.
See the activation statuses; a blocked configuration requires manual review.
Run `python -m harnessdna doctor` to start each registered server and confirm it
answers. The OpenCode config layout (1.x or 2.x) is detected; a config containing
comments is left alone and the entry to paste is printed.
The global MCP entry is named harnessdna_global. It can retrieve selected
attachments by a random ID for the configured target agent, and read explicitly
shared global notes. It cannot browse the whole conversation catalog.
Disable Auto capture in the desktop to stop polling; remove only the
harnessdna_global entry from the agent settings to disconnect.

## CLI: universal capture and discovery

```sh
hdna doctor
hdna sessions scan --consent
hdna sessions projects
hdna sessions list --query authentication
hdna sessions list --agent codex
hdna sessions show SESSION_ID
hdna sessions watch --consent --interval 10
```

Capture requires explicit consent because conversation archives may contain
private or proprietary data. The watch command polls until Ctrl+C.
The desktop's opt-in Auto capture setting operates while the window is open.
No always-on OS service is installed.

To add OpenCode CLI capture (current CLI versions supporting session export):

```sh
hdna sessions scan --agents opencode --consent --opencode-cli
```

This explicitly invokes the installed OpenCode CLI, using at most the 50 most
recent sessions per scan. Its own user plugins/configuration may load. Older
versions may require manual JSON export instead. For Cursor, use its built-in
Export Chat feature, then import the Markdown file. For OpenCode export a
session using the command supported by your installed version.

```sh
hdna sessions import cursor conversation.md --workspace /path/to/project
hdna sessions import opencode session.json
```

For watched exports, place Cursor Markdown under the local data directory's
`imports/cursor/` and OpenCode JSON under `imports/opencode/`. These directories
are not created or populated automatically. Cursor Markdown inbox exports lack project
metadata; associate them explicitly or approve cross-project attachment.

## CLI: continue from any supported agent

Find session IDs using `hdna sessions list`. To attach two selected sessions:

```sh
hdna sessions attach SESSION_ID_1 SESSION_ID_2 --to claude --target-project /path/to/project
```

By default cross-project attachment is rejected. Use
`--allow-cross-project` only when you authorize that transfer.

The output includes an immutable context snapshot, handoff passport and a retrieval prompt. If one-time user-level activation succeeded, no per-project MCP registration is required. For the legacy project-scoped connection, follow the optional steps below.
Either paste the snapshot directly into a new conversation or configure the
target project's HarnessDNA MCP server and paste the retrieval prompt.

```sh
hdna --project /path/to/project configure-mcp --agents claude
hdna --project /path/to/project configure-mcp --agents claude --apply
```

Review the preview first. Restart the target agent, approve its MCP registration
as necessary, then paste the generated prompt. The target project's MCP server
can retrieve the explicitly created attachment, not arbitrarily browse the
whole session library. The target-agent label is informational; the security
boundary is the explicitly configured project. A new native session is created
by the user in their chosen agent, not by HarnessDNA.

## Shared global and project memory

Global notes are developer-created and explicitly visible to all configured
HarnessDNA project MCP servers:

```sh
hdna sessions global-memory --add "Prefer type hints and run tests before committing."
hdna sessions global-memory --query tests
hdna sessions global-memory --delete 1
```

Project-scoped memory remains available separately:

```sh
hdna --project /path/to/project init
hdna --project /path/to/project capture
hdna --project /path/to/project memory --state pending
hdna --project /path/to/project approve 1
hdna --project /path/to/project sync
hdna --project /path/to/project sync --apply
hdna --project /path/to/project handoff claude codex --task "Finish authentication tests."
```

Replace IDs with the actual reviewed entries. The project sync engine
preserves native user rules, previews compatible changes, and records local
recovery snapshots. `hdna watch` handles project rules separately from
`hdna sessions watch`.

## Privacy and recovery

```sh
hdna sessions forget SESSION_ID --yes
hdna --project /path/to/project history
hdna --project /path/to/project rollback SNAPSHOT_ID
```

Forgetting a session removes its logical index records and related attachments,
and blocks reimport of that session ID. It does not remove original agent logs,
clipboard copies or guarantee physical erasure from SQLite storage.
The database is not encrypted. Pattern redaction cannot guarantee removal of
all secrets; only index workspaces you are allowed to capture. The application
does not send telemetry or use a hosted backend.

## Client configuration

| Agent | Shared project rules | Project MCP registration |
| --- | --- | --- |
| Claude Code | `CLAUDE.md` | `.mcp.json` |
| Codex | `AGENTS.md` | `.codex/config.toml` |
| Cursor | `.cursor/rules/harnessdna.mdc` | `.cursor/mcp.json` |
| OpenCode | `AGENTS.md` | `opencode.json` (v1/v2) |

The project config registration stores a local absolute executable path.
Do not commit generated machine-specific config. JSONC and conflicts are
intentionally not overwritten. Use `hdna mcp-config` for snippets and
`--opencode-version` only to force a layout.

References: [Claude Code sessions](https://code.claude.com/docs/en/how-claude-code-works),
[Codex rollout implementation](https://github.com/openai/codex/tree/main/codex-rs/rollout),
[Cursor rules](https://cursor.com/docs/context/rules),
[OpenCode CLI commands](https://opencode.ai/docs/cli/commands).

## Development

```sh
python -m unittest discover -s tests -v
python -m compileall -q harnessdna
```

See [architecture](ARCHITECTURE.md), [security](../SECURITY.md),
and [build and packaging](BUILD.md).

## Roadmap

- Validate real-world client session formats and native app packages.
- Verify the Cursor transcript adapter against live clients.
- Incremental high-volume ingestion and migration to new provider schemas.
- Direct native session launch, explicit per-agent authorization and encrypted memory.
- Safe declarative skills and compatible settings distribution.
- Signed installers and versioned interoperability benchmarks.

Contributions are welcome. See [CONTRIBUTING.md](../CONTRIBUTING.md).
Licensed under [Apache-2.0](../LICENSE).
