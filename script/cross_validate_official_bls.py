#!/usr/bin/env python3
"""Validation croisée du BLS Astropy et de ses critères de vetting."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from dataclasses import asdict
from pathlib import Path
from typing import Callable

from script import config
from script.calibrate_official_bls import calibrate
from script.metrics import matrix_from_decisions


ScoreFunction = Callable[[dict], float]


# Les quatre règles diffèrent par le critère utilisé et par la préférence pour un transit court.
SCORES: dict[str, ScoreFunction] = {
    "depth_snr": lambda row: float(row["depth_snr"]),
    "box_vs_harmonic": lambda row: math.sqrt(
        max(0.0, -float(row["harmonic_delta_log_likelihood"]))
    ),
    "short_transit_snr": lambda row: float(row["depth_snr"])
    / math.sqrt(max(float(row["duration_fraction"]), 1e-12)),
    "short_box_vs_harmonic": lambda row: math.sqrt(
        max(0.0, -float(row["harmonic_delta_log_likelihood"]))
        / max(float(row["duration_fraction"]), 1e-12)
    ),
}


def fold_for(row: dict, folds: int, ranks: dict[int, int]) -> int:
    """Répartit les étoiles à tour de rôle dans les plis à partir de leur rang."""
    return ranks[int(row["kepid"])] % folds


def stratified_ranks(rows: list[dict]) -> dict[int, int]:
    """Mélange séparément les deux classes pour préserver leur proportion par pli."""
    ranks: dict[int, int] = {}
    for label in (1, 2):
        group = sorted(
            (row for row in rows if int(row["label"]) == label),
            # L'empreinte fixe un ordre mêlé sans dépendre de l'ordre des fichiers lus.
            key=lambda row: hashlib.sha256(
                f"727:bls-cv:{label}:{row['kepid']}".encode()
            ).hexdigest(),
        )
        ranks.update({int(row["kepid"]): rank for rank, row in enumerate(group)})
    return ranks


def transformed(rows: list[dict], score_function: ScoreFunction) -> list[dict]:
    """Construit les paires classe réelle et score dont la calibration a besoin."""
    return [
        {"label": int(row["label"]), "score": score_function(row)} for row in rows
    ]


def cross_validate(rows: list[dict], folds: int = 6) -> dict:
    """Choisit le score et le seuil sur certains plis, puis les évalue sur le pli réservé."""
    if folds < 2:
        raise ValueError("Il faut au moins deux folds")
    ranks = stratified_ranks(rows)
    predictions: list[dict] = []
    fold_reports: list[dict] = []
    for fold in range(folds):
        # Le pli réservé ne sert ni à choisir le score ni à régler son seuil.
        development = [
            row for row in rows if fold_for(row, folds, ranks) != fold
        ]
        held_out = [row for row in rows if fold_for(row, folds, ranks) == fold]
        # Le meilleur score est celui qui obtient le meilleur résultat après calibration.
        candidates = []
        for name, score_function in SCORES.items():
            calibration = calibrate(transformed(development, score_function))
            candidates.append((calibration["f_beta"], calibration["precision"], name, calibration))
        _, _, selected_name, calibration = max(candidates)
        score_function = SCORES[selected_name]
        threshold = float(calibration["threshold"])
        fold_predictions = []
        for row in held_out:
            score = score_function(row)
            prediction = {
                "kepid": int(row["kepid"]),
                "label": int(row["label"]),
                "fold": fold,
                "score_name": selected_name,
                "score": score,
                "threshold": threshold,
                "detected": score >= threshold,
            }
            fold_predictions.append(prediction)
            predictions.append(prediction)
        fold_reports.append(
            {
                "fold": fold,
                "development_systems": len(development),
                "evaluation_systems": len(held_out),
                "evaluation_positives": sum(
                    prediction["label"] == 2 for prediction in fold_predictions
                ),
                "selected_score": selected_name,
                "development_calibration": calibration,
            }
        )

    # Chaque étoile ne contribue qu'une fois, à partir de son évaluation hors calibration.
    matrix = matrix_from_decisions(
        (row["label"] == config.POSITIVE_LABEL, row["detected"]) for row in predictions
    )
    return {
        "method": "astropy.timeseries.BoxLeastSquares + nested vetting selection",
        "folds": folds,
        "systems": len(predictions),
        "metrics": {
            **asdict(matrix),
            "precision": matrix.precision,
            "recall": matrix.recall,
            "f1": matrix.f1,
        },
        "fold_reports": fold_reports,
        "predictions": sorted(predictions, key=lambda row: row["kepid"]),
    }


def main() -> int:
    """Assemble les résultats BLS des différentes partitions et enregistre le rapport."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "inputs",
        type=Path,
        nargs="*",
        default=[
            config.DATA_DIR / "bls-official-train.json",
            config.DATA_DIR / "bls-official-validation.json",
            config.DATA_DIR / "bls-official-test.json",
        ],
    )
    parser.add_argument("--folds", type=int, default=6)
    parser.add_argument(
        "--output",
        type=Path,
        default=config.DATA_DIR / "bls-official-cross-validation.json",
    )
    args = parser.parse_args()
    rows: list[dict] = []
    for path in args.inputs:
        rows.extend(json.loads(path.read_text(encoding="utf-8"))["results"])
    report = cross_validate(rows, args.folds)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report["metrics"], ensure_ascii=False, indent=2))
    print(f"Resultats ecrits dans {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
