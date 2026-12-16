# Known gaps

Left out on purpose for now. Pull requests are welcome.

- **Answers picked in a dialog** of Claude Code are not counted as said directly by `status.sh`; they are stored differently from messages.
- **Unsent drafts**: `task.py archive` does not see a draft in the agent's input box, so it is lost with the terminal.
- **Codex**: its sessions are not recorded, so a Codex task can only be archived with `--without-session`, and not brought back.
- **Processes** are registered by hand; nothing notices a service that an agent started without saying so. A port tells that something answers, not that it is the same program.
- **Old versions** in `~/.local/share/agent-prism/versions/` are never deleted.
- **The board** shows its own data as before. It does not show processes or what the user said directly.
- **Linux** is untested.
