# Runtimes

A runtime is the program that keeps the agents' terminals alive. agent-prism does not manage terminals itself: starting programs, reading screens and sending messages are the runtime's job. One is supported today:

| `AGENT_PRISM_RUNTIME` | What it is |
|---|---|
| `herdr-core` (default) | [Herdr Core](https://herdr.dev/core/), the `hc` command; tested with 0.1.23 |

With any other value, every tool reports `unknown runtime` and stops before changing anything.

The names are easy to mix up. `herdr` is a different program, a [terminal multiplexer](https://herdr.dev/tui/). It is not supported; the last section looks at what it would take.

## The interface

The tools in `bin/` reach terminals only through `lib/prism_runtime.py`. The commands and field names of `hc` appear only in its `HerdrCore` class.

| Operation | Used by | With `hc` | Would others have it? |
|---|---|---|---|
| `launch`: name, directory, labels, environment, parent; keeps running when the parent ends | dispatch, resume | `hc run --bg --json --outlive-parent`; it has no option for the environment, so `env K=V` goes in front | Starting and naming, yes; labels and parents, not always |
| `find`: by labels, with ended terminals on request | status, task, resume, screen-stop | `hc ls [--all] --label`, then `hc get` for each | Listing, yes; remembering ended terminals is particular to Herdr Core |
| `get`: state, labels, directory, parent, why it ended, session ID | dispatch, send, resume, compact | `hc get` | Whether it exists, yes; the agent's state needs a runtime that knows agents |
| `read`: the text on the screen | compact | `hc read` | Yes |
| `send`: paste and submit | send | `hc send`, which waits for a person's unfinished draft | Yes, except for waiting on a draft |
| `keys`: press keys | compact | `hc keys` | Yes |
| `wait`: until the agent stops working | compact | `hc wait --timeout` | Needs a runtime that knows agents |
| `set_label`: an empty value removes it | screen-stop | `hc label` | Not always |
| `kill`, `remove`: end it, forget it | task archive, resume | `hc kill`, `hc rm` | Ending, yes; there are two steps because Herdr Core remembers ended terminals |
| `check`: a read-only self-test | doctor | `hc --version`, then whether its socket answers | Each runtime has its own |
| `self_address`: the terminal this runs in | resume, doctor | `HC_TERMINAL_ID` | Yes, under another name |

Three more needs are properties rather than operations (`FEATURES`):

| Property | Needed by | Meaning |
|---|---|---|
| `parent` | resume | A terminal's parent can be chosen when it is launched |
| `session` | resume | The current Claude Code session ID is known. `hc` keeps it in the label `claude.session`. The records have it too, but `/clear` starts a new one |
| `herdr-app` | the board | The terminals can be shown in the Herdr app |

**Completion notes are not an operation.** When an agent finishes a turn, gets stuck or exits, Herdr Core types an `<hc …>` line into the parent's terminal, and that is what wakes the router. No tool calls it, so it is not in the interface. With a runtime that lacks it, the router would have to wait for its agents itself.

**The kind of agent is not the runtime's business.** How Claude Code starts and resumes, where its session files are and what they contain is in `lib/prism_agents.py` only.

## When something is missing

`TOOL_NEEDS` lists what each tool uses. A tool checks this first, and stops before it writes a record or sends anything:

```
agent-prism: the runtime X does not support compact.py; missing: keys, wait (see docs/runtimes.md)
```

`bin/doctor.py` lists all the tools the current runtime cannot serve.

## The board is separate

The board is a mod of the Herdr app. The app provides its panes, focus and floating terminals, and can show only Herdr Core's terminals. An interface in between would not make it work with another runtime, so `board/` uses `hc` directly. `install.sh --board`, `board/install.sh` and `board/open.sh` stop with a message when the runtime lacks `herdr-app`.

## Adding a runtime

1. Write a subclass of `Runtime` in `lib/prism_runtime.py` with the operations it can do. Leave out the others; the tools report them as unsupported.
2. Operations that change something must only note down their command inside `would_run()`, as `HerdrCore._change` does. `--dry-run` depends on it.
3. Add it to `RUNTIMES`, and to the table at the top of this page.
4. Test it with a stand-in command, as `tests/fake-hc` does for `hc`.

## Assessment: the `herdr` multiplexer (not implemented)

**It could be supported: the basic operations are there. Two things are missing: the completion notes that wake the router, and the board.** It is not planned unless someone needs it.

This is based only on the public documentation of 0.9.5, read on 2026-12-16 (CLI reference, Agent automation, Session state and Socket API, as listed in [llms.txt](https://herdr.dev/llms.txt)). Nothing was installed or run.

| Need | What `herdr` has | Verdict |
|---|---|---|
| Launch | `workspace create` or `tab create` (`--cwd`, `--env`), then `agent start <name> --kind claude --pane <id> -- <args>` | Yes, in two steps; returns once the agent is ready, 30 seconds at most by default |
| Name | `[a-z][a-z0-9_-]{0,31}`, unique among live agents | Yes; it cannot start with a digit, and is gone once the agent exits |
| Labels | `pane report-metadata --token K=V`, returned by `pane get` and `pane list`; values up to 80 characters | Yes, but agent-prism would have to filter by itself. Whether they survive a restart: not found |
| State | `idle`, `working`, `blocked`, `done`, `unknown` | Yes; the documentation warns that a new kind of dialog may be taken for `idle` |
| Read, send, keys, wait | `agent read`, `agent prompt` (refused when `blocked`), `agent send-keys`, `agent wait` | Yes; waiting for a person's draft: not found |
| End | `pane close` | Yes |
| Ended terminals, and why they ended | Not found | Missing; the records say what to bring back, but not that a terminal was ended on purpose |
| Coming back after a restart | With its Claude Code integration, it runs `claude --resume` by itself | Yes, built in; `resume.py` is not needed |
| Parents | Not found | Missing |
| Session ID | `agent_session` in `pane get`, with the integration installed | Yes |
| Completion notes in the parent's terminal | Not found; there are event subscriptions (`events.subscribe`) and desktop notifications | Missing; needs a listener that keeps running |
| The board | Its terminals are not the Herdr app's | No |

Rough size: 150 lines for the subclass and 150 for a stand-in and tests, which would cover dispatch, follow-ups, status and compact. The listener is about 100 more. `resume.py` would report that it is not supported.
