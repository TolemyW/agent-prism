"""What bin/status.sh prints: one line per terminal the router started, read from the runtime,
and under it what needs attention according to the records."""
import sys

import prism_agents
import prism_config
import prism_facts
import prism_runtime
from prism_runtime import Problem

SHOWN = 3


def words(records, fact, session=None):
    """(time, text) of what the user typed into this agent's terminal and nobody noted yet.
    None when that cannot be told."""
    agent = prism_agents.of(fact)
    path = agent.session_file(session or fact["session"])
    if not path:
        return None
    return prism_agents.users_words(agent.typed(path, fact["heard_until"] or ""),
                                    prism_facts.prompts(records, fact["name"]))


def short(text, width=110):
    text = " ".join(text.split())
    return text if len(text) <= width else text[:width - 1] + "…"


def under(records, fact, session):
    said = words(records, fact, session)
    if said:
        print("    the user told it directly, %d not noted yet (bin/task.py said %s):" % (len(said), fact["name"]))
        for when, text in said[-SHOWN:]:
            print("      %s  %s" % (prism_agents.local(when), short(text)))
    if fact["waiting"]:
        print("    waiting for: " + short(fact["waiting"]))
    if fact["archived"]:
        print("    archived %s, but it has a terminal" % fact["archived"])


def main():
    rows = prism_runtime.load().need("status.sh").find({"router": "1"})
    records = prism_config.records()
    facts, problems = prism_facts.read_all(records) if records else ([], [])
    facts = {f["name"]: f for f in facts}
    if not rows:
        print("no router terminals")
    w = [max([14, *(len(x) for x in column)]) for column in (
        [t["labels"].get("thread", "-") for t in rows] + [f["thread"] for f in facts.values() if not f["archived"]],
        [t["name"] or "-" for t in rows] + [n for n, f in facts.items() if not f["archived"]])]
    seen = set()
    for t in rows:
        name = t["labels"].get("task") or t["name"]
        seen.add(name)
        print("%-*s %-*s %-6s %-8s %-7s %s" % (
            w[0], t["labels"].get("thread", "-"), w[1], t["name"] or "-", t["address"],
            t["state"] or ("live" if t["live"] else "ended"), "turn %s" % t["turn"], (t["msg"] or "")[:70]))
        if name in facts:
            under(records, facts[name], t["session"])
        elif facts:
            print("    no task record")
    for f in facts.values():
        if f["name"] not in seen and not f["archived"] and f["status"] in ("running", "waiting-user"):
            print("%-*s %-*s %-6s %s, but it has no terminal (bin/resume.py %s brings it back)"
                  % (w[0], f["thread"], w[1], f["name"], "-", f["status"], f["name"]))
    for p in problems:
        print("broken record: " + p)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Problem as e:
        sys.exit("status: %s" % e)
