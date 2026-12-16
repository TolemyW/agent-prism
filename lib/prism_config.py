"""Settings. The zsh tools ask this file too (lib/config.zsh), so the rules are here only.

Each value comes from the environment first, then the config file, then a default.
Config file: $AGENT_PRISM_CONFIG, else ${XDG_CONFIG_HOME:-~/.config}/agent-prism/config,
lines of KEY=value (no spaces around =, # starts a comment line).
"""
import os
import shlex
import sys

KEYS = ("AGENT_PRISM_RECORDS", "AGENT_PRISM_RUNTIME", "AGENT_PRISM_PROXY", "AGENT_PRISM_BOARD_HIDE")
DEFAULT_RUNTIME = "herdr-core"


def config_path():
    if os.environ.get("AGENT_PRISM_CONFIG"):
        return os.environ["AGENT_PRISM_CONFIG"]
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "agent-prism", "config")


def file_values():
    values = {}
    try:
        with open(config_path(), encoding="utf-8") as f:
            for line in f:
                key, sep, value = line.partition("=")
                key = key.strip()
                if not sep or not key or key.startswith("#"):
                    continue
                value = value.rstrip("\n")
                try:
                    parts = shlex.split(value)
                    value = parts[0] if len(parts) == 1 else value
                except ValueError:
                    pass
                values[key] = value
    except FileNotFoundError:
        pass
    return values


def value(key, default=""):
    """A setting: the environment (even when empty), else the config file, else default."""
    if key in os.environ:
        return os.environ[key]
    return file_values().get(key, default)


def proxy():
    """Proxy for launched agents; '' means none. An empty AGENT_PRISM_PROXY turns it off."""
    return value("AGENT_PRISM_PROXY")


def records():
    """Records directory, or None when not configured."""
    path = os.environ.get("AGENT_PRISM_RECORDS") or file_values().get("AGENT_PRISM_RECORDS")
    if not path and os.path.isfile("TASKS.md"):
        path = os.getcwd()
    return os.path.realpath(os.path.expanduser(path)) if path else None


def runtime():
    """The runtime's key; an empty value means the default."""
    return (os.environ.get("AGENT_PRISM_RUNTIME") or file_values().get("AGENT_PRISM_RUNTIME")
            or DEFAULT_RUNTIME)


def source(key):
    """Where a setting comes from: `environment`, `config file` or `default`."""
    empty_counts = key == "AGENT_PRISM_PROXY"
    if os.environ.get(key) or (empty_counts and key in os.environ):
        return "environment"
    return "config file" if file_values().get(key) else "default"


if __name__ == "__main__":  # prism_config.py records
    path = records()
    if not path:
        sys.exit("agent-prism: no records directory. Set AGENT_PRISM_RECORDS, add it to %s, "
                 "or run from a directory with TASKS.md." % config_path())
    if not os.path.isdir(path):
        sys.exit("agent-prism: records directory not found: " + path)
    print(path)
