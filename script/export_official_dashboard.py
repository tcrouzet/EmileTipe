#!/usr/bin/env python3
"""Exporte les résultats du BLS Astropy dans le format du dashboard."""

from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from script import config


OFFICIAL_INPUTS = [config.DATA_DIR / f"bls-official-{split}.json" for split in ("train", "validation", "test")]
CROSS_VALIDATION_INPUT = config.DATA_DIR / "bls-official-cross-validation.json"
MYBLS_INPUT = config.DATA_DIR / "bls-mybls-validation-sample.json"
RESULT_INPUTS = [*OFFICIAL_INPUTS, CROSS_VALIDATION_INPUT, MYBLS_INPUT]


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inputs",
        type=Path,
        nargs="+",
        default=OFFICIAL_INPUTS,
    )
    parser.add_argument(
        "--cross-validation",
        type=Path,
        default=CROSS_VALIDATION_INPUT,
    )
    parser.add_argument(
        "--output", type=Path, default=config.PROJECT_ROOT / "web" / "results.json"
    )
    args = parser.parse_args()
    results: list[dict] = []
    elapsed = 0.0
    for path in args.inputs:
        payload = json.loads(path.read_text(encoding="utf-8"))
        elapsed += float(payload["metadata"]["elapsed_seconds"])
        for row in payload["results"]:
            row["score"] = math.sqrt(
                max(0.0, -float(row["harmonic_delta_log_likelihood"]))
                / max(float(row["duration_fraction"]), 1e-12)
            )
            results.append(row)
    results.sort(key=lambda row: int(row["kepid"]))
    cv = json.loads(args.cross_validation.read_text(encoding="utf-8"))
    project_sample = json.loads(MYBLS_INPUT.read_text(encoding="utf-8"))
    official_sample = json.loads(OFFICIAL_INPUTS[1].read_text(encoding="utf-8"))
    for row in official_sample["results"]:
        row["detected"] = row["score"] >= config.OFFICIAL_BLS_VETTED_THRESHOLD
    comparison = compare_decisions(
        project_sample["results"],
        official_sample["results"],
        config.POSITIVE_LABEL,
    )
    comparison["project_threshold"] = project_sample["metadata"]["threshold"]
    comparison["official_threshold"] = config.OFFICIAL_BLS_VETTED_THRESHOLD
    generated_at = datetime.now(timezone.utc)
    output = {
        "metadata": {
            "dataset": "Kepler DR25 — 3 000 systèmes",
            "generated_at": generated_at.isoformat(),
            "systems": len(results),
            "periods_tested": config.OFFICIAL_BLS_PERIODS,
            "elapsed_seconds": elapsed,
            "engine": "astropy.timeseries.BoxLeastSquares",
            "score_field": "score",
            "score_label": "Score BLS vetting",
            "default_threshold": config.OFFICIAL_BLS_VETTED_THRESHOLD,
            "positive_label": config.POSITIVE_LABEL,
            "negative_label": config.NEGATIVE_LABEL,
            "cross_validation_metrics": cv["metrics"],
            "bls_comparison": comparison,
        },
        "results": results,
    }
    args.output.write_text(
        json.dumps(
            json_safe(output),
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        ),
        encoding="utf-8",
    )
    print(f"{len(results)} resultats ecrits dans {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
