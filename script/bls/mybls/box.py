"""Ajustement MyBLS d'un modèle en boîte à une courbe repliée."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class BoxFit:
    """Résultat de l'ajustement pour une position de boîte précise."""

    start_phase: float
    inside_level: float
    outside_level: float
    depth: float
    squared_error: float
    points_inside: int


@dataclass(frozen=True)
class FoldedCurve:
    """Phases triées et sommes cumulées nécessaires aux essais de boîtes."""

    phases: tuple[float, ...]
    prefix_flux: tuple[float, ...]
    prefix_squared_flux: tuple[float, ...]
    total_flux: float
    total_squared_flux: float
    points: int


def mean(values: Sequence[float]) -> float:
    """Calcule une moyenne sans dépendance extérieure."""
    return sum(values) / len(values)


def prepare_folded_curve(phases: Sequence[float], flux: Sequence[float]) -> FoldedCurve:
    """Trie une courbe repliée et prépare ses sommes cumulées une seule fois."""
    if len(phases) != len(flux):
        raise ValueError("phases et flux doivent avoir la même longueur")
    # Trier ensemble : la phase et le flux restent ceux de la même mesure.
    ordered = sorted(zip(phases, flux))
    ordered_phases = [phase for phase, _ in ordered]
    ordered_flux = [value for _, value in ordered]
    # Une copie du cycle rend continue une boîte qui traverse la phase 1.
    doubled_phases = ordered_phases + [phase + 1.0 for phase in ordered_phases]
    doubled_flux = ordered_flux + ordered_flux
    # La somme d'une fenêtre se lit ensuite en soustrayant deux cumuls.
    prefix_flux = [0.0]
    prefix_squared_flux = [0.0]
    for value in doubled_flux:
        prefix_flux.append(prefix_flux[-1] + value)
        prefix_squared_flux.append(prefix_squared_flux[-1] + value * value)
    return FoldedCurve(
        phases=tuple(doubled_phases),
        prefix_flux=tuple(prefix_flux),
        prefix_squared_flux=tuple(prefix_squared_flux),
        total_flux=sum(ordered_flux),
        total_squared_flux=sum(value * value for value in ordered_flux),
        points=len(ordered_flux),
    )


def fit_prepared_box(
    curve: FoldedCurve,
    start_phase: float,
    duration_fraction: float,
) -> BoxFit | None:
    """Ajuste une boîte avec les sommes cumulées de la courbe repliée."""
    if not 0 < duration_fraction < 1:
        raise ValueError("duration_fraction doit être comprise entre 0 et 1")
    # Les points dans l'intervalle [début, fin[ appartiennent à la boîte.
    start = bisect_left(curve.phases, start_phase, 0, curve.points)
    stop = bisect_left(curve.phases, start_phase + duration_fraction, start, start + curve.points)
    inside_points = stop - start
    outside_points = curve.points - inside_points
    if inside_points < 2 or outside_points < 2:
        return None
    # Les points hors de la boîte sont le total du cycle moins ceux qui sont dedans.
    inside_sum = curve.prefix_flux[stop] - curve.prefix_flux[start]
    inside_squared_sum = curve.prefix_squared_flux[stop] - curve.prefix_squared_flux[start]
    outside_sum = curve.total_flux - inside_sum
    outside_squared_sum = curve.total_squared_flux - inside_squared_sum
    inside_level = inside_sum / inside_points
    outside_level = outside_sum / outside_points
    depth = outside_level - inside_level
    if depth <= 0:
        return None
    # Quand le niveau est la moyenne : somme((y - moyenne)²) = somme(y²) - somme(y)²/n.
    squared_error = inside_squared_sum - inside_sum * inside_sum / inside_points
    squared_error += outside_squared_sum - outside_sum * outside_sum / outside_points
    return BoxFit(
        start_phase=start_phase,
        inside_level=inside_level,
        outside_level=outside_level,
        depth=depth,
        squared_error=squared_error,
        points_inside=inside_points,
    )


def fit_box(
    phases: Sequence[float],
    flux: Sequence[float],
    start_phase: float,
    duration_fraction: float,
) -> BoxFit | None:
    """Ajuste les deux niveaux constants d'une boîte de transit.

    La boîte commence à ``start_phase`` et peut traverser la phase 1. Les niveaux intérieur et extérieur sont leurs moyennes respectives : ce sont les constantes qui minimisent l'erreur quadratique dans chaque groupe.
    """
    if len(phases) != len(flux):
        raise ValueError("phases et flux doivent avoir la même longueur")
    if not 0 < duration_fraction < 1:
        raise ValueError("duration_fraction doit être comprise entre 0 et 1")

    inside: list[float] = []
    outside: list[float] = []
    for phase, value in zip(phases, flux):
        # Le modulo mesure l'écart vers l'avant, y compris si la boîte passe par zéro.
        relative_phase = (phase - start_phase) % 1.0
        (inside if relative_phase < duration_fraction else outside).append(value)

    if len(inside) < 2 or len(outside) < 2:
        return None
    inside_level = mean(inside)
    outside_level = mean(outside)
    depth = outside_level - inside_level
    if depth <= 0:
        return None

    squared_error = sum((value - inside_level) ** 2 for value in inside)
    squared_error += sum((value - outside_level) ** 2 for value in outside)
    return BoxFit(
        start_phase=start_phase,
        inside_level=inside_level,
        outside_level=outside_level,
        depth=depth,
        squared_error=squared_error,
        points_inside=len(inside),
    )
