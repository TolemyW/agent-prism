#!/usr/bin/env python3
"""Bring agents back with their conversations, under this terminal.

usage: bin/resume.py [--dry-run] [--parent <t>] [name ...]

It works from the task records (tasks/<name>/task.json), so it does not matter whether the
runtime still remembers the terminal. Without names:

- live, idle or done, but under another terminal: ended and started again under <t>;
- lost because the runtime restarted, or gone from the runtime although the task is
  running or waiting for the user: started under <t>, then the dead terminal is removed;
- left alone: agents that are working or blocked, already under <t>, or <t> itself; tasks
  that are archived or closed; terminals that were ended on purpose.

With names, also those that are archived, closed or were ended on purpose.

The new terminal gets the name, the labels (`task`, `thread`, and `screen` or `board` when it
had them), the proxy from the config and BASH_SCREEN_AGENT, as dispatch.sh gives, and outlives
its parent. A task that was closed becomes `done`. Services that were stopped when the task was
archived are listed with their start command; they are not started.
<t> defaults to the terminal this runs in.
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


def why_not(d, f, parent, asked):
    """Why this task is left alone, or None. d: its newest terminal, f: its facts; d may be None."""
    if d and d["address"] == parent:
        return "this is the parent terminal itself"
    if d and d["live"] and d["state"] in ("working", "blocked"):
        return "state " + d["state"]
    if d and d["live"] and d["parent"] == parent:
        return "already under " + parent
    if not f:
        return "no task record"
    if not asked:
        if f["archived"] or f["status"] == "closed":
            return "archived or closed; name it to bring it back"
        if d and not d["live"] and not d["lost"]:
            return "finished (%s), not by a restart; name it to bring it back" % d["end_reason"]
        if not d and f["status"] not in ("running", "waiting-user"):
            return "no terminal, status %s; name it to bring it back" % f["status"]
    agent = prism_agents.of(f)
    if not agent.sessions:
        return "%s conversations cannot be brought back" % f["agent"]
    session = (d and d["session"]) or f["session"]
    if not session:
        return "no known session"
    if not agent.session_file(session):
        return "the file of session %s is gone" % session
    if not os.path.isdir(os.path.expanduser(f["project"])):
        return "its directory is gone: " + f["project"]
    return None


def plan(rt, parent, asked, facts):
    terminals = prism_runtime.by_task(rt)
    names = asked or sorted(set(terminals) | {n for n, f in facts.items() if not f["archived"]},
                            key=lambda n: (facts.get(n) or {}).get("created") or "")
    steps = []
    for name in dict.fromkeys(names):
        d, f = terminals.get(name), facts.get(name)
        steps.append({"name": name, "old": d, "fact": f, "skip": why_not(d, f, parent, bool(asked)),
                      "session": (d and d["session"]) or (f and f["session"])})
    return steps


def relaunch(rt, step, parent):
    f, d = step["fact"], step["old"]
    labels = {"thread": f["thread"], **f["labels"]}
    if d:
        labels.update({k: d["labels"][k] for k in prism_facts.KEPT_LABELS if d["labels"].get(k)})
    return prism_runtime.launch_agent(rt, f["name"], os.path.realpath(os.path.expanduser(f["project"])),
                                      prism_agents.of(f).resume(step["session"]), labels, parent)["address"]


def resume(rt, step, parent, dry=False):
    """Replace the old terminal, if there is one; returns the new address."""
    d = step["old"]
    if d and d["live"]:  # the name is taken until it is gone
        if dry:
            rt.kill(d["address"])
            rt.remove(d["address"])
        else:
            prism_runtime.end(rt, d["address"])
        return relaunch(rt, step, parent)
    new = relaunch(rt, step, parent)
    if d:
        prism_runtime.forget(rt, d["address"])
    return new


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*", help="task names (default: every open task that needs it)")
    ap.add_argument("--parent", help="new parent terminal (default: the one this runs in)")
    ap.add_argument("--dry-run", action="store_true", help="print the plan and commands, change nothing")
    a = ap.parse_args()
    rt = prism_runtime.load().need("resume.py")
    records = prism_facts.need(prism_config.records())
    parent = a.parent or rt.self_address()
    if not parent:
        sys.exit("resume: no parent terminal; run inside a %s terminal or pass --parent <t>" % rt.title)
    facts, problems = prism_facts.read_all(records)
    for p in problems:
        print("broken record: " + p, file=sys.stderr)
    steps = plan(rt, parent, a.names, {f["name"]: f for f in facts})
    if not steps:
        print("no open tasks and no router terminals")
    failed = len(problems)
    for s in steps:
        d, f = s["old"], s["fact"]
        where = "%s %s" % (d["address"], "live/" + str(d["state"]) if d["live"]
                           else "finished/" + str(d["end_reason"])) if d else "no terminal"
        if s["skip"]:
            print("skip   %-22s %-28s %s" % (s["name"], where, s["skip"]))
            continue
        print("resume %-22s %-28s session %s" % (s["name"], where, s["session"]))
        if a.dry_run:
            for line in rt.would_run(lambda: resume(rt, s, parent, dry=True)):
                print("  " + line)
            continue
        try:
            if d:
                f = s["fact"] = prism_facts.sync(records, f, d)
            address = resume(rt, s, parent)
            prism_facts.change(records, s["name"], "brought back, %s %s" % (rt.short, address), archived=None,
                               session=s["session"], status="done" if f["status"] == "closed" else f["status"])
            print("  -> %s" % address)
        except Exception as e:  # report and go on with the others
            failed += 1
            print("  FAILED: %s" % e, file=sys.stderr)
            print("  by hand: " + rt.would_run(lambda: relaunch(rt, s, parent))[0], file=sys.stderr)
            continue
        for p in f["processes"]:
            if not prism_process.alive(p):
                print("  not running: %s (%s); to start it: cd %s && %s" % (p["name"], prism_process.where(p), p["dir"], p["start"]))
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except prism_runtime.Problem as problem:
        sys.exit("resume: %s" % problem)
