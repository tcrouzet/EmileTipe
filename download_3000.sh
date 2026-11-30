#!/usr/bin/env bash
# Sélectionne les étoiles de comparaison et récupère uniquement les courbes manquantes.
set -euo pipefail
cd "$(dirname "$0")"

exec ./python.sh -m script.dataset.build_benchmark
