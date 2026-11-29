#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

export PYTHONPYCACHEPREFIX="$ROOT/__pycache__"
exec "$ROOT/.venv/bin/python" "$@"
