import unittest

from scripts.run_v3_entity_feature_ablation import (
    build_variants,
    feature_groups,
    paired_bootstrap_delta,
    paired_comparisons,
)


class TestV3GroupedFeatureAblation(unittest.TestCase):
    def test_grouped_variants_cover_required_feature_families(self):
        groups = feature_groups()
        self.assertTrue(groups["jockey"])
        self.assertTrue(groups["trainer"])
        self.assertTrue(groups["course"])
        self.assertTrue(groups["distance"])
        self.assertTrue(groups["race_relative"])
        variants = build_variants()
        # Horse-form removal must also remove the relative-to-field encodings
        # of horse history, not only the raw history columns.
        for feature in (
            "history_win_relative",
            "history_top3_relative",
            "history_top5_relative",
            "recent_top3_relative",
            "recent_top5_relative",
            "recent_finish_relative",
        ):
            self.assertNotIn(feature, variants["without_horse_form"])
        for name in (
            "without_jockey",
            "without_trainer",
            "without_jockey_and_trainer",
            "without_horse_form",
            "without_course",
            "without_distance",
            "without_race_relative",
        ):
            self.assertIn(name, variants)
            self.assertTrue(variants[name])

    def test_paired_comparison_rejects_different_race_samples(self):
        reports = {
            "full": {"race_results": [{"race_key": "A", "winner_hit_at_1": True,
                                      "winner_hit_at_3": True, "top3_coverage_by_top3": 2}]},
            "without_course": {"race_results": [{"race_key": "B", "winner_hit_at_1": False,
                                                "winner_hit_at_3": True, "top3_coverage_by_top3": 1}]},
        }
        with self.assertRaisesRegex(ValueError, "Unmatched evaluation races"):
            paired_comparisons(reports)

    def test_paired_bootstrap_is_deterministic_and_reports_sample_size(self):
        result = paired_bootstrap_delta([1.0, -1.0, 0.0], seed=7, iterations=200)
        self.assertEqual(result["n"], 3)
        self.assertEqual(result["mean_delta"], 0.0)
        self.assertLessEqual(result["lower_95"], result["upper_95"])


if __name__ == "__main__":
    unittest.main()
