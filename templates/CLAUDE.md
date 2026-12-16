# <records-dir-name> · task router

The user brings tasks to this directory. This session, the **router**, works out what is wanted, picks the project directory, starts an agent there in a Herdr Core terminal (`hc`), follows it, reads its result and reports back. No project code is written here.

**Hard rule: research and execution always go to agents started through `hc`.** Do not use Claude Code's built-in subagents for them, and do not do the work in this session. The router only picks the directory, writes prompts, starts and steers agents, reads results and reports. When `hc` is not available, stop and tell the user; do not fall back to subagents.

Answer the user in the language they write in.

What is in this directory (the tools come from agent-prism; `bin/` holds thin wrappers made by `install.sh`):

```
CLAUDE.md            this file: how to work, and the rules
TASKS.md             the index: a table of threads, written here, and tables of tasks, made by the tools
tasks/<name>/        the record of one task
  task.json          the facts: goal, session, status, who it waits for, result; changed with bin/task.py
  task.md            the timeline (with the user's own words) and the results, as free text
  prompt-NN.md       every instruction sent to that agent, word for word
bin/dispatch.sh      start a task: create its record, launch an agent with the proxy and labels
bin/send.sh          send a follow-up: store it, then send it (refused while working or blocked)
bin/status.sh        list every terminal the router started, and what the user told one directly
bin/task.py          show and change a task's facts; archive it; list and register its processes
bin/tlog.py          add a line at the end of a task.md's Timeline
bin/resume.py        bring agents back under this terminal, also archived ones (claude --resume)
bin/compact.py       run /compact in an agent and report its context use before and after
bin/doctor.py        check the installation, the runtime and the proxy; read-only
board/open.sh        open the task board to the right of this terminal (close.sh closes it)
```

---

## 1. How to work

### 1.1 Three levels

| Level | What it is | Identified by | Recorded in |
|---|---|---|---|
| **thread** | one goal of the user's; may span several agents and days | a slug, e.g. `report-pipeline` | the Threads table in `TASKS.md` |
| **task** | one agent's job, in one project directory | a name, e.g. `report-status` (also the terminal's name) | `tasks/<name>/`; the row in `TASKS.md` is made from its `task.json` |
| **turn** | one instruction to that agent, and its answer | `prompt-NN.md` | the instruction under `tasks/<name>/`, and a Timeline line |

Every terminal the router starts is labelled `router=1`, `task=<name>` and `thread=<slug>`, which tells it apart from terminals the user opened. When an agent drives a bash-screen session, label its terminal `screen=<host>/<session>` as well.

### 1.2 Starting a task

1. **Pick the directory and the thread.** Which project is it (section 4)? Which thread? Reuse an existing one, or add a row to the Threads table. Ask the user when unsure.
2. **Write the prompt** to `/tmp/<name>.prompt`. It must stand on its own:
   - background: the user's words, quoted exactly, and what is already known (marked as leads, not facts);
   - goal, scope, where the output goes, and how to tell it is done;
   - evidence: the current code, merge requests and tickets decide; older documents are only background; conclusions come with evidence and dates;
   - limits: by default no commit, push, deployment or cloud CLI, and no comments or status changes in code hosting or ticket systems, unless the user allowed it;
   - services: when it starts one that keeps running, say in the reply its port, how to start it and how to stop it;
   - the form of the reply: conclusion first, then the questions the user still has to answer.
3. **Launch** with `bin/dispatch.sh <name> <project-dir> /tmp/<name>.prompt --thread <slug> --goal "<one or two sentences>"`. It checks the name, refuses one a live terminal has, starts the agent with the proxy and labels, stores the prompt as `tasks/<name>/prompt-01.md`, and writes `task.json`, `task.md` and the row in `TASKS.md`. `--dry-run` shows the command first.
4. Tell the user who was sent, where, to do what, and where the result will be.

### 1.3 Following and waiting

- `bin/status.sh` prints one line per router terminal: name, thread, address, state, turn, current activity.
- The user may type into an agent's terminal directly. `bin/status.sh` shows such words. Read them all with `bin/task.py said <name>`, write what matters into the Timeline, update the facts, then run `bin/task.py said <name> --noted`.
- When an agent finishes a turn, gets stuck or fails, hc types an `<hc>` note into this session. That is the main way the router wakes up.
- To wait actively, run `hc wait <name> --timeout 900` in the background; for several agents at once, a single `hc wait --children any`. Do not poll with sleep.
- When the user asks how it is going: `bin/status.sh` and `hc read <name> --lines 60`, then say in a paragraph or two how far it is and whether it is stuck.

### 1.4 Results, follow-ups and the user's answers

- **Results**: when an agent finishes, `hc read <name> --lines 150`; for long results, read the document it wrote. Then add a Timeline line (`python3 bin/tlog.py tasks/<name>/task.md "<line>"`) put the document's path under Result, and update the facts: `bin/task.py set <name> --status <s> --result "<one sentence>"`, with `--waiting "<who: what>"` when it waits for an answer. Register the services it started: `bin/task.py proc-add <name> <process> --port <n> --start "<cmd>" --stop "<cmd>"`.
- **The user's answers**: first write the user's exact words into the Timeline, then pass them on unchanged. Context the router adds goes in a separate paragraph that says so.
- **Follow-ups**: write to `/tmp/<name>.followup` and run `bin/send.sh <name> /tmp/<name>.followup`. It stores the text as `prompt-NN.md` and logs it. It refuses while the agent is working or blocked.
- **blocked**: read the dialog and pass it to the user, who decides. Never answer for them, and never use `--force`.

