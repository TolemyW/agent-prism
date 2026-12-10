# Sourced by the zsh tools in bin/. Sets:
#   PRISM_RECORDS  the records directory (TASKS.md, tasks/<name>/)
#   PRISM_PROXY    proxy for launched agents; empty = launch without one
#   PRISM_BIN      this checkout's bin/
# Each value comes from the environment first, then the config file, then a default.
# Config file: $AGENT_PRISM_CONFIG, else ${XDG_CONFIG_HOME:-~/.config}/agent-prism/config,
# lines of KEY=value (no spaces around =, # starts a comment line).

PRISM_BIN=${${(%):-%x}:A:h:h}/bin
PRISM_CONFIG=${AGENT_PRISM_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/agent-prism/config}

typeset -gA _prism_conf
if [[ -r $PRISM_CONFIG ]]; then
  while IFS='=' read -r _k _v || [[ -n $_k ]]; do
    _k=${_k//[[:space:]]/}
    [[ -z $_k || $_k == \#* ]] && continue
    _prism_conf[$_k]=${(Q)_v}
  done < $PRISM_CONFIG
  unset _k _v
fi

# Records: env, then config; else the current directory if it holds a TASKS.md.
PRISM_RECORDS=${AGENT_PRISM_RECORDS:-${_prism_conf[AGENT_PRISM_RECORDS]:-}}
[[ -z $PRISM_RECORDS && -f $PWD/TASKS.md ]] && PRISM_RECORDS=$PWD
PRISM_RECORDS=${PRISM_RECORDS/#\~/$HOME}

# Proxy: an environment value wins even when empty (AGENT_PRISM_PROXY= turns it off).
if (( ${+AGENT_PRISM_PROXY} )); then
  PRISM_PROXY=$AGENT_PRISM_PROXY
else
  PRISM_PROXY=${_prism_conf[AGENT_PRISM_PROXY]:-}
fi

prism_need_records() {
  if [[ -z $PRISM_RECORDS ]]; then
    print -u2 "agent-prism: no records directory. Set AGENT_PRISM_RECORDS, add it to $PRISM_CONFIG, or run from a directory with TASKS.md."
    exit 2
  fi
  [[ -d $PRISM_RECORDS ]] || { print -u2 "agent-prism: records directory not found: $PRISM_RECORDS"; exit 2; }
  PRISM_RECORDS=${PRISM_RECORDS:A}
}
