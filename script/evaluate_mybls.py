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
from script.bls.preprocessing.common import preprocess_flux
from script.bls.preprocessing.data import read_kepler_fits_system
from script.evaluate_fits import select_rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("train", "validation"), required=True)
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source_results = select_rows(
        config.DATA_DIR / "kepler_3000", args.split, 5, 45
    )
    periods = period_grid(config.MIN_PERIOD_DAYS, config.MAX_PERIOD_DAYS, 300)
    results = []
    started = time.perf_counter()

    for index, source_row in enumerate(source_results, 1):
        row_started = time.perf_counter()
        kepid = int(source_row["kepid"])
        times, flux = read_kepler_fits_system(config.DATA_DIR / "kepler_3000", kepid)
        prepared_flux, _ = preprocess_flux(
            flux,
            cadence_days=config.CADENCE_DAYS,
            detrend_window_days=config.DETREND_WINDOW_DAYS,
            sigma_clip=config.SIGMA_CLIP,
        )
        result = box_least_squares(
            times,
            prepared_flux,
            periods,
            durations=(0.08, 0.20, 0.50),
            phase_steps=100,
        )
        score = result.power / max(constant_error(prepared_flux), 1e-30)
        results.append({
            "kepid": kepid,
            "label": 2 if source_row["label"] == "CONFIRMED" else 1,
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
