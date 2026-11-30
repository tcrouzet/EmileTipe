"""Paramètres communs du projet EmileType. Les temps sont exprimés en jours."""

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"

# Convertir les minutes en jours pour utiliser la même unité que les périodes.
CADENCE_DAYS = 29.4 / (24.0 * 60.0)

# Espace de recherche BLS, en jours.
MIN_PERIOD_DAYS = 0.5
MAX_PERIOD_DAYS = 30.0
OFFICIAL_BLS_PERIODS = 100_000

# Nettoyage et decision. La fenetre doit etre nettement plus longue qu'un
# transit mais assez courte pour retirer les variations stellaires lentes.
DETREND_WINDOW_DAYS = 2.0
SIGMA_CLIP = 8.0
# Seuil opérationnel du score Astropy vetting, obtenu après validation croisée
# stratifiée à 6 folds. Les métriques finales restent celles hors-fold.
OFFICIAL_BLS_VETTED_THRESHOLD = 162.8

# Codes utilisés par les résultats d'évaluation et le tableau de bord.
NEGATIVE_LABEL = 1
POSITIVE_LABEL = 2
