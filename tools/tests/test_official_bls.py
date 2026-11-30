import random
import unittest
from unittest.mock import patch

from script.bls.astropy.official import official_box_least_squares
from script.dataset.preprocessing import preprocess_flux


class OfficialBLSTest(unittest.TestCase):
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
        with patch("script.bls.astropy.official.preprocess_flux", side_effect=AssertionError("Flux déjà préparé")):
            self.assertEqual(result, official_box_least_squares(times, prepared, n_periods=3_000, prepared=True))


if __name__ == "__main__":
    unittest.main()
