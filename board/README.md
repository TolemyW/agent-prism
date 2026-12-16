# Task board

A mod for the [Herdr app](https://herdr.dev) that shows the router's agents beside its terminal. It works only with Herdr Core: with any other `AGENT_PRISM_RUNTIME`, `install.sh` and `open.sh` stop with a message ([why](../docs/runtimes.md#the-board-is-separate)).

It is two panes to the right of the router's terminal:

- **Above, the board** (mod `agent-prism-board`), refreshed every 3 seconds. It has two kinds of rows:
  - an **agent** row for each agent the router started (`hc ls --label router=1`). Tasks listed in `AGENT_PRISM_BOARD_HIDE` and terminals labelled `board=hide` are left out.
  - a **screen** row, indented under an agent that drives a [bash-screen](https://github.com/TolemyW/bash-screen) session (terminal label `screen=<host>/<session>`). When several agents share a screen, it appears under each, marked `shared with <other agent>`.
- **Below, whatever is selected**, always in the same place:
  - for an agent, its terminal as text, watch only (mod `agent-prism-preview`). The title bar has `operate ↗`, which opens the terminal in a floating view, and `its screen →`.
  - for a screen, **bash-screen's own pane** on that session, with Take over / Hand back, 1:2 / 1:1 and VNC.

The selected row has a highlighted background and a bar on its left, in the colour of the tag below: blue for an agent, cyan for a screen.

## Install, open, close

```sh
board/install.sh            # put both mods into ${HERDR_APP_HOME:-~/.config/herdr-app}/mods/
board/open.sh [terminal]    # open the board beside a terminal; default: the one this runs in
board/close.sh              # close the board and the pane under it
board/uninstall.sh          # close the board and remove both mods; bash-screen's mod stays
```

Usually you run `install.sh <records-dir> --board` in the repository's root instead. It installs the mods, and puts `open.sh` and `close.sh` into `<records-dir>/board/`. In the router's Claude Code session, type `! board/open.sh`.

- The app loads the mods at once, without a restart.
- `board-data.py` and `lib/prism_config.py` are copied into the mod, so it does not depend on where this repository is. Install again after changing either of them or anything under `board/`.
- Screen rows need bash-screen's own mod, which bash-screen installs. Without it, nothing shows under them.
- `open.sh` passes `$AGENT_PRISM_RECORDS` to the board as the property `records`. Without that, the board reads agent-prism's config file, because programs the app runs do not always inherit the shell's environment.

## Keys and commands

Click a row to show it below. After a click on the board, these keys work:

| Key | Does |
|---|---|
| ↑ ↓ or k j | move |
| Enter or Space | jump between an agent and the screen it drives |
| o | operate the selected row: an agent opens in the app's floating view, a screen's pane is zoomed |
| r | refresh now; also resumes switching after it was stopped |

The same from the command line:

```sh
herdr-app do agent-prism-board.down       # or up, jump, operate
herdr-app do agent-prism-board.preview    # open the pane below if there is none
herdr-app do agent-prism-board.close      # what close.sh does
```

They only reach a board that is **shown**. When its tab is not in front, the app answers `unknown command` and nothing happens.

**Ending a zoom.** The board is hidden while a screen is zoomed, so the keys no longer reach it. Click `Zoomed` at the top of the window, or run `herdr-app do pane.zoom '{"pane":"<id>"}'` with the pane's ID from the shared state below. Focus then goes back to the pane that had it before the zoom, unless you have moved it since or the board's tab is hidden.

If there is no pane below, the board's title bar shows `Open preview`. Selecting a row opens it too, at most once every 5 seconds.

## What the rows say

An agent row has two lines. The first has its state, thread, name, terminal, turn, time and context use; a name that equals the thread is left out. When the board is narrow, terminal and turn are cut first, then time and context use, then the name, and never the thread. The second says what it is doing now or, when it is not running, its latest result: the result in `TASKS.md`.

| State | When |
|---|---|
| `blocked` | hc says the agent waits for an approval |
| `waiting` | not running, and `TASKS.md` says `waiting-user` |
| `failed` | not running, and `TASKS.md` says `failed` |
| `unread` | not running, and the router has not recorded the outcome yet |
| `running` | hc says it is working |
| `done` | not running, and `TASKS.md` says `done` or `closed` |

The first three need you: they are filled in and come first. Tasks of the same thread stay together, at the place of the one that needs you most.

- The turn is the highest `NN` among `tasks/<name>/prompt-NN.md`. hc's own count starts over when it restarts.
- Context use is the `ctx:NN%` in Claude Code's status line. It turns yellow at 45% and red at 60%.

A screen row has the host and session, who drives it, and the latest action within the last hour. This comes from `bash-screen --host <host> --json board`, a read that runs once per host at each refresh.

## How the pane below is switched

Every 0.15 s the board looks at the selection. Once it has stayed the same for 0.15 s, the board splits the new pane off the one below, waits until the app lists it, closes the old one, and moves the border back. Holding ↓ through several rows therefore switches once.

The app lists a new pane with a delay. An early version did not wait for that and kept splitting, which opened more than a hundred panes in seconds. These rules prevent it:

1. One switch at a time. If the new pane has not appeared after 3 s, the board gives up and does not retry the same selection.
2. At most 8 switches a minute. After that, switching stops with a red message until you press r.
3. If more than one pane of its own appears below, the board closes the extra ones and stops switching.
4. Focus stays where it was. The app focuses a new pane, so the board gives focus back, usually to the router's terminal where you may be typing. If the replaced pane had focus, the new one keeps it. In a hidden tab the board cannot see who had focus, so it does not split there. It only closes a bash-screen pane that is no longer wanted, and opens the preview once the tab is shown.
5. A screen row that is gone is cleared promptly, because an open bash-screen pane starts a stopped session again. The board normally pauses while its window is hidden, but keeps refreshing while a bash-screen pane is below. To stop a session, use `bin/screen-stop.py`.
6. The board only touches its own panes: the mods `agent-prism-board` and `agent-prism-preview`, and `bash-screen` panes whose name starts with `Screen `. Those names are constants at the top of `main.js`.

`tests/board-switch.test.mjs` checks these rules against a simulated app.

The board publishes the panes of its tab in the app's shared state, which is useful when something looks wrong:

```sh
python3 -c 'import json,os; d=json.load(open(os.path.expanduser("~/.config/herdr-app/shared.json"))); print(d.get("agent-prism-board.panes"))'
```

## What it reads and keeps

- From `hc get`, only the current activity, its time, the foreground process ID and the labels `task`, `thread`, `screen` and `board`. Terminal titles and command lines, which may contain passwords, are dropped in `board-data.py` and never reach the mod.
- For the context use, it reads the screen and keeps only the number.
- The agent preview keeps the screen's text in memory. It is not written to a file or a log.
- The shared state holds pane IDs, mod names, focus and, for a bash-screen pane of the board, `<host>/<session>`. It has no pane names or titles. A second key, `agent-prism-board.selected`, holds the selected row.
- The board sends no input to any terminal or session. A bash-screen pane does so only after you press Take over.
