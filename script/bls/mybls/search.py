"""Recherche exhaustive du meilleur modèle Box Least Squares."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from script.bls.mybls.box import fit_prepared_box, mean, prepare_folded_curve
from script.bls.mybls.observations import prepare_observations
from script.bls.mybls.phase import fold_times


@dataclass(frozen=True)
class BLSResult:
    """Meilleur transit trouvé par la recherche exhaustive."""

    period: float
    duration: float
    transit_time: float
    depth: float
    power: float
    inside_level: float
    outside_level: float
    points_inside: int


def period_grid(minimum: float, maximum: float, count: int) -> list[float]:
    """Construit ``count`` périodes régulièrement espacées."""
    if minimum <= 0 or maximum <= minimum or count < 2:
        raise ValueError("Il faut 0 < minimum < maximum et count >= 2")
    # Inclure les deux bornes : count points forment count - 1 intervalles.
    step = (maximum - minimum) / (count - 1)
    return [minimum + index * step for index in range(count)]


def constant_error(flux: Sequence[float]) -> float:
    """Erreur quadratique du modèle sans transit, réduit à une constante."""
    level = mean(flux)
    return sum((value - level) ** 2 for value in flux)


def box_least_squares(
    times: Iterable[float],
    flux: Iterable[float],
    periods: Iterable[float],
    durations: Iterable[float],
    *,
    phase_steps: int = 100,
) -> BLSResult:
    """Teste toutes les boîtes et retourne celle qui réduit le plus l'erreur.

    ``power`` est la différence entre l'erreur du modèle constant et celle du modèle en boîte. Une grande valeur signifie que le transit explique une part importante des variations du flux.
    """
    if phase_steps < 2:
        raise ValueError("phase_steps doit être au moins égal à 2")
    clean_times, clean_flux = prepare_observations(times, flux)
    tested_periods = [float(value) for value in periods]
    tested_durations = [float(value) for value in durations]
    if not tested_periods or not tested_durations:
        raise ValueError("Il faut au moins une période et une durée")

    # Un modèle sans transit sert de référence commune à tous les essais.
    baseline_error = constant_error(clean_flux)
    best: BLSResult | None = None
    for period in tested_periods:
        phases = fold_times(clean_times, period)
        # Le tri et les cumuls ne changent pas tant qu'on garde la même période.
        folded_curve = prepare_folded_curve(phases, clean_flux)
        for duration in tested_durations:
            if duration <= 0 or duration >= period:
                continue
            duration_fraction = duration / period
            for step in range(phase_steps):
                # Seul le début de la boîte se déplace ; sa durée est fixée pour ces essais.
                start_phase = step / phase_steps
                box = fit_prepared_box(folded_curve, start_phase, duration_fraction)
                if box is None:
                    continue
                power = baseline_error - box.squared_error
                if best is None or power > best.power:
                    # Le résultat indique le milieu du transit, pas le début de la boîte.
                    center_phase = (
                        box.start_phase + duration_fraction / 2
                    ) % 1.0
                    best = BLSResult(
                        period=period,
                        duration=duration,
                        transit_time=center_phase * period,
                        depth=box.depth,
                        power=power,
                        inside_level=box.inside_level,
                        outside_level=box.outside_level,
                        points_inside=box.points_inside,
                    )

    if best is None:
        raise ValueError("Aucune boîte de transit valide n'a été trouvée")
    return best
