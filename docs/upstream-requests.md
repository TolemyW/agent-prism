# What agent-prism works around

agent-prism starts agents, keeps records and shows a board. The points below belong in the tools it builds on, [bash-screen](https://github.com/TolemyW/bash-screen) and [Herdr Core](https://herdr.dev/core/). Each lists how agent-prism copes today and what would make the workaround unnecessary. They come from using both tools and reading bash-screen's reference and Herdr app mod.

## bash-screen

| # | Wanted | Today, and the workaround | What would help |
|---|---|---|---|
| 1 | **Change the resolution of a running session** | `geometry` is fixed when the session starts (1280×800 by default). Changing it means stopping the session, which closes its programs. `bash-screen res` only changes the preview image. | `bash-screen geometry <w>x<h>` for a running virtual screen where the X server supports RandR, and a clear error where it does not. |
| 2 | **Let another mod host its pane in place** | To switch one spot between an agent's terminal and a screen, the board splits off a `bash-screen` pane, recognises it by its name (`Screen …`), closes it when switching away, and moves the border back. | Either a property that follows shared state (`props.followShared = "<key>"`, holding `{host, session}`), so the pane changes session without being rebuilt, or a command `bash-screen.show {host, session}`. Also an owner mark such as `props.owner`, so a mod need not guess from names which panes are its own. |
| 3 | **Show agents by name in the action log** | Callers are named by `BASH_SCREEN_AGENT`, or else by program and process ID (`claude-4242`). `dispatch.sh` and `resume.py` set it to the task's name, and the board translates process IDs it knows. Agents started by hand still show up as `claude-<pid>`. | Inside Herdr, without `BASH_SCREEN_AGENT`, use the name of the calling terminal (`HC_TERMINAL_ID`). |
| 4 | **Ask which session a terminal used last** | The board needs to know which screen an agent drives, so the router labels the terminal `screen=<host>/<session>` by hand. bash-screen already remembers this per terminal (its `follow` key). | A read-only command or a field in `board --json` with the latest host and session of each caller, or the `screen=` label set by bash-screen itself. |
| 5 | **A stable `board --json`** | `board-data.py` relies on its fields (caller, latest action, time) and on the process ID inside the caller's name. They are not documented, so a change would break the board silently. | The fields in the reference, and the process ID as a field of its own. |
| 6 | **Make take-over visible** | Other mods cannot tell that someone pressed Take over. When the board switches the pane away, the take-over and its VNC tunnel simply end. | Who has taken over which session, and whether a tunnel is open, in shared state or `board --json`, so that a mod can ask first. |
| 7 | **Looking should not start a session** | Every command except `stop`, `status` and `frame` on a stopped session calls `ensure_session()`, and the pane runs `look --viewer` every 1.5 s. While the pane is open, a `stop` is therefore undone within seconds, and the session keeps running unused. `bin/screen-stop.py` removes the label, waits until the board has dropped the pane, stops the session and checks again. | On a stopped session, `look --viewer` and the read-only `observe`, `windows`, `text` and `tabs` return `{"running": false}`, as `frame` does. The pane shows that the session is stopped, and stops polling until it is started again. |

## Herdr Core (`hc`)

| # | Wanted | Today, and the workaround |
|---|---|---|
| 1 | Labels in `hc ls --all --json` | They are not included, so each terminal needs its own `hc get`. |
| 2 | Slash commands for agents | `hc send` pastes, and a pasted slash command is an ordinary message. `compact.py` types it with `hc keys`, and cannot see whether the input box holds a person's draft. Something like `hc send --typed` would solve both. |
| 3 | Move a terminal to another parent | `resume.py` has to end the agent and start it again with `claude --resume`. With `hc reparent <t> <parent>`, it could keep running. |
| 4 | Context use in the agent's state | `ctx:NN%` has to be read off the status line at the bottom of the screen, by both the board and `compact.py`. |
