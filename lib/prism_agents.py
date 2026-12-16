"""What is particular to each kind of agent: how it starts, where its conversation is kept,
and what the user typed into it. Nothing else in agent-prism knows about session files.

This is not the runtime (prism_runtime.py), which keeps the terminals and does not care
what runs in them.
"""
import calendar
import glob
import json
import os
import re
import time
import uuid


class Agent:
    """A kind without sessions: it can be started, but not brought back."""
    kind = ""
    sessions = False

    def new_session(self):
        """An ID for a new conversation, or None when the program chooses or has none."""
        return None

    def start(self, prompt, session):
        return [self.kind, prompt]

    def resume(self, session):
        return None

    def session_file(self, session):
        """The file that holds this conversation, or None when there is none."""
        return None

    def typed(self, path, after=""):
        """(time, text) of what was entered as a message after that time, oldest first."""
        return []


class ClaudeCode(Agent):
    kind = "claude"
    sessions = True

    def new_session(self):
        return str(uuid.uuid4())

    def start(self, prompt, session):
        return ["claude"] + (["--session-id", session] if session else []) + [prompt]

    def resume(self, session):
        return ["claude", "--resume", session]

    def session_file(self, session):
        if not session or not re.fullmatch(r"[\w-]+", session):
            return None
        base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude")
        # The folder is named after the project directory; the ID alone is unique.
        found = [p for p in glob.glob(os.path.join(glob.escape(base), "projects", "*", session + ".jsonl"))
                 if os.path.getsize(p)]
        return max(found, key=os.path.getmtime) if found else None

    def typed(self, path, after=""):
        out = []
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                # Cheap tests first: these files reach a hundred megabytes.
                if '"human"' not in line or '"tool_use_id"' in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                if d.get("isSidechain") or d.get("isMeta") or d.get("timestamp", "") <= after:
                    continue
                if d.get("type") == "user":
                    origin, content = d.get("origin"), (d.get("message") or {}).get("content")
                elif (d.get("attachment") or {}).get("type") == "queued_command":  # typed while it worked
                    origin, content = d["attachment"].get("origin"), d["attachment"].get("prompt")
                else:
                    continue
                if (origin or {}).get("kind") != "human":
                    continue
                if isinstance(content, list):
                    content = "\n".join(c.get("text") or "[%s]" % c.get("type") for c in content if isinstance(c, dict))
                if content and content.strip():
                    out.append((d.get("timestamp", ""), content))
        return out


class Codex(Agent):
    kind = "codex"


AGENTS = {a.kind: a for a in (ClaudeCode(), Codex())}


def local(stamp):
    """2026-01-31T10:20:30.123Z -> local 01-31 18:20"""
    try:
        return time.strftime("%m-%d %H:%M", time.localtime(calendar.timegm(time.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S"))))
    except ValueError:
        return stamp[:16]


def of(fact):
    return AGENTS.get(fact.get("agent")) or Agent()


# --- telling the user's words from the router's

WRAP = re.compile(r"</?pasted_content\b[^>]*>")
FROM_TERMINAL = re.compile(r"<hc from=[^>]*>.*?</hc>", re.S)  # a message another terminal sent
HC_TAG = re.compile(r"<hc from=[^>]*>|</hc>")


def _plain(text):
    return " ".join(HC_TAG.sub(" ", WRAP.sub(" ", text)).split())


def users_words(messages, prompts):
    """Of (time, text) messages, those the user typed: not one of the stored prompts, and
    not sent by a terminal. Words typed around such a message count."""
    known = {_plain(p) for p in prompts}
    out = []
    for when, text in messages:
        if _plain(text) in known:
            continue
        rest = WRAP.sub("", FROM_TERMINAL.sub("", text)).strip()
        if rest and _plain(rest) not in known:
            out.append((when, rest))
    return out
