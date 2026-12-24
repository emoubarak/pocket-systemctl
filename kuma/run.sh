#!/usr/bin/env bash
# Runs seed_kuma.py in an isolated environment provided by uv.
set -euo pipefail
exec uv run --quiet --with 'python-socketio[client]' python3 "$(dirname "$0")/seed_kuma.py" "$@"
