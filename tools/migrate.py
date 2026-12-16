#!/usr/bin/env python3
"""Turn records made before task.json existed into the present form.

usage: tools/migrate.py <records-dir> [--write]

Without --write it only prints what it would do, and what a person should look at.

For each tasks/<name>/task.md it writes task.json from the list at the head of task.md, the Goal
section, the task's row in TASKS.md and, where a terminal still exists, the runtime (read only).
The task table in TASKS.md is replaced by one made from these files.

No text is lost: the head of task.md and the full result cell of the old table go, word for word,
to a section at the end of task.md; the goal moves to task.json. It checks this itself before
the first write. The files as they were are copied to before-migration-<date>/ first.
"""
import argparse
import os
import re
import shlex
import shutil
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "lib"))
import prism_agents  # noqa: E402
import prism_facts  # noqa: E402
import prism_process  # noqa: E402
import prism_runtime  # noqa: E402
from prism_runtime import Problem, tilde  # noqa: E402

TABLES = ("## Tasks", "## 任务")
GOALS = ("## Goal", "## 目标")
# What ends the newest result in a cell that has grown over time.
EARLIER = re.compile(r"Earlier:|(?:^|(?<=[。.；;!！)）】\s]))此前")
WAITS = re.compile(r"等用户[^。；;]*|[Ww]aiting for the user[^.;]*")
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
CLOSING = re.compile(r"归档|关闭|终端已清理|[Aa]rchived|[Cc]losed")  # a result that only says it was put away
SERVICE = re.compile(r"(?:localhost|127\.0\.0\.1):(\d{2,5})")
LONG = 160


def old_rows(text):
    """(text before the table, its rows as name -> cells, the raw table lines, text after it)"""
    lines = text.split("\n")
    start = next((i for i, l in enumerate(lines) if l.strip() in TABLES), None)
    if start is None:
        raise Problem("TASKS.md has no section %s" % " or ".join(TABLES))
    first = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("|")), None)
    if first is None:
        raise Problem("TASKS.md has no table under " + lines[start])
    last = first
    while last < len(lines) and lines[last].startswith("|"):
        last += 1
    rows = {}
    for line in lines[first + 2:last]:
        cells = [c.strip() for c in line.strip()[1:].split("|")]
        if cells and cells[-1] == "" and line.rstrip().endswith("|"):
            cells.pop()
        if len(cells) < 7:
            raise Problem("a row of the task table has fewer than 7 cells: " + line[:80])
        if cells[2] in rows:
            raise Problem("two rows of the task table are named " + cells[2])
        rows[cells[2]] = cells[:6] + ["|".join(line.strip()[1:].split("|")[6:]).strip().rstrip("|").strip()]
    return "\n".join(lines[:first]), rows, lines[first:last], "\n".join(lines[last:])


def parts(text):
    """task.md as (title, head lines, {heading: lines}) in order."""
    title, head, sections, at = None, [], [], None
    for line in text.split("\n"):
        if line.startswith("## "):
            at = []
            sections.append((line.strip(), at))
        elif at is not None:
            at.append(line)
        elif title is None and line.startswith("# "):
            title = line
        else:
            head.append(line)
    return title, head, sections


def field(head, key):
    for line in head:
        m = re.match(r"-\s*%s\s*[:：]\s*(.*)" % key, line)
        if m:
            return m.group(1).strip()
    return ""


def find_session(agent, text, prompts, known):
    """(session, problem): the one the runtime knows, else the ID in task.md whose conversation starts with prompt-01."""
    if known:
        return known, None if agent.session_file(known) else "the file of session %s is gone" % known
    if not agent.sessions:
        return None, None
    found = []
    for session in dict.fromkeys(UUID.findall(text)):
        path = agent.session_file(session)
        if path:
            typed = agent.typed(path)
            first = not typed or not prompts or not prism_agents.users_words(typed[:1], prompts[:1])
            found.append((first, session))
    sure = [s for first, s in found if first]
    if len(sure) == 1:
        return sure[0], None
    if not found:
        return None, "no session with a file is mentioned, so it cannot be brought back"
    return (sure or [s for _, s in found])[-1], "which session is right? mentioned: " + ", ".join(s for _, s in found)


