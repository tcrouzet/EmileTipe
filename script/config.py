"""Paramètres communs du projet EmileType. Les temps sont exprimés en jours."""

from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"

# Convertir les minutes en jours pour utiliser la même unité que les périodes.
CADENCE_DAYS = 29.4 / (24.0 * 60.0)

# Espace de recherche BLS. Une grille uniforme en frequence evite de perdre la
# coherence de phase aux longues periodes.
MIN_PERIOD_DAYS = 0.5
MAX_PERIOD_DAYS = 30.0
N_PERIODS = 1_000
OFFICIAL_BLS_PERIODS = 100_000
TRANSIT_DURATIONS_DAYS = (0.04, 0.08, 0.125, 0.20, 0.30, 0.50)
# Une occultation planetaire n'occupe qu'une petite fraction de l'orbite.
MAX_TRANSIT_FRACTION = 0.12
N_PHASE_BINS = 400

# Nettoyage et decision. La fenetre doit etre nettement plus longue qu'un
# transit mais assez courte pour retirer les variations stellaires lentes.
DETREND_WINDOW_DAYS = 2.0
SIGMA_CLIP = 8.0
# Seuil par défaut du BLS classique, à recalibrer sur le jeu actuel.
DETECTION_SDE_THRESHOLD = 40.0
# Seuil opérationnel du score Astropy vetting, obtenu après validation croisée
# stratifiée à 6 folds. Les métriques finales restent celles hors-fold.
OFFICIAL_BLS_VETTED_THRESHOLD = 162.8

# Codes utilisés par les résultats d'évaluation et le tableau de bord.
NEGATIVE_LABEL = 1
POSITIVE_LABEL = 2
