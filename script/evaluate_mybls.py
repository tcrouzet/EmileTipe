#!/usr/bin/env python3
"""Évalue le BLS pédagogique sur l'échantillon Kepler commun."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from script import config
from script.bls.mybls.search import box_least_squares, constant_error, period_grid
from script.dataset.common import BENCHMARK_DIR
from script.dataset.read_curves import read_prepared_curve
from script.evaluate_fits import select_rows


def main() -> int:
    """Mesure la qualité de la meilleure boîte pour chaque étoile de l'échantillon."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("train", "validation"), required=True)
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    # Même échantillon à chaque lancement : 5 étoiles confirmées et 45 témoins.
    source_results = select_rows(BENCHMARK_DIR, args.split, 5, 45)
    periods = period_grid(config.MIN_PERIOD_DAYS, config.MAX_PERIOD_DAYS, 300)
    results = []
    started = time.perf_counter()

    for index, source_row in enumerate(source_results, 1):
        row_started = time.perf_counter()
        kepid = int(source_row["kepid"])
        times, prepared_flux = read_prepared_curve(BENCHMARK_DIR, kepid)
        result = box_least_squares(
            times,
            prepared_flux,
            periods,
            durations=(0.08, 0.20, 0.50),
            phase_steps=100,
        )
        # Le score est la part de l'erreur du modèle constant que la boîte explique.
        score = result.power / max(constant_error(prepared_flux), 1e-30)
        results.append({
            "kepid": kepid,
            "label": config.POSITIVE_LABEL if source_row["label"] == "CONFIRMED" else config.NEGATIVE_LABEL,
            "score": score,
            "elapsed_seconds": time.perf_counter() - row_started,
            "detected": args.threshold is not None and score >= args.threshold,
            **asdict(result),
        })
        print(f"{index}/50 · KIC {kepid}", flush=True)

    payload = {
        "metadata": {
            "dataset": "kepler_3000",
            "split": args.split,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "systems": len(results),
            "periods_tested": len(periods),
            "phase_steps": 100,
            "threshold": args.threshold,
            "score_field": "score",
            "elapsed_seconds": time.perf_counter() - started,
        },
        "results": results,
    }
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Résultats écrits dans {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
