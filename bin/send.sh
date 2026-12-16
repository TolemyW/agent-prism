#!/bin/sh
# Send a follow-up to an agent and keep it in its task record.
# usage: bin/send.sh <name> <message-file> [--force-busy]
# Refused while the agent is blocked, or working (--force-busy queues it). The task's status
# becomes `running` and it no longer waits for anyone.
exec python3 "$(dirname "$0")/../lib/prism_dispatch.py" send "$@"
