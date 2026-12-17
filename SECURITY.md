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
