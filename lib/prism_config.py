"""Configuration for the Python tools; the same rules as lib/config.zsh.

Each value comes from the environment first, then the config file, then a default.
Config file: $AGENT_PRISM_CONFIG, else ${XDG_CONFIG_HOME:-~/.config}/agent-prism/config,
lines of KEY=value.
"""
import os
import shlex


def config_path():
    if os.environ.get("AGENT_PRISM_CONFIG"):
        return os.environ["AGENT_PRISM_CONFIG"]
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "agent-prism", "config")


def _file_values():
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
    return _file_values().get(key, default)


def proxy():
    """Proxy for launched agents; '' means none. An empty AGENT_PRISM_PROXY turns it off."""
    return value("AGENT_PRISM_PROXY")


def records():
    """Records directory, or None when not configured."""
    path = os.environ.get("AGENT_PRISM_RECORDS") or _file_values().get("AGENT_PRISM_RECORDS")
    if not path and os.path.isfile("TASKS.md"):
        path = os.getcwd()
    return os.path.realpath(os.path.expanduser(path)) if path else None


def launch_env(url, name):
    """The `env ...` prefix for a launched agent: the proxy, and its task name for bash-screen."""
    return ["env"] + (["http_proxy=" + url, "https_proxy=" + url] if url else []) + ["BASH_SCREEN_AGENT=" + name]