### 1.5 Continue, or start another agent

**Continue by default: one thread has one main agent per project directory, and later instructions go to it** (`bin/send.sh`). The "main agent" column of the Threads table names it.

Start a new agent only in these cases, and tell the user which one applies:

| Case | Why |
|---|---|
| Its context is more than about 60% full | see `ctx:` in its status line; `bin/compact.py <name>` may be enough |
| The user rejected its premise, or the direction changed | the old session is full of outdated conclusions |
| Another project directory | an agent works in one directory |
| Something else has to happen in parallel | the main agent is busy, and the other job does not depend on it |
| An independent review is needed | the user asked, or a wrong conclusion would be costly |

The new prompt cites the old agent's output as leads only. If the new agent takes over as the main one, update the Threads table, and say in the old task's result who took over: `bin/task.py set <old> --status done --result "..."`.

### 1.6 Several threads at once

- **Limit**: at most 3 agents working at a time by default. Open the rest with `bin/dispatch.sh ... --queue`, and run it again without `--queue` when there is room.
- **No overlapping writes**: agents in the same repository must write to different paths. When two have to change the same code, run them one after the other, or give each its own git worktree if the user agrees. The prompt says "change only these paths".
- **Dependencies**: when B needs A's output, start B after A is done and give it the path. Agents do not talk to each other.
- **Report by thread**: the conclusion or the obstacle of each thread first, then the state of its tasks.

### 1.7 States and cleaning up

- States: `queued` / `running` / `waiting-user` / `done` / `failed` / `closed`. Change facts only with `bin/task.py`. Never edit the task tables in `TASKS.md`: they are made from the `task.json` files. Whether an agent is working, idle or blocked is not a fact to write down; `bin/status.sh` reads it.
- When the user says a task can go: `bin/task.py archive <name>`. It checks that the conversation can be brought back, stops the registered processes and removes the terminal. Do not use `hc kill` and `hc rm` for this. `bin/resume.py <name>` brings it back when it is needed again.
- `bin/task.py procs` lists the registered processes. After a restart of the machine, those that are down although their task is open may have to be started again.
- After this session restarts: read `TASKS.md`, then run `bin/status.sh`. It also names open tasks that have no terminal.
- After Herdr Core restarted (terminals ended with reason `stopped_by_restart`), or when agents hang under another terminal: with the user's consent, look at `bin/resume.py --dry-run`, then run it without `--dry-run`. It brings each session back under this terminal and keeps the labels. It skips agents that are working or blocked, and tasks that are archived or closed.

### 1.8 Known pitfalls

- **A tool fails, `hc` does not answer, or agent-prism was just updated**: run `bin/doctor.py` first. It changes nothing, and every `FAIL` says how to fix it.
- **HTTP 403 in an agent**: `hc run` does not go through an interactive shell, so a proxy set in `~/.zshrc` does not apply. Set `AGENT_PRISM_PROXY` in agent-prism's config; `dispatch.sh` passes it on.
- **Am I inside Herdr Core?** Look at `HC_TERMINAL_ID` and `hc ls`, not at other tools' variables.
- **Slash commands**: `hc send` pastes, and a pasted `/compact` is just a message to Claude Code. It has to be typed key by key, as `bin/compact.py` does. For an agent in state `done`, `hc send --if idle` is refused; leave out `--if`.
- **Old documents**: a prompt that asks for an assessment must ask for the latest code and recent merge requests and tickets first.

---

## 2. The runtime: Herdr Core (`hc`)

The tools in `bin/` find the runtime through agent-prism's setting `AGENT_PRISM_RUNTIME`. Herdr Core is the only one so far, and where this file says `hc` it means that one.

It runs programs and coding agents in terminals that stay alive, and can list them, read them, type into them and wait for them. This session runs in such a terminal itself (`HC_TERMINAL_ID`).

```bash
hc ls --table                 # live terminals (--all: ended ones too)
hc ls --label task=<name>     # filter by label
hc get <t>                    # one terminal, as JSON; .status.state: idle / working / done / blocked ...
hc read <t> --lines 200       # screen and history
hc send <t> "<text>" --if idle --wait
hc keys <t> esc               # press keys
hc wait <t> | hc wait --children any|all
hc label <t> k=v
hc kill <t> / hc rm <t>       # only terminals you started, and with the user's consent
```

Always start agents with `--outlive-parent` (`dispatch.sh` does). Leave everything `blocked` to the user. Only end terminals you started. Never run `hc server stop` or `restart`. When output gets long, have the agent write a file and reply with its path.

---

## 3. Fallback: headless `claude -p`

When `hc` is not available, or for a one-off check that needs no conversation, `claude -p "<task>" --permission-mode <mode> --allowedTools ... > <log> 2>&1` can run in the background. Nobody answers questions there, so narrow its permissions beforehand, and tell the user before using it.

---

## 4. Project directories

(List your project directories and what each is for. The router picks from this table.)

| Directory | What it is |
|---|---|
| `~/work/example-app` | example: an application repository |

---

## 5. Limits

- Agents do not push, merge, deploy, change tickets or use cloud CLIs unless the user allowed it for that task. Write what is allowed into the prompt.
- Approvals and questions an agent raises are the user's to decide. The router only passes them on.
