import unittest
import numpy as np

from scripts.run_v3_entity_signal_audit import field_coverage, permutation_importance
from src.model.v3_model import V3LogisticModel


class TestV3EntitySignalAudit(unittest.TestCase):
    def test_identity_coverage_uses_jockey_driver_fallback(self):
        rows = [
            {"jockey": "Rider A", "trainer": "Trainer A"},
            {"driver": "Rider B", "entraineur": "Trainer B"},
            {"jockey": "", "driver": None},
        ]
        result = field_coverage(rows, ("jockey", "driver"))
        self.assertEqual(result["present_rows"], 2)
        self.assertEqual(result["unique_normalized_identities"], 2)
        self.assertAlmostEqual(result["coverage"], 2 / 3, places=5)

    def test_permutation_importance_is_deterministic_and_reports_all_features(self):
        model = V3LogisticModel(
            feature_names=["jockey_top3_rate", "trainer_top3_rate"],
            mean=[0.0, 0.0], std=[1.0, 1.0], intercept=0.0,
            coefficients=[2.0, 0.0], positive_weight=1.0,
        )
        matrix = np.asarray([
            [0.0, 0.2], [0.1, 0.2], [0.9, 0.2], [1.0, 0.2],
            [0.0, 0.8], [0.1, 0.8], [0.9, 0.8], [1.0, 0.8],
        ])
        labels = np.asarray([0, 0, 1, 1, 0, 0, 1, 1], dtype=float)
        slices = [(0, 4), (4, 8)]
        first = permutation_importance(
            model, matrix, labels, slices, model.feature_names, repeats=3, seed=9
        )
        second = permutation_importance(
            model, matrix, labels, slices, model.feature_names, repeats=3, seed=9
        )
        self.assertEqual(first, second)
        self.assertIn("jockey_top3_rate", first["features"])
        self.assertIn("trainer_top3_rate", first["features"])
        self.assertGreater(first["features"]["jockey_top3_rate"]["log_loss"], 0.0)


if __name__ == "__main__":
    unittest.main()
