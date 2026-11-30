"""Metriques de classification et calibration d'un seuil de detection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence


@dataclass(frozen=True)
class ConfusionMatrix:
    """Compte les alertes correctes, les fausses alertes, les oublis et les bons rejets."""

    true_positive: int
    false_positive: int
    true_negative: int
    false_negative: int

    @property
    def precision(self) -> float:
        """Part des alertes qui correspondent à un exemple positif."""
        total = self.true_positive + self.false_positive
        return self.true_positive / total if total else 0.0

    @property
    def recall(self) -> float:
        """Part des exemples positifs que le programme retrouve."""
        total = self.true_positive + self.false_negative
        return self.true_positive / total if total else 0.0

    @property
    def specificity(self) -> float:
        """Part des exemples négatifs écartés à juste titre."""
        total = self.true_negative + self.false_positive
        return self.true_negative / total if total else 0.0

    @property
    def f1(self) -> float:
        """Moyenne harmonique de la précision et du rappel."""
        total = self.precision + self.recall
        return 2 * self.precision * self.recall / total if total else 0.0


def matrix_from_decisions(decisions: Iterable[tuple[bool, bool]]) -> ConfusionMatrix:
    """Compte les quatre cas à partir des paires (est positif, a été détecté)."""
    tp = fp = tn = fn = 0
    for positive, detected in decisions:
        # La classe connue est la référence ; la détection est la réponse à évaluer.
        if positive and detected:
            tp += 1
        elif detected:
            fp += 1
        elif positive:
            fn += 1
        else:
            tn += 1
    return ConfusionMatrix(tp, fp, tn, fn)


def confusion_matrix(
    results: Sequence[Mapping[str, float]],
    threshold: float,
    *,
    score_field: str = "sde",
    positive_label: int = 2,
) -> ConfusionMatrix:
    """Transforme d'abord chaque score en décision à l'aide d'un même seuil."""
    return matrix_from_decisions(
        (int(row["label"]) == positive_label, float(row[score_field]) >= threshold)
        for row in results
    )


def best_f1_threshold(
    results: Sequence[Mapping[str, float]],
    *,
    score_field: str = "sde",
    positive_label: int = 2,
) -> tuple[float, ConfusionMatrix]:
    """Selectionne le seuil maximisant F1, uniquement sur la calibration."""
    if not results:
        raise ValueError("La calibration exige au moins un resultat")
    # Entre deux scores observés, déplacer le seuil ne change aucune décision.
    candidates = sorted({float(row[score_field]) for row in results})
    scored = [
        (confusion_matrix(results, threshold, score_field=score_field,
                          positive_label=positive_label), threshold)
        for threshold in candidates
    ]
    # En cas d'égalité de F1, préférer moins de fausses alertes puis le seuil le plus haut.
    matrix, threshold = max(
        scored,
        key=lambda item: (item[0].f1, item[0].specificity, item[1]),
    )
    return threshold, matrix
