"""Repliement MyBLS d'une courbe selon une période donnée."""

from __future__ import annotations

from collections.abc import Iterable


def fold_times(times: Iterable[float], period: float) -> list[float]:
    """Convertit chaque temps en phase comprise entre 0 et 1.

    Deux mesures séparées d'un nombre entier de périodes reçoivent la même phase. Les transits répétés se superposent alors dans une seule période.
    """
    if period <= 0:
        raise ValueError("La période doit être positive")
    return [(float(time) % period) / period for time in times]
