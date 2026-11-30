#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

# Tous les scripts partent de la racine et partagent le même dossier de cache Python.
export PYTHONPYCACHEPREFIX="$ROOT/__pycache__"
exec "$ROOT/.venv/bin/python" "$@"
