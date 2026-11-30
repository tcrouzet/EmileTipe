"""Préparation minimale des mesures reçues par MyBLS."""

from __future__ import annotations

import math
from collections.abc import Iterable


def prepare_observations(
    times: Iterable[float], flux: Iterable[float]
) -> tuple[list[float], list[float]]:
    """Nettoie, trie et décale les temps pour commencer à zéro.

    Une mesure est ignorée si son temps ou son flux n'est pas fini. Le flux reste dans son unité d'origine afin que la profondeur trouvée conserve une signification physique.
    """
    raw_times = [float(value) for value in times]
    raw_flux = [float(value) for value in flux]
    if len(raw_times) != len(raw_flux):
        raise ValueError("times et flux doivent avoir la même longueur")

    # On ignore une mesure entière si sa date ou sa luminosité n'est pas exploitable.
    samples = sorted(
        (time, value)
        for time, value in zip(raw_times, raw_flux)
        if math.isfinite(time) and math.isfinite(value)
    )
    if len(samples) < 4:
        raise ValueError("Il faut au moins quatre mesures finies")

    # Changer l'origine conserve toutes les durées et évite de calculer sur de grandes dates.
    first_time = samples[0][0]
    clean_times = [time - first_time for time, _ in samples]
    clean_flux = [value for _, value in samples]
    return clean_times, clean_flux
