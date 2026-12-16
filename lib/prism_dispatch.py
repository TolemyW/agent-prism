"""What bin/dispatch.sh and bin/send.sh do."""
import argparse
import json
import os
import re
import sys

import prism_agents
import prism_config
import prism_facts
import prism_runtime
from prism_runtime import Problem, tilde


class Refused(Exception):
    def __init__(self, text, code=1):
        super().__init__(text)
        self.code = code


def message(path, what):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        text = ""
    if not text.strip():
        raise Refused("empty or missing %s: %s" % (what, path), 2)
    return text


def keep_prompt(records, name, text):
    folder = prism_facts.folder(records, name)
    os.makedirs(folder, exist_ok=True)
    n = len(prism_facts.prompts(records, name)) + 1
    while os.path.exists(os.path.join(folder, "prompt-%02d.md" % n)):
        n += 1
    with open(os.path.join(folder, "prompt-%02d.md" % n), "w", encoding="utf-8") as f:
        f.write(text)
    return "prompt-%02d.md" % n


def dispatch(args):
    ap = argparse.ArgumentParser(prog="dispatch.sh", description="Start an agent in a terminal of its own and open its task record.")
    ap.add_argument("name", help="a-z 0-9 _ -, at most 32")
    ap.add_argument("project", metavar="project-dir")
    ap.add_argument("prompt", metavar="prompt-file")
    ap.add_argument("--thread", required=True, metavar="SLUG")
    ap.add_argument("--goal", help="one or two sentences: what the user wants, and how to tell it is done")
    ap.add_argument("--kind", choices=sorted(prism_agents.AGENTS), default="claude")
    ap.add_argument("--queue", action="store_true", help="only open the record, as `queued`; run it again without this to start")
    ap.add_argument("--dry-run", action="store_true", help="show the record and the command, change nothing")
    a = ap.parse_args(args)
    for what, text in (("name", a.name), ("--thread", a.thread)):
        if not prism_facts.NAME.fullmatch(text):
            raise Refused("bad %s (a-z 0-9 _ -, max 32): %s" % (what, text), 2)
    if not os.path.isdir(a.project):
        raise Refused("no such dir: " + a.project, 2)
    text = message(a.prompt, "prompt")
    project = os.path.realpath(a.project)
    rt = prism_runtime.load().need("dispatch.sh")
    records = prism_facts.need(prism_config.records())
    there = rt.get(a.name)
    if there and there["live"]:
        raise Refused("a live terminal is already named " + a.name)
    old = prism_facts.load(records, a.name)
    agent = prism_agents.AGENTS[a.kind]

    def launch(session, prompt):
        return prism_runtime.launch_agent(rt, a.name, project, agent.start(prompt, session), {"thread": a.thread})
    if a.dry_run:
        print("record: " + prism_facts.folder(records, a.name))
        shown = "<new session>" if agent.sessions else None
        print("\n".join(rt.would_run(lambda: launch(shown, "<prompt %d bytes>" % len(text.encode())))))
        return 0

    if a.queue:
        with prism_facts.locked(records):
            prism_facts.save(records, {**(old or prism_facts.EMPTY), "name": a.name, "thread": a.thread, "project": tilde(project),
                                       "agent": a.kind, "status": "queued", "goal": a.goal or (old or {}).get("goal", ""),
                                       "created": (old or {}).get("created") or prism_facts.now()})
            prism_facts.log(records, a.name, "queued")
            prism_facts.render(records)
        print("queued: " + a.name)
        return 0

    stored = keep_prompt(records, a.name, text)
    session = agent.new_session()
    started = launch(session, text.rstrip("\n"))
    fact = {**(old or prism_facts.EMPTY), "name": a.name, "thread": a.thread, "project": tilde(project),
            "agent": a.kind, "session": session, "status": "running", "waiting": None, "archived": None}
    fact["created"] = fact["created"] or prism_facts.now()
    fact["goal"] = a.goal or fact["goal"]
    with prism_facts.locked(records):
        prism_facts.save(records, fact)
        prism_facts.log(records, a.name, "started (%s), %s %s%s" % (
            stored, rt.short, started["address"],
            "; a new session, before: %s" % old["session"] if old and old["session"] else ""))
        prism_facts.render(records)
    if not fact["goal"]:
        print("no goal yet: bin/task.py set %s --goal '...'" % a.name, file=sys.stderr)
    print(json.dumps(started, ensure_ascii=False, separators=(",", ":")))
    return 0


def send(args):
    ap = argparse.ArgumentParser(prog="send.sh", description="Send a follow-up to an agent, and keep it in its task record.")
    ap.add_argument("name")
    ap.add_argument("message", metavar="message-file")
    ap.add_argument("--force-busy", action="store_true", help="queue it while the agent is working")
    a = ap.parse_args(args)
    rt = prism_runtime.load().need("send.sh")
    records = prism_facts.need(prism_config.records())
    fact = prism_facts.get(records, a.name)
    text = message(a.message, "message")
    t = rt.get(a.name)
    if not t or not t["live"]:
        raise Refused("no live terminal named %s; bin/resume.py %s brings it back" % (a.name, a.name))
    if t["state"] == "blocked":
        raise Refused("%s is blocked on a dialog: read it and ask the user, do not type into it" % a.name)
    if t["state"] == "working" and not a.force_busy:
        raise Refused("%s is working; wait for it, or pass --force-busy to queue the message" % a.name)
    stored = keep_prompt(records, a.name, text)
    sys.stdout.write(rt.send(a.name, text.rstrip("\n")))
    # It has something to do again, so it no longer waits.
    prism_facts.change(records, a.name, "follow-up sent (%s)" % stored, status="running", waiting=None, archived=None)
    prism_facts.sync(records, prism_facts.get(records, a.name), t)
    return 0


if __name__ == "__main__":
    try:
        sys.exit({"dispatch": dispatch, "send": send}[sys.argv[1]](sys.argv[2:]))
    except Refused as e:
        print(e, file=sys.stderr)
        sys.exit(e.code)
    except Problem as e:
        print("agent-prism: %s" % e, file=sys.stderr)
        sys.exit(3)
