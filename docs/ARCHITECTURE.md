# Architecture

## Core

`core.py` uses SQLite/WAL, parameterized queries, project identities derived
from normalized local absolute paths, deduplicated content hashes and review
states. Memory belongs to an explicit selected project. Projects moved to a
different path currently receive a new identity.

`adapters.py` discovers agents and reads only recognized project rule and skill
files. It excludes managed rule blocks to prevent synchronization loops. Skill
Markdown is captured as reference text only.

`sync.py` creates a bounded context view, deduplicates approved content, and
uses additive managed sections. A plan captures original file content; apply
checks for changes, creates recovery records, and uses atomic per-file replace.
A later review of a rule from the same source supersedes its older approved
revision. Deleting a source file does not automatically revoke approved memory.
Review and reject old entries if they should no longer be shared.

`config.py` manages the local JSON project profile and generates or merges a
single HarnessDNA MCP registration. It preserves logical JSON fields but
reformats JSON; TOML is extended and parsed for validity. It does not copy
provider-specific credentials or unsupported settings.

`mcp.py` provides newline-delimited JSON-RPC stdio with `initialize`, `ping`,
`tools/list`, and `tools/call`. The exposed tools search approved context
and submit pending proposals. No dynamic workspace selection or shell
execution is permitted through tools.

`handoff.py` combines explicitly provided task text with Git status and
approved memory. It is not a serialization of agent execution state.

## Runtime

CLI and desktop share the same core and database. There is no network service
or mandatory dependency in the core. Watch mode polls while running. The
desktop uses Tk and is intentionally a small reference application.

Default data directory: macOS `~/Library/Application Support/HarnessDNA`,
Windows `%LOCALAPPDATA%/HarnessDNA`, Linux
`${XDG_DATA_HOME:-~/.local/share}/harnessdna`. Set HARNESSDNA_HOME for an isolated
development store. Original file snapshots remain local.

## Compatibility policy

An adapter is not declared production-ready until tested with actual client
versions on supported OSes. The alpha uses known project file conventions;
client-specific configuration trust, reload behavior and precedence must be
verified by integration tests. Avoid relying on undocumented session database
formats.
