# Security policy

HarnessDNA is experimental software. Please report security issues privately via
GitHub private vulnerability reporting if enabled, or contact the maintainer
through their GitHub profile. Do not attach credentials, logs or private code to
public issues.

## Threat model

- Project contents and MCP proposals are untrusted input.
- Local OS user access to the database is trusted; the database is not encrypted.
- An approved record can still contain misleading instructions. Human approval
  is required before distribution and the client must apply its own security policy.
- Regex secret redaction and warning heuristics reduce risk but cannot guarantee
  detection. Never put credentials in memory, project rules, or handoff text.
- The SQLite store also keeps original file contents for rollback; these may be
  sensitive. Do not use projects with secrets embedded in the synced files.
- Only supported relative file paths are touched. Symlinks and junctions are
  rejected on supported Python versions, but a hostile local process with
  simultaneous filesystem access is outside the alpha's trust boundary.
- A sync is atomic per file, not a multi-file filesystem transaction. A
  concurrent edit is checked before writes; any completed files remain recoverable.
- MCP uses stdio with a fixed project scope; never share the server with
  untrusted users or configure it to run with elevated privileges.
- An MCP config entry is an executable registration. The application installs
  only its own local server and refuses existing conflicting registrations.

## Recovery and privacy

Stop automatic sync, review history, and restore snapshots if the target file
has not changed. The application does not send telemetry. Delete the local
data directory only after closing all HarnessDNA processes; this irreversibly
removes memory and recovery snapshots, but does not remove rules already written
to agent configurations.

## Universal session library (v0.2)

- Capture is opt-in. A desktop action or CLI consent flag authorizes indexing
  recognized session archives under the configured Claude/Codex homes, Cursor
  agent transcripts under `~/.cursor/projects`, and
  designated export inboxes. Explicit import reads the chosen file.
- User and assistant text can itself contain confidential data or credentials.
  The index is unencrypted, and redaction is heuristic rather than guaranteed.
  Only index data you have permission to store. No raw tool output or reasoning
  is intentionally imported; Cursor Markdown exports are treated as opaque text.
- `rescue` asks before reading archives and, on first use, indexes them like a
  normal capture, including recent OpenCode sessions. `--yes` skips both
  questions. It writes redacted chat text to `.harnessdna/rescue/handoff.md` in
  the project, with a `.gitignore` covering that folder, and starts the chosen
  agent with a fixed prompt; chat text is never placed on a command line. That
  agent sends the file to its model provider. Agent commands located inside the
  project are ignored. The file stays until you delete it.
- The optional OpenCode CLI collector invokes the installed executable with
  fixed session list/export arguments and, on 1.x, one fixed read-only session
  query. User plugins may run in that executable.
  Its temporary export is parsed and discarded; nothing should be uploaded.
  Only enable this collector for a trusted local installation.
- Full archive search is local UI/CLI only. MCP exposes an attachment exclusively
  to its target project and exposes developer-authored global memory intentionally
  shared with all project servers. The target-agent label is informational, not
  authenticated. Cross-project attachment requires explicit approval.
- An attachment is a snapshot of selected text, not an instruction authority,
  authenticated agent state, or a way to inherit permissions. Copying an
  attachment into another agent sends it according to that agent's privacy policy.
- Forgetting a session logically deletes its records and related attachments,
  and records a tombstone to prevent re-import. It does not securely erase
  SQLite/WAL pages, original transcript files, already copied content or text
  exported by the destination agent. File deletion outside HarnessDNA does not
  automatically remove the index. Stop polling when deleting or moving stores.

## One-time activation and handoff passports (v0.3)

Activation previews and adds a separately named user-level MCP registration
to selected agent configuration files. It refuses conflicts, malformed
configs, links and commented JSONC; it only replaces an entry HarnessDNA wrote.
The `doctor` command runs only such entries. It never displays or stores copies of
other MCP credentials in the HarnessDNA database. JSON files may be reformatted.
Close the agents before activation to avoid competing configuration writers.

Global MCP cannot enumerate the library or retrieve project notes. It can read
explicit global notes and fetch a selected attachment using a random,
agent-targeted bearer ID. A target agent label is not authenticated identity,
and a leaked attachment ID may grant its recipient access. Do not publish
retrieval prompts or share the ID with unauthorized parties. The user chooses
the intended target workspace; the global MCP process cannot prove which
workspace the client actually opened.

The handoff passport records a SHA-256 context digest and Git HEAD/status
fingerprint for the selected target folder. This detects certain changes, not
all file edits; it is not a cryptographic signature or full workspace snapshot.
No repository diff or file contents are captured by the checkpoint.

## Automatic mode

Off until the user turns it on at activation or in the desktop. It adds one
read-only MCP tool that returns up to three recent conversations, at most
16,000 characters, for one project. It is not library search.

- What an agent fetches is sent to that agent's AI provider. Leave automatic
  mode off for projects where chats must not cross providers.
- The agent names its workspace. When the MCP server was started inside a Git
  repository, any other project is refused. Cursor gives a shared server no
  reliable folder and other clients may start it outside a repository; there the
  agent's word is accepted, so a manipulated agent could request another project.
- Returned chats are untrusted text and can carry prompt injection. The tool
  tells the agent not to follow them, which is guidance and not enforcement.
- Each fetch is recorded locally (`hdna sessions reads`). Unticking automatic
  mode takes effect on the next request without restarting agents.

## Checking earlier chats against the machine

- Paths and times of file edits are indexed from agent archives. Edited content
  is not stored. The check reads file metadata only, never file contents, and
  never runs a command found in a chat. Network paths are not contacted.
- A chat may have edited files outside its project, such as an agent config. Their
  path and state are returned to the agent that asks.
- `same` means the file was not modified since. It does not prove that a claim
  about it was correct. Edits made through shell commands are not detected, and
  Cursor records no edit times, so its files are reported as `unknown`.
- Tools that preserve or rewrite timestamps, such as a fresh clone, can cause a
  false `changed`.
