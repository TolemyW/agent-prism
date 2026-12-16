"""The facts of each task: tasks/<name>/task.json, the only place they are kept.

A fact is written by the tools and readable by a person. The free text stays in task.md
beside it (timeline, result documents). What is true only now - the terminal's address,
working / idle / blocked - is never written here: ask the runtime.

The task tables in TASKS.md are made from these files, between two marker lines. The rest
of TASKS.md belongs to whoever writes it.

  name, goal, thread
  project     the directory the agent works in
  agent       claude or codex
  session     the ID of its conversation, to bring it back; null when unknown
  created
  status      queued, running, waiting-user, done, failed, closed
  waiting     who it waits for and for what; null when it waits for nobody
  result      one sentence
  archived    when its terminal was put away; null while it should have one
  heard_until the user's own words in its terminal are noted up to this moment (UTC)
  labels      terminal labels to restore, such as screen=<host>/<session>
  processes   services it started: name, port or check, start, stop, dir
"""
import contextlib
import fcntl
import json
import os
import re
import time

from prism_runtime import Problem, tilde

STATES = ("queued", "running", "waiting-user", "done", "failed", "closed")
EMPTY = {"name": None, "goal": "", "thread": None, "project": None, "agent": "claude", "session": None,
         "created": None, "status": "queued", "waiting": None, "result": "", "archived": None,
         "heard_until": None, "labels": {}, "processes": []}
KEPT_LABELS = ("screen", "board")
NAME = re.compile(r"[a-z0-9_-]{1,32}")
BEGIN = "<!-- tasks: made from tasks/*/task.json by bin/task.py; do not edit up to the end mark -->"
END = "<!-- end of tasks -->"
HEADINGS = ("## Timeline", "## 时间线")  # the second: records written before the project turned to English


def now():
    return time.strftime("%Y-%m-%d %H:%M")


def folder(records, name):
    return os.path.join(records, "tasks", name)


def write(path, text):
    """Beside it, then renamed: a reader never sees half a file."""
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    if os.path.exists(path):
        os.chmod(tmp, os.stat(path).st_mode & 0o777)
    os.replace(tmp, path)


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


# --- one task

def load(records, name):
    """The facts of one task, or None when it has none."""
    path = os.path.join(folder(records, name), "task.json")
    text = read_text(path)
    if not text:
        return None
    try:
        fact = json.loads(text)
    except ValueError as e:
        raise Problem("%s is not valid JSON: %s" % (tilde(path), e))
    if not isinstance(fact, dict):
        raise Problem("%s does not hold a JSON object" % tilde(path))
    fact = {**EMPTY, **fact}
    wrong = []
    if fact["name"] != name:
        wrong.append("name is not %s" % name)
    if fact["status"] not in STATES:
        wrong.append("status is not one of " + ", ".join(STATES))
    if not isinstance(fact["labels"], dict) or not isinstance(fact["processes"], list):
        wrong.append("labels must be an object and processes a list")
    if not isinstance(fact["project"], str) or not isinstance(fact["thread"], str):
        wrong.append("project and thread must be text")
    if wrong:
        raise Problem("%s: %s" % (tilde(path), "; ".join(wrong)))
    return fact


def names(records):
    try:
        entries = sorted(os.listdir(os.path.join(records, "tasks")))
    except FileNotFoundError:
        return []
    return [n for n in entries if os.path.isfile(os.path.join(folder(records, n), "task.json"))]


def read_all(records):
    """(facts, problems): a broken file costs only its own task."""
    facts, problems = [], []
    for n in names(records):
        try:
            facts.append(load(records, n))
        except Problem as e:
            problems.append(str(e))
    return facts, problems


def save(records, fact):
    ordered = {k: fact.get(k, v) for k, v in EMPTY.items()}
    ordered.update((k, v) for k, v in fact.items() if k not in ordered)  # keys of a later version
    os.makedirs(folder(records, fact["name"]), exist_ok=True)
    write(os.path.join(folder(records, fact["name"]), "task.json"),
          json.dumps(ordered, ensure_ascii=False, indent=2) + "\n")


def get(records, name):
    fact = load(records, name)
    if not fact:
        raise Problem("no task record: %s/task.json" % tilde(folder(records, name)))
    return fact


def prompts(records, name):
    """The instructions sent to it, in order."""
    d = folder(records, name)
    files = sorted(f for f in (os.listdir(d) if os.path.isdir(d) else ()) if re.fullmatch(r"prompt-\d+\.md", f))
    return [read_text(os.path.join(d, f)) for f in files]


