"""Note commune pour une boîte BLS déjà trouvée : forme et répétition des transits."""

import math

import numpy as np
from astropy.timeseries import BoxLeastSquares


VETTING_METHOD = "box-and-transit-consistency"


def vetted_transit_score(stats: dict, duration_fraction: float) -> float:
    """Note la forme en boîte et pénalise les transits dont la profondeur varie trop."""
    counts = np.asarray(stats["per_transit_count"])
    observed = counts > 0
    counts = counts[observed]
    depth = float(stats["depth"][0])
    if len(counts) < 3 or depth <= 0:
        return 0.0

    # Avec des poids unitaires, le gain de vraisemblance permet de retrouver
    # la profondeur moyenne de chaque passage, même s'il manque des mesures.
    gains = np.asarray(stats["per_transit_log_likelihood"])[observed]
    depths = gains / (counts * depth) + depth / 2
    # Le chi carré mesure si les écarts dépassent le bruit de référence de la courbe.
    scatter = float(np.dot(counts, (depths - depth) ** 2)) / (len(counts) - 1)
    box_gain = max(0.0, -float(stats["harmonic_delta_log_likelihood"]))
    return math.sqrt(box_gain / (duration_fraction * max(1.0, scatter)))


def score_candidate(times_days, flux, period, duration, transit_time) -> float:
    """Note un candidat fixé sur la courbe préparée ; le milieu du transit est relatif à sa première date."""
    times = np.asarray(times_days, dtype=float)
    model = BoxLeastSquares(times - times[0], flux)
    stats = model.compute_stats(period, duration, transit_time)
    return vetted_transit_score(stats, duration / period)
