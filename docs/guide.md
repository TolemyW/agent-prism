# Guide

English | [简体中文](guide.zh-CN.md)

The reference for agent-prism. New here? Start with the [README](../README.md).

## How it works

The tools and your records live apart. This repository holds the tools, and
installing makes a fixed copy of them. The records directory holds what is yours:

```
~/my-router/
  CLAUDE.md              the router's rules; yours to edit
  TASKS.md               the index: threads (yours), and a table of tasks (made by the tools)
  tasks/<name>/
    task.json            the facts: goal, session, status, result ...
    task.md              the timeline and results, as free text
    prompt-01.md ...     every instruction, word for word
  bin/                   thin wrappers that run an installed version of the tools
```

A task's path from start to end:

1. The router writes a prompt and runs `bin/dispatch.sh`. The agent starts in
   its project directory, in a terminal of its own that you can open and take
   over at any time.
2. When the agent finishes a turn, gets stuck or exits, Herdr Core types a note
   into the router's terminal.
3. The router reads the result, records it, and tells you. Your answer goes back
   through `bin/send.sh`. Approvals are always yours to give.

You can have several records directories on one machine.

### One place for each fact

A task's facts are in `tasks/<name>/task.json` and nowhere else. The tools write
it, and you can read it:

| Field | Meaning |
|---|---|
| `name`, `goal`, `thread`, `project`, `created` | What it is for, and where |
| `agent`, `session` | `claude` or `codex`, and the ID of its conversation |
| `status` | `queued`, `running`, `waiting-user`, `done`, `failed` or `closed` |
| `waiting` | Who it waits for, and for what |
| `result` | One sentence |
| `archived` | When its terminal was put away |
| `processes` | Services it started: port or check command, how to start and stop each |
| `labels`, `heard_until` | Terminal labels to restore; up to when the user's direct words are noted |

- The task tables in `TASKS.md` are made from these files, between two marker
  lines. Do not edit them; the rest of `TASKS.md` is yours.
- What is only true now, such as the address or whether the agent is working, is
  read from the runtime and never written down.
- Every change also adds a line to the timeline in `task.md`.

Terminals, sessions and processes can therefore be replaced: the record is enough
to bring a task back.

## Tools

Run them in the records directory.

