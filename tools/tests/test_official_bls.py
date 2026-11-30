import random
import unittest
from unittest.mock import patch

from script.bls.astropy.official import official_box_least_squares
from script.bls.scoring import score_candidate, vetted_transit_score
from script.dataset.preprocessing import preprocess_flux


class OfficialBLSTest(unittest.TestCase):
    def test_vetting_requires_three_consistent_passages(self):
        """Un trou ne compte pas comme un transit et un seul creux profond ne suffit pas."""
        stats = {
            "depth": (2.0, 0.1),
            "harmonic_delta_log_likelihood": -16.0,
            "per_transit_count": [4, 4, 0, 4],
            "per_transit_log_likelihood": [8.0, 8.0, 0.0, 8.0],
        }
        self.assertAlmostEqual(vetted_transit_score(stats, 0.04), 20.0)
        # Mêmes profondeur moyenne et gain total, mais profondeurs de 0, 2 et 4.
        stats["per_transit_log_likelihood"] = [-8.0, 8.0, 0.0, 24.0]
        self.assertAlmostEqual(vetted_transit_score(stats, 0.04), 5.0)
        stats["per_transit_count"] = [4, 4, 0, 0]
        self.assertEqual(vetted_transit_score(stats, 0.04), 0.0)

    def test_recovers_synthetic_transit_with_gap(self):
        random.seed(727)
        times = [index * 0.02 for index in range(2_000)]
        times = [time for time in times if not 12.0 < time < 14.0]
        flux = [
            1.0
            - (0.02 if time % 2.0 < 0.16 else 0.0)
            + random.gauss(0.0, 0.002)
            for time in times
        ]
        result = official_box_least_squares(times, flux, n_periods=3_000)
        self.assertLess(abs(result.period_days - 2.0), 0.02)
        self.assertGreater(result.depth_snr, 7.0)
        prepared, _ = preprocess_flux(flux)
        self.assertAlmostEqual(result.vetted_score, score_candidate(
            times, prepared, result.period_days, result.duration_days, result.transit_epoch_days,
        ))
        with patch("script.bls.astropy.official.preprocess_flux", side_effect=AssertionError("Flux déjà préparé")):
            self.assertEqual(result, official_box_least_squares(times, prepared, n_periods=3_000, prepared=True))


if __name__ == "__main__":
    unittest.main()