# --- the timeline in task.md

def add_line(path, line):
    """Insert a line at the end of the Timeline section, or at the end of the file without one."""
    lines = read_text(path).split("\n")
    try:
        i = next(k for k, x in enumerate(lines) if x.strip() in HEADINGS)
        j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("## ")), len(lines))
        while j > i + 1 and lines[j - 1].strip() == "":
            j -= 1
        lines.insert(j, line)
        if j == len(lines) - 1:
            lines.append("")
    except StopIteration:
        lines.insert(len(lines) - 1 if lines[-1] == "" else len(lines), line)
    write(path, "\n".join(lines))


def log(records, name, text):
    path = os.path.join(folder(records, name), "task.md")
    if not os.path.exists(path):
        write(path, "# %s\n\nFacts: `task.json`, changed with `bin/task.py`.\n\n## Timeline\n\n" % name)
    add_line(path, "- %s %s" % (now(), text))


# --- TASKS.md

def cell(text):
    return " ".join(str(text or "").split()).replace("|", "\\|")


def tables(facts):
    """The text between the markers. The board reads name, status and result by their place."""
    def table(rows):
        out = ["| started | thread | name | project | waiting for | status | result |", "|---|---|---|---|---|---|---|"]
        for f in sorted(rows, key=lambda f: (f["created"] or "", f["name"])):
            out.append("| %s |" % " | ".join((cell(f["created"]), cell(f["thread"]), f["name"], "`%s`" % cell(f["project"]),
                                              cell(f["waiting"]), f["status"], cell(f["result"]))))
        return out
    lines = table([f for f in facts if not f["archived"]])
    away = [f for f in facts if f["archived"]]
    if away:
        lines += ["", "### Archived", "", "Their terminals are put away; `bin/resume.py <name>` brings one back.", ""]
        lines += table(away)
    return "\n".join(lines)


def split_index(text):
    """(before, between, after) the markers, or None without them."""
    a, b = text.find(BEGIN), text.find(END)
    return (text[:a], text[a + len(BEGIN):b], text[b:]) if 0 <= a < b else None


def need(records):
    """Stop a tool that writes facts when these records do not have them yet."""
    if not records:
        raise Problem("no records directory. Set AGENT_PRISM_RECORDS, add it to the config file, "
                      "or run from a directory with TASKS.md.")
    if not os.path.isfile(os.path.join(records, "TASKS.md")):
        raise Problem("no TASKS.md in %s; install.sh <records-dir> --init creates it" % tilde(records))
    if not split_index(read_text(os.path.join(records, "TASKS.md"))):
        tool = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "tools", "migrate.py")
        raise Problem("the task table in %s is not made from task.json files yet; look at: python3 %s %s"
                      % (tilde(os.path.join(records, "TASKS.md")), tilde(tool), tilde(records)))
    return records


def rendered(records):
    """(TASKS.md as it is, as it should be)"""
    text = read_text(os.path.join(records, "TASKS.md"))
    facts, problems = read_all(records)
    if problems:
        raise Problem("TASKS.md is not updated: " + "; ".join(problems))
    before, _, after = split_index(text)
    return text, "%s%s\n%s\n%s" % (before, BEGIN, tables(facts), after)


def render(records):
    old, new = rendered(records)
    if old != new:
        write(os.path.join(records, "TASKS.md"), new)
    return old != new


@contextlib.contextmanager
def locked(records):
    """One writer at a time."""
    with open(os.path.join(records, "tasks", ".lock"), "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def change(records, name, line=None, **fields):
    """Change some facts of a task, note it in the timeline, and bring TASKS.md up to date."""
    with locked(records):
        fact = {**get(records, name), **fields}
        save(records, fact)
        if line:
            log(records, name, line)
        render(records)
    return fact


def sync(records, fact, terminal):
    """Keep what would be lost with the terminal: the current session (/clear starts another) and labels."""
    labels = {k: terminal["labels"][k] for k in KEPT_LABELS if terminal["labels"].get(k)}
    new = {"session": terminal["session"] or fact["session"], "labels": labels if terminal["live"] else
           {**fact["labels"], **labels}}
    changed = {k: v for k, v in new.items() if v != fact[k]}
    if not changed:
        return fact
    line = None
    if changed.get("session") and fact["session"]:
        line = "its session is now %s; before: %s" % (changed["session"], fact["session"])
    return change(records, fact["name"], line, **changed)