| Command | What it does |
|---|---|
| `bin/dispatch.sh <name> <project-dir> <prompt-file> --thread <slug> [--goal <text>] [--kind claude\|codex] [--queue] [--dry-run]` | Starts an agent and opens its record; `--queue` only opens the record |
| `bin/send.sh <name> <message-file> [--force-busy]` | Stores and sends a follow-up; refused while the agent is working or blocked. The task is `running` again |
| `bin/status.sh` | Lists the router's agents: state, turn, current activity, what you told them directly, what they wait for |
| `bin/task.py set <name> [--status <s>] [--waiting <who: what>] [--result <text>] [--goal <text>] [--thread <slug>]` | Changes the facts |
| `bin/task.py show <name>` | Shows the facts, and the terminal as it is now |
| `bin/task.py archive <name> [--without-session] [--dry-run]` | Puts a task away: keeps its session ID, stops its processes, removes its terminal |
| `bin/task.py said <name> [--noted]` | Shows what you typed into its terminal; `--noted` marks it as recorded |
| `bin/task.py procs [<name>]`, `proc-add`, `proc-rm` | Lists the registered processes and whether they are alive; registers one; takes one off the list |
| `bin/task.py render` | Makes the task tables in `TASKS.md` again, after a `task.json` was edited by hand |
| `bin/tlog.py <task.md> "<line>"` | Adds a line to a task's timeline |
| `bin/resume.py [--dry-run] [--parent <t>] [name ...]` | Brings agents back under this terminal with `claude --resume`; with a name, archived ones too |
| `bin/compact.py <name> [--dry-run] [--timeout 900]` | Runs `/compact` in an agent; reports its context use before and after |
| `bin/screen-stop.py <host>/<session> [--forget] [--dry-run]` | Stops a [bash-screen](https://github.com/TolemyW/bash-screen) session so that it stays stopped |
| `bin/doctor.py [records-dir]` | Checks the installation; changes nothing |

Each file starts with a full description of what it does and when it refuses.

**task.py archive** first sees that the session file is there. Without it the task
could not be brought back, so nothing is changed, unless you add `--without-session`
(as for a Codex task, whose sessions are not recorded). It then runs the stop command of
each registered process that is alive; if one does not stop, the terminal stays.
The status becomes `closed`, or stays `waiting-user`.

**resume.py** works from the records, so the runtime need not remember the
terminal. Without names it brings back open tasks whose terminal was lost in a
restart or is under another terminal. It skips agents that are working or blocked,
those you ended on purpose, and tasks that are archived or closed; name one to
bring it back anyway. Services are never started: it prints the start commands.

**status.sh** counts as said directly every message in the agent's session that
did not come from `dispatch.sh`, `send.sh` or another terminal. An unsent draft,
a slash command, and an answer picked in a dialog do not count.

**Processes** have to be registered by the router or by you:

```sh
bin/task.py proc-add web-tests dev-server --port 5173 --start 'npm run dev' --stop 'npm run stop'
```

Without a port, give `--check '<command>'`, which succeeds while it is alive. The
commands are stored and shown as they are, so keep passwords out of them.

**compact.py** does not know whether you have an unfinished draft in the agent's
input box. If you do, the typed command is added to it.

**screen-stop.py** exists because a bash-screen pane that is still open starts a
stopped session again within seconds. It makes the board drop the pane first,
then stops the session and checks that it stayed stopped.

## Installing

```
install.sh <records-dir> [--init] [--runtime <key>] [--proxy <url>] [--board] [--back] [--dry-run]
```

The installer first works out every file it will write and where each setting
comes from, prints that, and then writes. `--dry-run` stops after printing.
Wrong options, a missing Herdr app and the like are found before the first
write. `install.sh --help` has the details. In short:

- `bin/` in the records directory gets one wrapper per tool. If it holds a file
  of yours with the same name, the whole `bin/` is copied to `bin.bak-<date>/`
  first. Other files are left alone.
- The config file gets `AGENT_PRISM_RECORDS` if it has none. The runtime and the
  proxy are written only when you pass them.
- `--init` creates what is missing: the directory, `TASKS.md`, `tasks/` and
  `CLAUDE.md`. Existing files are kept.
- `--board` installs the task board in the Herdr app.

It is safe to run again, and only changes what is out of date.

### Versions

The records directory uses a fixed copy of the tools in
`~/.local/share/agent-prism/versions/` (`$XDG_DATA_HOME` is respected), never the
checkout. You can develop in the checkout while the router works.

| | |
|---|---|
| Upgrade | `git pull`, then `install.sh ~/my-router` again |
| Go back to the version before | `install.sh ~/my-router --back`; once more undoes it |
| See what is in use | `bin/doctor.py`: the version, how it compares with the checkout, and the one before |

A version is the last commit of the checkout, so uncommitted changes stay out.
Without Git, as in a downloaded archive, it is the files as they are. If the
checkout is broken, `~/my-router/bin/.version/install.sh ~/my-router --back` works
too. Going back changes neither records nor the board. Old versions are kept;
delete them by hand.

### Records from before `task.json`

Only for a records directory set up by an earlier agent-prism, which kept the
facts in `TASKS.md` and `task.md`: its `tasks/<name>/` folders have no `task.json`.
A new records directory does not need this.

```sh
tools/migrate.py ~/my-router            # shows what it would do, and what to look at
tools/migrate.py ~/my-router --write    # does it
```

Until then, the tools that write records stop and say so. No text is lost: what
does not fit in `task.json` goes word for word to the end of `task.md`, and the old
files are copied to `before-migration-<date>/`.

**If something does not work**, run `bin/doctor.py` (or
`~/src/agent-prism/bin/doctor.py ~/my-router` when the wrappers themselves are
broken). Each line is `ok`, `note` or `FAIL`, with how to fix it. It never prints
the proxy's address. It looks for `claude` on the `PATH` of the current shell;
the agents use that of your login shell.

## Configuration

Each setting is taken from the environment, then the config file, then its
default. The config file is `~/.config/agent-prism/config` (`$XDG_CONFIG_HOME`
is respected), or the one `$AGENT_PRISM_CONFIG` names, with one `KEY=value` per
line. See [templates/config.example](../templates/config.example).

| Key | Meaning | Default |
|---|---|---|
| `AGENT_PRISM_RECORDS` | The records directory. The wrappers always set it to their own | The current directory, if it has a `TASKS.md` |
| `AGENT_PRISM_RUNTIME` | The [runtime](runtimes.md) that keeps the agents' terminals alive | `herdr-core`, the only one so far |
| `AGENT_PRISM_PROXY` | `http_proxy` and `https_proxy` for the agents, which do not read `~/.zshrc`. Empty for none | None |
| `AGENT_PRISM_BOARD_HIDE` | Tasks the board leaves out, separated by commas | None |

## Development

```
bin/         the tools
lib/         what they share: the facts, the runtime interface, the kinds of agent,
             settings, versions and the installer
tools/       migrate.py, for older records
board/       the task board for the Herdr app
templates/   the router's rules, and the layout of the records
docs/        this guide, runtimes.md, upstream-requests.md, todo.md
tests/
```

```sh
tests/run.sh                        # the tools, the installer and the doctor (needs zsh)
node tests/board-switch.test.mjs    # the board's pane switching (needs Node.js)
```

The tests use a stand-in for `hc`, a throwaway home directory and a simulated
Herdr app, so they never touch your terminals or settings.

- [docs/runtimes.md](runtimes.md): the runtime interface, and how to add one
- [docs/upstream-requests.md](upstream-requests.md): limits of Herdr Core and
  bash-screen that agent-prism works around
- [docs/todo.md](todo.md): known gaps

Issues and pull requests are welcome in English or Chinese. Code, comments and
documentation are in English. `README.md` and
this guide have Chinese versions: please update both, or say in the pull request
what still needs translating.
