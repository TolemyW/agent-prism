# Sourced by the zsh tools in bin/. The rules for settings are in prism_config.py only.
PRISM_LIB=${${(%):-%x}:A:h}
PRISM_BIN=${PRISM_LIB:h}/bin
prism_rt=(python3 "$PRISM_LIB/prism_runtime.py")

# Sets PRISM_RECORDS, the records directory (TASKS.md, tasks/<name>/), or stops the tool.
prism_need_records() { PRISM_RECORDS=$(python3 "$PRISM_LIB/prism_config.py" records) || exit 2; }
