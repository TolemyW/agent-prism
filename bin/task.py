#!/usr/bin/env python3
"""Read and change the facts of tasks (tasks/<name>/task.json), and put tasks away.

usage: bin/task.py <command> ...

  show <task>                    its facts, and what the runtime says about its terminal now
  set <task> [--status <s>] [--result <text>] [--waiting <who: what>] [--goal <text>] [--thread <slug>]
                                 status: queued, running, waiting-user, done, failed, closed.
                                 `waiting-user` needs --waiting; another status ends the waiting
  archive <task> [--dry-run]     put it away: see that its session file is there, keep the session
                                 ID, stop its registered processes, end and remove its terminal.
                                 The status becomes `closed`, or stays `waiting-user`
  said <task> [--noted]          what the user typed into its terminal directly; --noted: it is in
                                 the records now, so status.sh stops showing it
  procs [<task>]                 the registered processes and whether they are alive
  proc-add <task> <process> --start <cmd> --stop <cmd> (--port <n> | --check <cmd>) [--dir <dir>]
  proc-rm <task> <process>       take it off the list; it is not stopped
  render                         make the tables in TASKS.md again, after editing a task.json by hand

Every change is noted in the task's timeline and brings TASKS.md up to date.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "lib"))
import prism_agents  # noqa: E402
import prism_config  # noqa: E402
import prism_facts  # noqa: E402
import prism_process  # noqa: E402
import prism_runtime  # noqa: E402
import prism_status  # noqa: E402
from prism_runtime import Problem, tilde  # noqa: E402


def show(a, records):
    f = prism_facts.get(records, a.task)
    for key, value in f.items():
        if key == "processes":
            print("%-12s %d (bin/task.py procs %s)" % (key, len(value), a.task) if value else "%-12s -" % key)
        elif isinstance(value, dict):
            print("%-12s %s" % (key, ", ".join("%s=%s" % kv for kv in value.items()) or "-"))
        else:
            print("%-12s %s" % (key, str(value or "-").replace("\n", "\n" + " " * 13)))
    t = prism_runtime.by_task(prism_runtime.load()).get(a.task)
    print("%-12s %s" % ("terminal", "%s, %s" % (t["address"], t["state"] or "live") if t and t["live"] else "none"))


def set_(a, records):
    f = prism_facts.get(records, a.task)
    new = {k: getattr(a, k) for k in ("status", "result", "waiting", "goal", "thread") if getattr(a, k) is not None}
    if not new:
        raise Problem("nothing to set; see bin/task.py set --help")
    if "thread" in new and not prism_facts.NAME.fullmatch(new["thread"]):
        raise Problem("bad thread (a-z 0-9 _ -, max 32): " + new["thread"])
    if "waiting" in new:
        new["waiting"] = new["waiting"] or None
    elif "status" in new and new["status"] != f["status"]:
        new["waiting"] = None
    status, waiting = new.get("status", f["status"]), new.get("waiting", f["waiting"])
    if status == "waiting-user" and not waiting:
        raise Problem("say what the user has to answer or do: --waiting '<who: what>'")
    new = {k: v for k, v in new.items() if v != f[k]}
    if not new:
        print("no change")
        return
    line = "; ".join("%s: %s" % (k, " ".join(str(v or "-").split())) for k, v in new.items())
    prism_facts.change(records, a.task, line, **new)
    print("%s  %s" % (a.task, line))


def archive(a, records):
    rt = prism_runtime.load().need("task.py archive")
    f = prism_facts.get(records, a.task)
    t = prism_runtime.by_task(rt).get(a.task)
    if t and t["address"] == rt.self_address():
        raise Problem("%s is the terminal this runs in" % a.task)
    if t and t["live"] and t["state"] in ("working", "blocked"):
        raise Problem("%s is %s; wait until it is idle or done" % (a.task, t["state"]))
    if f["archived"] and not t:
        print("already archived: " + f["archived"])
        return
    agent = prism_agents.of(f)
    session = (t and t["session"]) or f["session"]
    path = agent.session_file(session)
    if path:
        print("session    %s, %s" % (session, tilde(path)))
    elif a.without_session:
        session = None
        print("session    none; it cannot be brought back")
    else:
        raise Problem("%s, so it could not be brought back; nothing was changed (--without-session archives it anyway)"
                      % ("no file for session " + session if session else "no known session"))
    running = [p for p in f["processes"] if prism_process.alive(p)]
    for p in f["processes"]:
        print("process    %s, %s: %s" % (p["name"], prism_process.where(p), "stop with `%s`" % p["stop"] if p in running else "not running"))
    print("terminal   %s" % ("%s, %s" % (t["address"], "end and remove" if t["live"] else "remove") if t else "none"))
    said = prism_status.words(records, f, session)
    if said:
        print("note       the user told it %d things directly that are not noted; read them: bin/task.py said %s" % (len(said), a.task))
    if a.dry_run:
        print("nothing was changed (--dry-run)")
        return
    if t:
        f = prism_facts.sync(records, f, t)
    for p in running:  # before the terminal: if one does not stop, the agent is still there to ask
        prism_process.stop(p)
    if t and t["live"]:
        prism_runtime.end(rt, t["address"])
    elif t:
        prism_runtime.forget(rt, t["address"])
    prism_facts.change(records, a.task, "archived%s%s" % (
        "; session " + session if session else ", without a session",
        "; stopped " + ", ".join(p["name"] for p in running) if running else ""),
        session=session, archived=prism_facts.now(), status=f["status"] if f["status"] == "waiting-user" else "closed")
    print("archived; bin/resume.py %s brings it back" % a.task if session else "archived")


def said(a, records):
    f = prism_facts.get(records, a.task)
    t = prism_runtime.by_task(prism_runtime.load()).get(a.task)
    found = prism_status.words(records, f, t and t["session"])
    if found is None:
        raise Problem("no session file is known for %s, so this cannot be told" % a.task)
    if not found:
        print("nothing new")
        return
    for when, text in found:
        print("%s\n  %s\n" % (prism_agents.local(when), text.replace("\n", "\n  ")))
    if a.noted:
        prism_facts.change(records, a.task, heard_until=found[-1][0])
        print("noted up to " + prism_agents.local(found[-1][0]))


def procs(a, records):
    if a.task:
        facts = [prism_facts.get(records, a.task)]
    else:
        facts, problems = prism_facts.read_all(records)
        for p in problems:
            print("broken record: " + p, file=sys.stderr)
    rows = [(f, p) for f in facts for p in f["processes"]]
    if not rows:
        print("no registered processes")
    for f, p in rows:
        up = prism_process.alive(p)
        note = {(True, True): "  (the task is archived)", (False, False): "  (the task is open)"}.get((up, bool(f["archived"])), "")
        print("%-5s %-22s %-14s %s%s" % ("alive" if up else "down", f["name"], p["name"], prism_process.where(p), note))
        print("      dir: %s   start: %s   stop: %s" % (p["dir"], p["start"], p["stop"]))


def proc_add(a, records):
    f = prism_facts.get(records, a.task)
    where = os.path.realpath(os.path.expanduser(a.dir or f["project"]))
    if not os.path.isdir(where):
        raise Problem("no such dir: " + where)
    p = {"name": a.process, "port": a.port, "check": a.check, "start": a.start, "stop": a.stop, "dir": tilde(where)}
    p = {k: v for k, v in p.items() if v is not None}
    prism_facts.change(records, a.task, "process %s: %s" % (a.process, prism_process.where(p)),
                       processes=[q for q in f["processes"] if q["name"] != a.process] + [p])
    print("%s: %s, %s now" % (a.process, prism_process.where(p), "alive" if prism_process.alive(p) else "NOT alive"))


def proc_rm(a, records):
    f = prism_facts.get(records, a.task)
    left = [p for p in f["processes"] if p["name"] != a.process]
    if len(left) == len(f["processes"]):
        raise Problem("%s has no process named %s" % (a.task, a.process))
    prism_facts.change(records, a.task, "process %s taken off the list" % a.process, processes=left)


def render(a, records):
    with prism_facts.locked(records):
        print("TASKS.md updated" if prism_facts.render(records) else "TASKS.md is up to date")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, usage=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="command", required=True, metavar="<command>")

    def command(name, do, task=True):
        p = sub.add_parser(name)
        p.set_defaults(do=do)
        if task:
            p.add_argument("task", nargs="?" if task == "maybe" else None)
        return p
    command("show", show)
    p = command("set", set_)
    p.add_argument("--status", choices=prism_facts.STATES)
    p.add_argument("--result", help="one sentence; what came before stays in the timeline")
    p.add_argument("--waiting", metavar="WHO: WHAT", help="'' for nobody")
    p.add_argument("--goal")
    p.add_argument("--thread")
    p = command("archive", archive)
    p.add_argument("--without-session", action="store_true", help="also when it cannot be brought back later")
    p.add_argument("--dry-run", action="store_true")
    command("said", said).add_argument("--noted", action="store_true")
    command("procs", procs, "maybe")
    p = command("proc-add", proc_add)
    p.add_argument("process")
    p.add_argument("--start", required=True, help="no passwords: it is stored and shown as it is")
    p.add_argument("--stop", required=True, help="stop this one only, not whatever has the port")
    how = p.add_mutually_exclusive_group(required=True)
    how.add_argument("--port", type=int)
    how.add_argument("--check", help="a command that succeeds while it is alive")
    p.add_argument("--dir", help="where the commands run (default: the project directory)")
    command("proc-rm", proc_rm).add_argument("process")
    command("render", render, False)
    a = ap.parse_args()
    a.do(a, prism_facts.need(prism_config.records()))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Problem as problem:
        sys.exit("task: %s" % problem)
