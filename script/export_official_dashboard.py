#!/usr/bin/env python3
"""Publie une comparaison MyBLS et Astropy sur le même jeu de test Kepler."""

from __future__ import annotations

import argparse
import json
import math
from datetime import datetime
from pathlib import Path

from script import config
from script.dataset.common import BENCHMARK_DIR, manifest_digest, read_csv
from script.metrics import best_f1_threshold


PARTITIONS = ("validation", "test")
OFFICIAL_INPUTS = [config.DATA_DIR / f"bls-official-{split}.json" for split in PARTITIONS]
MYBLS_INPUTS = [config.DATA_DIR / f"bls-mybls-{split}.json" for split in PARTITIONS]
RESULT_INPUTS = [*OFFICIAL_INPUTS, *MYBLS_INPUTS]


def json_safe(value):
    """Remplace récursivement les nombres non finis par la valeur JSON null."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    return value


def compare_decisions(project_results, official_results, positive_label):
    project = {str(row["kepid"]): row for row in project_results}
    official = {str(row["kepid"]): row for row in official_results}
    common_ids = project.keys() & official.keys()
    comparison = {
        "systems": len(common_ids),
        "both_positive": 0,
        "both_negative": 0,
        "project_only": 0,
        "official_only": 0,
        "project_correct": 0,
        "official_correct": 0,
        "decisions": [],
    }
    for kepid in common_ids:
        project_positive = bool(project[kepid]["detected"])
        official_positive = bool(official[kepid]["detected"])
        key = (
            "both_positive" if project_positive and official_positive else
            "project_only" if project_positive else
            "official_only" if official_positive else
            "both_negative"
        )
        comparison[key] += 1
        real_positive = project[kepid]["label"] == positive_label
        comparison["project_correct"] += project_positive == real_positive
        comparison["official_correct"] += official_positive == real_positive
        comparison["decisions"].append({
            "kepid": kepid,
            "real_positive": real_positive,
            "project_score": project[kepid]["score"],
            "project_period": project[kepid]["period"],
            "project_duration": project[kepid]["duration"],
            "project_detected": project_positive,
            "official_score": official[kepid]["score"],
            "official_period": official[kepid]["period_days"],
            "official_duration": official[kepid]["duration_days"],
            "official_detected": official_positive,
            "project_correct": project_positive == real_positive,
            "official_correct": official_positive == real_positive,
        })
    comparison["decisions"].sort(key=lambda row: int(row["kepid"]))
    return comparison


def load_scores(path: Path, split: str, selection: str, labels: dict[int, int]) -> dict:
    """Rejette un ancien export ou une liste incomplète avant de publier des scores."""
    payload = json.loads(path.read_text(encoding="utf-8"))
    metadata = payload["metadata"]
    if metadata.get("manifest_sha256") != selection or metadata.get("split") != split:
        raise ValueError(f"{path.name} ne correspond pas à la partition {split} du manifeste actuel")
    results = payload["results"]
    if len(results) != len(labels) or {int(row["kepid"]): row["label"] for row in results} != labels:
        raise ValueError(f"{path.name} ne contient pas toutes les étoiles et classes attendues")
    if any(not math.isfinite(row["score"]) for row in results):
        raise ValueError(f"{path.name} contient un score non fini")
    return payload


def dashboard_data(dataset_dir: Path, official_inputs, mybls_inputs) -> dict:
    """Choisit les seuils en validation, puis les applique au test sans le réutiliser pour régler les seuils."""
    selection = manifest_digest(dataset_dir)
    manifest = read_csv(dataset_dir / "manifest.csv")
    labels = {
        split: {int(row["kepid"]): config.POSITIVE_LABEL if row["label"] == "CONFIRMED" else config.NEGATIVE_LABEL
                for row in manifest if row["split"] == split}
        for split in PARTITIONS
    }
    if not all(config.POSITIVE_LABEL in part.values() and config.NEGATIVE_LABEL in part.values()
               for part in labels.values()):
        raise ValueError("La validation et le test doivent contenir les deux classes")

    def calibrated_test(paths):
        """Charge les scores d'une méthode et décide sur les étoiles du test."""
        validation = load_scores(paths[0], "validation", selection, labels["validation"])["results"]
        test_payload = load_scores(paths[1], "test", selection, labels["test"])
        test = test_payload["results"]
        threshold, _ = best_f1_threshold(validation, score_field="score", positive_label=config.POSITIVE_LABEL)
        if threshold <= 0:
            raise ValueError(f"Seuil d'étalonnage non positif : {paths[0].name}")
        for row in test:
            row["detected"] = row["score"] >= threshold
        calculated_at = datetime.fromisoformat(test_payload["metadata"]["generated_at"])
        return sorted(test, key=lambda row: int(row["kepid"])), threshold, calculated_at

    results, official_threshold, official_date = calibrated_test(official_inputs)
    project, project_threshold, project_date = calibrated_test(mybls_inputs)
    comparison = compare_decisions(project, results, config.POSITIVE_LABEL)
    comparison["project_threshold"] = project_threshold
    comparison["official_threshold"] = official_threshold
    return {
        "metadata": {
            "dataset": dataset_dir.name,
            "manifest_sha256": selection,
            "benchmark_systems": len(manifest),
            "benchmark_positives": sum(row["label"] == "CONFIRMED" for row in manifest),
            "validation_systems": len(labels["validation"]),
            "validation_positives": sum(label == config.POSITIVE_LABEL for label in labels["validation"].values()),
            "evaluation_split": "test",
            "generated_at": max(official_date, project_date).isoformat(),
            "systems": len(results),
            "engine": "astropy.timeseries.BoxLeastSquares",
            "score_field": "score",
            "score_label": "Score BLS vetting",
            "default_threshold": official_threshold,
            "positive_label": config.POSITIVE_LABEL,
            "negative_label": config.NEGATIVE_LABEL,
            "bls_comparison": comparison,
        },
        "results": results,
    }


def main() -> int:
    """Valide les quatre fichiers de scores avant de remplacer le résultat web."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=config.PROJECT_ROOT / "web" / "results.json")
    args = parser.parse_args()
    try:
        output = dashboard_data(BENCHMARK_DIR, OFFICIAL_INPUTS, MYBLS_INPUTS)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"erreur : {error}\n")
    temporary = args.output.with_suffix(".json.part")
    temporary.write_text(
        json.dumps(
            json_safe(output),
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ),
        encoding="utf-8",
    )
    temporary.replace(args.output)
    print(f"{output['metadata']['systems']} systèmes de test écrits dans {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