def one(records, name, row, terminal, live_known):
    """(facts, new task.md, things to look at, things that could be better) for one task."""
    look = []
    text = prism_facts.read_text(os.path.join(prism_facts.folder(records, name), "task.md"))
    title, head, sections = parts(text)
    facts = {**prism_facts.EMPTY, "name": name}

    thread = field(head, "thread") or (row[1] if row else "")
    m = prism_facts.NAME.match(thread)
    facts["thread"] = m.group(0) if m else "unknown"
    if not m or (row and row[1] != facts["thread"]):
        look.append("thread: task.md says %r, TASKS.md %r" % (thread, row[1] if row else None))
    project = (field(head, "project") or (row[3] if row else "")).strip("`")
    facts["project"] = project
    if not os.path.isdir(os.path.expanduser(project)):
        look.append("its project directory does not exist: %r" % project)
    kind = re.match(r"\w+", field(head, "agent") or "claude").group(0)
    facts["agent"] = kind
    if kind not in prism_agents.AGENTS:
        look.append("unknown kind of agent: " + kind)
    facts["created"] = field(head, "created")[:16] or (row[0] if row else "")

    said = {re.match(r"[a-z-]*", s).group(0) for s in (field(head, "status"), row[5] if row else "") if s}
    status = re.match(r"[a-z-]*", (row[5] if row else "") or field(head, "status")).group(0)
    if len(said) > 1:
        look.append("status: task.md says %r, TASKS.md %r; taken: %s" % (field(head, "status"), row[5], status))
    if status == "blocked":
        status = "running"  # blocked is read from the runtime now
    if status not in prism_facts.STATES:
        look.append("unknown status %r; taken: running" % status)
        status = "running"
    facts["status"] = status

    full = row[6] if row else ""
    newest = EARLIER.split(full, 1)[0].strip()
    if newest.startswith("- "):
        newest = newest[2:]
    facts["result"] = newest
    if status == "waiting-user":
        m = WAITS.search(newest)
        facts["waiting"] = m.group(0) if m else "the user; what for is not written down"
        look.append("waiting for: %r; say it precisely" % facts["waiting"] if m
                    else "it waits for the user, but the newest result does not say for what")
    elif status == "done" and WAITS.search(newest):
        look.append("status done, but the result says %r" % WAITS.search(newest).group(0))
    optional = []
    if len(newest) > LONG:
        optional.append("the result has %d characters; a sentence is enough" % len(newest))
    if status == "closed" and CLOSING.search(newest[:20]):
        optional.append("the result says that it was closed, not what came of it")

    agent = prism_agents.of(facts)
    facts["session"], problem = find_session(agent, text, prism_facts.prompts(records, name),
                                             terminal and terminal["session"])
    if problem:
        look.append(problem)
    if terminal:
        facts["labels"] = {k: terminal["labels"][k] for k in prism_facts.KEPT_LABELS if terminal["labels"].get(k)}
    elif status == "closed" or live_known:
        facts["archived"] = "before " + prism_facts.now()[:10]
    else:
        look.append("has it a terminal? the runtime could not be asked")

    ports = sorted(set(SERVICE.findall(text)), key=int)
    alive = [p for p in ports if prism_process.alive({"port": p})]
    if ports and (alive or not facts["archived"]):
        look.append("it mentions a service on port %s%s; register it with bin/task.py proc-add if it is the task's"
                    % (", ".join(ports), " (answering now: %s)" % ", ".join(alive) if alive else ""))

    goal = [body for heading, body in sections if heading in GOALS]
    facts["goal"] = "\n".join(goal[0]).strip("\n") if goal else ""
    if not facts["goal"].strip():
        look.append("no goal")
    if len(goal) > 1:
        look.append("more than one Goal section; only the first moved")
    out = [title or "# " + name, "", "Facts: `task.json`, changed with `bin/task.py`.", ""]
    moved = False
    for heading, body in sections:
        if heading in GOALS and not moved:
            moved = True
            continue
        out += [heading] + body
    while out and not out[-1].strip():
        out.pop()
    out += ["", "## Until %s" % prism_facts.now()[:10], "",
            "The head of this file and the result column of TASKS.md as they were before `task.json`, newest result first:", ""]
    out += [l for l in head if l.strip()]
    if full:
        out += ["", full]
    new = "\n".join(out) + "\n"

    kept = new + "\n" + facts["goal"]
    for line in text.split("\n") + [full]:
        if line.strip() and line not in kept and line.strip() not in GOALS:
            raise Problem("%s: this line would be lost, nothing was written: %s" % (name, line[:100]))
    return facts, new, look, optional


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("records", metavar="records-dir")
    ap.add_argument("--write", action="store_true", help="do it; without this, only show it")
    a = ap.parse_args()
    records = os.path.realpath(os.path.expanduser(a.records))
    index = os.path.join(records, "TASKS.md")
    text = prism_facts.read_text(index)
    if not text:
        raise Problem("no TASKS.md in " + tilde(records))
    if prism_facts.split_index(text):
        print("nothing to do: the task table is already made from task.json files")
        return 0
    before, rows, raw, after = old_rows(text)
    try:
        terminals, live_known = prism_runtime.by_task(prism_runtime.load()), True
    except Problem as e:
        print("note: %s\n" % e)
        terminals, live_known = {}, False

    folders = sorted(os.listdir(os.path.join(records, "tasks")))
    names = [n for n in folders if os.path.isfile(os.path.join(records, "tasks", n, "task.md"))]
    results = []
    for name in names:
        if not prism_facts.NAME.fullmatch(name):
            raise Problem("a task folder has an unusable name: " + name)
        results.append(one(records, name, rows.get(name), terminals.get(name), live_known))
    for facts, _, look, optional in results:
        if facts["name"] not in rows:
            look.append("it has no row in TASKS.md")
        print("%-24s %-13s %-9s session %s" % (facts["name"], facts["status"], "archived" if facts["archived"] else "open",
                                               facts["session"] or "unknown"))
        print("    result: " + " ".join(facts["result"].split()))
        for x in look:
            print("    LOOK: " + x)
        for x in optional:
            print("    could be better: " + x)
    lost = sorted(set(rows) - set(names))
    if lost:
        raise Problem("rows of TASKS.md without a tasks/<name>/task.md: %s; their text would be lost" % ", ".join(lost))
    others = [n for n in folders if n not in names and not n.startswith(".")]
    if others:
        print("\nleft alone, no task.md: " + ", ".join("tasks/" + n for n in others))
    print("\n%d tasks; %d points to LOOK at in %d of them, %d results that could be better. Every line of the old files is kept."
          % (len(results), sum(len(r[2]) for r in results), sum(bool(r[2]) for r in results), sum(len(r[3]) for r in results)))
    if not a.write:
        print("Nothing was written; add --write to do it.")
        return 0

    backup = os.path.join(records, "before-migration-" + time.strftime("%Y-%m-%d"))
    if os.path.exists(backup):
        raise Problem(tilde(backup) + " exists already")
    for name in names:
        os.makedirs(os.path.join(backup, "tasks", name))
        shutil.copy2(os.path.join(records, "tasks", name, "task.md"), os.path.join(backup, "tasks", name))
    shutil.copy2(index, backup)
    with prism_facts.locked(records):
        for facts, new, _, _ in results:
            prism_facts.save(records, facts)
            prism_facts.write(os.path.join(prism_facts.folder(records, facts["name"]), "task.md"), new)
        prism_facts.write(index, "%s\n%s\n%s\n%s%s" % (before, prism_facts.BEGIN, prism_facts.END, "" if after.startswith("\n") else "\n", after))
        prism_facts.render(records)
    here = shlex.quote(records)
    print("Written. The files as they were: %s\nTo undo it, losing what was written since: cp -R %s/. %s/ && rm %s/tasks/*/task.json"
          % (tilde(backup), shlex.quote(backup), here, here))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Problem as problem:
        sys.exit("migrate: %s" % problem)
