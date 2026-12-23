# HarnessDNA

**One Intelligence. Every Agent.**

Your AI coding agent stopped in the middle of your work? HarnessDNA moves that
work to another agent, so you do not explain everything again. It works between
Claude Code, Codex, Cursor and OpenCode, and runs on your own computer. No
account or API key is needed.

[Install](#install) · [Continue in another agent](#continue-in-another-agent) · [Connect permanently](#connect-permanently-optional) · [Update or remove](#update-or-remove) · [Problems](#problems) · [Security](SECURITY.md)

## Install

### Windows

1. Open PowerShell or Git Bash and check Python:

   ```bash
   py -3 --version
   ```

   You need 3.11 or newer. If it is missing or older, install it from
   [python.org](https://www.python.org/downloads/) and open a new terminal.

2. Install HarnessDNA:

   ```bash
   py -3 -m pip install https://github.com/rajinikanthvadla-ai/HarnessDNA/archive/refs/heads/main.zip
   ```

3. Check it:

   ```bash
   py -3 -m harnessdna --version
   ```

   A version number means it is ready.

### Mac and Linux

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), a small
   tool that also brings a suitable Python. Open a new terminal after it.

2. Install HarnessDNA:

   ```bash
   uv tool install https://github.com/rajinikanthvadla-ai/HarnessDNA/archive/refs/heads/main.zip
   ```

3. Check it:

   ```bash
   hdna --version
   ```

   If the command is not found, run `uv tool update-shell` and open a new terminal.

## Continue in another agent

Use this when an agent hit its usage limit, crashed or got stuck. It works even if
you install HarnessDNA after the agent stopped.

1. Go to the project folder you were working in:

   ```bash
   cd "C:/path/to/your-project"
   ```

2. Run the rescue command:

   | Windows | Mac and Linux |
   | --- | --- |
   | `py -3 -m harnessdna rescue` | `harnessdna rescue` |

3. Type `y` to let it read the chats saved on your computer.

4. Type the number of the agent to continue in, and press Enter.

That agent starts and continues from your last chat in the project. It is told to
check the old claims against your current files before it changes anything.

- **Claude Code, Codex and OpenCode** start in the same terminal.
- **Cursor** opens your project with the prompt filled in, and you confirm it. This
  is not yet tested on a live Cursor app. If the chat box is empty, paste the
  prompt shown in the terminal.
- **Only want the file?** Add `--no-start`. It writes the hand-over and prints the
  prompt to paste.
- **More choices:** `--from claude`, `--to codex`, `--query "login page"`.

> **Privacy:** the hand-over is saved in your project as
> `.harnessdna/rescue/handoff.md`, and Git ignores it. The agent you choose sends it
> to its own AI provider. Known secret patterns are removed, but not every secret
> can be recognised, so review the file first if the chat was sensitive. Delete it
> when you finish.

## Connect permanently (optional)

After this one-time setup you do not need the rescue command. You type a sentence
inside any agent instead.

1. Close your agents and open the HarnessDNA window:

   | Windows | Mac and Linux |
   | --- | --- |
   | `py -3 -m harnessdna desktop` | `harnessdna` |

2. Select **Activate HarnessDNA** and keep **Automatic mode** ticked. Read the
   confirmation, then accept it.

3. Select **Test connections**. Each agent should show `working`.

4. Start your agents again. In any project, type:

   ```text
   continue my previous work
   ```

The agent fetches the recent chats of that project by itself. The window does not
need to stay open. Add a topic, such as "continue the login work", to narrow it down.

To pick exact chats, or bring one from another project, select them in
**All sessions**, create an attachment and paste its prompt.

## Update or remove

| | Windows | Mac and Linux |
| --- | --- | --- |
| Update | `py -3 -m pip install --force-reinstall URL` | `uv tool install --reinstall URL` |
| Remove | `py -3 -m pip uninstall harnessdna` | `uv tool uninstall harnessdna` |

`URL` is the same address you used to install.

If you connected your agents permanently, delete the `harnessdna_global` entry from
each agent's settings when you remove HarnessDNA. Your saved library stays on disk
until you delete its folder:

- Windows: `%LOCALAPPDATA%\HarnessDNA`
- Mac: `~/Library/Application Support/HarnessDNA`
- Linux: `~/.local/share/harnessdna`

## Problems

| What you see | What to do |
| --- | --- |
| `No module named harnessdna` | Run the install command again with `py -3`, so the same Python is used |
| `harnessdna` is not found on Windows | Use `py -3 -m harnessdna` instead |
| `No saved chat was found` | Run the command inside the project folder where you used the agent |
| An agent is missing from the list | Its command is not on PATH. Use `--no-start` and paste the prompt yourself |
| An agent does not show `working` | Close it, activate again, and restart it. Do this after a Python upgrade too |
| The window does not open | Reinstall Python with Tcl/Tk. The rescue command works without the window |

Add `--help` to any command to see its options. More commands are in
[advanced usage](docs/USAGE.md).

## How it works

Earlier chats are checked, not trusted. Each file an old chat edited is marked
`same`, `changed`, `missing` or `unknown` against your disk now, and commits made
since are listed. To see that check yourself: `hdna sessions check --workspace PATH`.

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

| Agent | How its chats are read |
| --- | --- |
| Claude Code | Local archive polling |
| Codex | Local archive polling |
| OpenCode | Opt-in CLI/export polling, all projects on 1.x |
| Cursor | Agent transcript polling (experimental); Markdown export import |

## Project status

**v0.3.0-alpha.2 · Experimental source release.** Capture and retrieval were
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
