# agent-prism

English | [简体中文](README.zh-CN.md)

Run many coding agents from one conversation. You bring tasks to a single
Claude Code session, the **router**. It starts an agent for each task in the
right project directory, follows it, passes your answers on, and reports back.

agent-prism is the set of tools the router uses:

- **Dispatch**: start a Claude Code or Codex agent in a terminal that stays
  alive, with its instructions stored and its task recorded.
- **Follow up**: send the next instruction, refused while the agent is busy or
  waiting for an approval.
- **Keep track**: plain Markdown records of every task, instruction and result.
- **Recover**: bring the agents back with their conversations after a restart.
- **Watch**: an optional [task board](board/README.md) in the Herdr app.

The terminals are kept alive by a [runtime](docs/runtimes.md). Today that is
[Herdr Core](https://herdr.dev/core/), the `hc` command.

Status: early. It is used daily on macOS; Linux has not been tested.

## Quick start

You need:

- zsh, and Python 3.9 or later (standard library only)
- [Herdr Core](https://herdr.dev/core/) (tested with `hc` 0.1.23)
- [Claude Code](https://code.claude.com/docs), signed in; Codex is optional

```sh
git clone https://github.com/TolemyW/agent-prism.git ~/src/agent-prism
~/src/agent-prism/install.sh ~/my-router --init
```

`~/my-router` is your **records directory**: the router runs there, and your
tasks are recorded there. Any name will do; `--init` creates it. If your agents
reach the network through a proxy, add `--proxy http://<host>:<port>`.

The installer ends with a check. Once nothing says `FAIL`:

```sh
cd ~/my-router       # list your project directories in section 4 of CLAUDE.md
hc run claude        # start the router, in a Herdr Core terminal
```

Then tell the router what you want done. It has to run inside a Herdr Core
terminal, because that is how agents wake it when they finish or get stuck.

## How it works

The tools and your records live apart. This repository holds the tools. The
records directory holds what is yours:

```
~/my-router/
  CLAUDE.md              the router's rules; yours to edit
  TASKS.md               the index: threads, and one row per task
  tasks/<name>/
    task.md              facts, goal, timeline, result
    prompt-01.md ...     every instruction, word for word
  bin/                   thin wrappers that run the tools from this repository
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

## Tools

Run them in the records directory.

| Command | What it does |
|---|---|
| `bin/dispatch.sh <name> <project-dir> <prompt-file> --thread <slug> [--kind claude\|codex] [--dry-run]` | Starts an agent and opens its record |
| `bin/send.sh <name> <message-file> [--force-busy]` | Stores and sends a follow-up; refused while the agent is working or blocked |
| `bin/status.sh` | Lists the router's agents: state, turn, current activity |
| `bin/tlog.py <task.md> "<line>"` | Adds a line to a task's timeline |
| `bin/resume.py [--dry-run] [--parent <t>] [name ...]` | Brings agents back under this terminal with `claude --resume` |
| `bin/compact.py <name> [--dry-run] [--timeout 900]` | Runs `/compact` in an agent; reports its context use before and after |
| `bin/screen-stop.py <host>/<session> [--forget] [--dry-run]` | Stops a [bash-screen](https://github.com/TolemyW/bash-screen) session so that it stays stopped |
| `bin/doctor.py [records-dir]` | Checks the installation; changes nothing |

Each file starts with a full description of what it does and when it refuses.

**resume.py** looks at the newest terminal of each task. One that is idle under
another terminal is ended and started again here; one that ended because Herdr
Core restarted is started first, and its old entry removed afterwards. It skips
agents that are working or blocked, those you ended on purpose, and tasks marked
`closed`.

**compact.py** does not know whether you have an unfinished draft in the agent's
input box. If you do, the typed command is added to it.

**screen-stop.py** exists because a bash-screen pane that is still open starts a
stopped session again within seconds. It makes the board drop the pane first,
then stops the session and checks that it stayed stopped.

## Installing

```
install.sh <records-dir> [--init] [--runtime <key>] [--proxy <url>] [--board] [--dry-run]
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

It is safe to run again, and only changes what is out of date. Run it after
updating agent-prism or moving the checkout.

**If something does not work**, run `bin/doctor.py` (or
`~/src/agent-prism/bin/doctor.py ~/my-router` when the wrappers themselves are
broken). Each line is `ok`, `note` or `FAIL`, with how to fix it. It never prints
the proxy's address. It looks for `claude` on the `PATH` of the current shell;
the agents use that of your login shell.

## Configuration

Each setting is taken from the environment, then the config file, then its
default. The config file is `~/.config/agent-prism/config` (`$XDG_CONFIG_HOME`
is respected), or the one `$AGENT_PRISM_CONFIG` names, with one `KEY=value` per
line. See [templates/config.example](templates/config.example).

| Key | Meaning | Default |
|---|---|---|
| `AGENT_PRISM_RECORDS` | The records directory. The wrappers always set it to their own | The current directory, if it has a `TASKS.md` |
| `AGENT_PRISM_RUNTIME` | The [runtime](docs/runtimes.md) that keeps the agents' terminals alive | `herdr-core`, the only one so far |
| `AGENT_PRISM_PROXY` | `http_proxy` and `https_proxy` for the agents, which do not read `~/.zshrc`. Empty for none | None |
| `AGENT_PRISM_BOARD_HIDE` | Tasks the board leaves out, separated by commas | None |

## Development

```
bin/         the tools
lib/         what they share: the runtime interface, settings, the installer
board/       the task board for the Herdr app
templates/   the router's rules, and the layout of the records
docs/        runtimes.md, upstream-requests.md
tests/
```

```sh
tests/run.sh                        # the tools, the installer and the doctor
node tests/board-switch.test.mjs    # the board's pane switching
```

The tests use a stand-in for `hc`, a throwaway home directory and a simulated
Herdr app, so they never touch your terminals or settings.

- [docs/runtimes.md](docs/runtimes.md): the runtime interface, and how to add one
- [docs/upstream-requests.md](docs/upstream-requests.md): limits of Herdr Core and
  bash-screen that agent-prism works around

Issues and pull requests are welcome in English or Chinese. Code, comments and
documentation are in English. When you change `README.md`, please update
`README.zh-CN.md` too, or say in the pull request that it still needs it.
