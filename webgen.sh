#!/usr/bin/env bash
# Régénère les fichiers du site dans web/, sans recalculer les scores.
set -euo pipefail
cd "$(dirname "$0")"

export MPLBACKEND=Agg
exec ./python.sh -m tools.build_web
