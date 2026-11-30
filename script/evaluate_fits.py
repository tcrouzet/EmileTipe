#!/usr/bin/env python3
"""Évalue le BLS Astropy sur les courbes préparées du jeu Kepler."""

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
from script.bls.astropy.official import official_box_least_squares
from script.bls.scoring import VETTING_METHOD
from script.dataset.common import BENCHMARK_DIR, manifest_digest, read_csv
from script.dataset.read_curves import read_prepared_curve
from script.metrics import matrix_from_decisions


def _analyse(task: tuple[str, int, str, str, int, str, float | None]) -> dict:
    """Analyse une étoile avec Astropy et garde les paramètres connus pour la comparaison."""
    dataset_dir_raw, kepid, label, periods_raw, periods, names, threshold = task
    started = time.perf_counter()
    times, flux = read_prepared_curve(Path(dataset_dir_raw), kepid)
    # Les paramètres du catalogue ne sont jamais fournis au moteur de recherche.
    result = official_box_least_squares(times, flux, n_periods=periods, prepared=True)
    score = result.vetted_score
    return {
        "kepid": kepid,
        "label": config.POSITIVE_LABEL if label == "CONFIRMED" else config.NEGATIVE_LABEL,
        "catalog_label": label,
        "confirmed_planet_names": names,
        "known_periods_days": periods_raw,
        **asdict(result),
        "score": score,
        "detected": threshold is not None and score >= threshold,
        "elapsed_seconds": time.perf_counter() - started,
    }


def select_rows(
    dataset_dir: Path,
    split: str,
    positive_limit: int | None,
    negative_limit: int | None,
) -> list[dict[str, str]]:
    """Choisit les lignes d'une partition, avec un éventuel plafond par classe."""
    rows = [row for row in read_csv(dataset_dir / "manifest.csv") if row["split"] == split]
    positives = [row for row in rows if row["label"] == "CONFIRMED"]
    controls = [row for row in rows if row["label"] == "CONTROL"]
    return positives[:positive_limit] + controls[:negative_limit]


def main() -> int:
    """Lit le manifeste, répartit le travail par étoile et écrit le bilan JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset-dir", type=Path, default=BENCHMARK_DIR
    )
    parser.add_argument("--split", choices=("train", "validation", "test"), default="validation")
    parser.add_argument("--positive-limit", type=int)
    parser.add_argument("--negative-limit", type=int)
    parser.add_argument("--periods", type=int, default=config.OFFICIAL_BLS_PERIODS)
    parser.add_argument("--threshold", type=float)
    parser.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 1))
    parser.add_argument(
        "--output", type=Path, default=config.DATA_DIR / "bls-fits-validation.json"
    )
    args = parser.parse_args()
    if args.periods < 2 or args.workers < 1:
        parser.error("--periods doit valoir au moins 2 et --workers au moins 1")

    selection = manifest_digest(args.dataset_dir)
    rows = select_rows(
        args.dataset_dir, args.split, args.positive_limit, args.negative_limit
    )
    tasks = [
        (
            str(args.dataset_dir),
            int(row["kepid"]),
            row["label"],
            row["periods_days"],
            args.periods,
            row["confirmed_planet_names"],
            args.threshold,
        )
        for row in rows
    ]
    results: list[dict] = []
    started = time.perf_counter()
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        futures = [executor.submit(_analyse, task) for task in tasks]
        for completed, future in enumerate(as_completed(futures), start=1):
            results.append(future.result())
            if completed == 1 or completed % 10 == 0 or completed == len(tasks):
                print(f"{completed}/{len(tasks)} systemes", flush=True)
    # Les calculs finissent dans un ordre variable ; le résultat, lui, reste trié par étoile.
    results.sort(key=lambda item: item["kepid"])
    if manifest_digest(args.dataset_dir) != selection:
        parser.exit(2, "Le manifeste a changé pendant le calcul. Aucun résultat écrit.\n")

    matrix = matrix_from_decisions(
        (item["label"] == config.POSITIVE_LABEL, item["detected"]) for item in results
    )
    payload = {
        "metadata": {
            "dataset": args.dataset_dir.name,
            "manifest_sha256": selection,
            "split": args.split,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "systems": len(results),
            "periods_tested": args.periods,
            "engine": "official",
            "score_field": "score",
            "score_method": VETTING_METHOD,
            "threshold": args.threshold,
            "elapsed_seconds": time.perf_counter() - started,
        },
        "metrics": asdict(matrix),
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(args.output)
    print(json.dumps(payload["metrics"], ensure_ascii=False))
    print(f"Resultats ecrits dans {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
