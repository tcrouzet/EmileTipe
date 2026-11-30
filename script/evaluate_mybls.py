#!/usr/bin/env python3
"""Évalue MyBLS sur une partition entière du jeu Kepler."""

from __future__ import annotations

import argparse
import json
import os
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from script import config
from script.bls.mybls.search import box_least_squares, period_grid
from script.bls.scoring import VETTING_METHOD, score_candidate
from script.dataset.common import BENCHMARK_DIR, manifest_digest
from script.dataset.read_curves import read_prepared_curve
from script.evaluate_fits import select_rows


PERIODS = period_grid(config.MIN_PERIOD_DAYS, config.MAX_PERIOD_DAYS, 300)


def analyse(row: dict[str, str], threshold: float | None) -> dict:
    """Recherche un transit dans une courbe, puis rattache le score à la classe connue."""
    started = time.perf_counter()
    kepid = int(row["kepid"])
    times, flux = read_prepared_curve(BENCHMARK_DIR, kepid)
    result = box_least_squares(times, flux, PERIODS, durations=(0.08, 0.20, 0.50), phase_steps=100)
    score = score_candidate(times, flux, result.period, result.duration, result.transit_time)
    return {
        "kepid": kepid,
        "label": config.POSITIVE_LABEL if row["label"] == "CONFIRMED" else config.NEGATIVE_LABEL,
        "score": score,
        "elapsed_seconds": time.perf_counter() - started,
        "detected": threshold is not None and score >= threshold,
        **asdict(result),
    }


def main() -> int:
    """Calcule en parallèle les scores des étoiles de la partition choisie."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("train", "validation", "test"), required=True)
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers doit valoir au moins 1")
    selection = manifest_digest(BENCHMARK_DIR)
    rows = select_rows(BENCHMARK_DIR, args.split, None, None)
    results = []
    started = time.perf_counter()

    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(analyse, row, args.threshold) for row in rows]
        for index, future in enumerate(as_completed(futures), 1):
            results.append(future.result())
            if index == 1 or index % 10 == 0 or index == len(rows):
                print(f"{index}/{len(rows)} systèmes", flush=True)
    results.sort(key=lambda row: row["kepid"])
    if manifest_digest(BENCHMARK_DIR) != selection:
        parser.exit(2, "Le manifeste a changé pendant le calcul. Aucun résultat écrit.\n")

    payload = {
        "metadata": {
            "dataset": "kepler_3000",
            "manifest_sha256": selection,
            "split": args.split,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "systems": len(results),
            "periods_tested": len(PERIODS),
            "phase_steps": 100,
            "threshold": args.threshold,
            "score_field": "score",
            "score_method": VETTING_METHOD,
            "elapsed_seconds": time.perf_counter() - started,
        },
        "results": results,
    }
    temporary = args.output.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(args.output)
    print(f"Résultats écrits dans {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
